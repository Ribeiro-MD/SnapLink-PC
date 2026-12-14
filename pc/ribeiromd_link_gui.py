#!/usr/bin/env python3
"""SnapLink para o ambiente de trabalho: janela pequena + ícone na bandeja.
Liga-se sozinho quando o telemóvel aparece no adb ou na rede (modo Wireless); fechar a janela não desliga a webcam."""
import os
import socket
import sys
import threading
from pathlib import Path
from types import SimpleNamespace

from PySide6.QtCore import QObject, QSettings, Qt, Signal
from PySide6.QtGui import QAction, QColor, QIcon, QImage, QPainter, QPixmap
from PySide6.QtWidgets import (QApplication, QCheckBox, QComboBox, QHBoxLayout, QInputDialog, QLabel, QLineEdit, QMenu,
                               QPushButton, QSystemTrayIcon, QVBoxLayout, QWidget)

import ribeiromd_link as link

AUTOSTART = Path.home() / ".config/autostart/snaplink.desktop"
RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"  # arranque com a sessão no Windows
COLORS = {"off": "#888888", "waiting": "#e0a000", "live": "#2eaa4f"}


class Engine(QObject):
    """Corre o ciclo de ligação numa thread e conta tudo à janela por sinais.
    É também o objeto de eventos que o link.stream() usa."""
    state = Signal(str, str)  # off/waiting/live, texto
    frame = Signal(QImage)
    rate = Signal(float, float)
    phones = Signal(list)
    need_code = Signal(str)  # nome do telemóvel em modo Wireless
    wrong_code = Signal(str)
    warning = Signal(str)

    want_preview = True

    def __init__(self):
        super().__init__()
        self.serial = None
        self.horizontal = False
        self.codes = {}  # nome do telemóvel -> código de emparelhamento
        self.problem = ""  # aviso do stream (no Windows: câmara do OBS indisponível)
        self._stop = threading.Event()
        self._sock = None
        self._thread = None

    def running(self):
        return self._thread is not None and self._thread.is_alive()

    def start(self):
        if self.running():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._loop, daemon=True)
        self._thread.start()

    def stop(self):
        self._stop.set()
        self.reconnect()

    def reconnect(self):
        """Fecha a ligação atual; o ciclo volta a ligar com as opções novas."""
        sock = self._sock
        if sock:
            try:
                sock.shutdown(socket.SHUT_RDWR)  # desbloqueia o recv da outra thread
            except OSError:
                pass

    def _loop(self):
        while not self._stop.is_set():
            # USB primeiro (mais estável); depois o Wi-Fi e o Tailscale
            phones = [(s, f"{m} ({s})") for s, m in link.list_phones()]
            names = {}
            for ip, name, where in ([(ip, n, "Wi-Fi") for ip, n in link.listen_beacons()] +
                                    [(ip, n, "Tailscale") for ip, n in link.list_tailscale_phones()]):
                if f"net:{ip}" not in names:
                    names[f"net:{ip}"] = name
                    phones.append((f"net:{ip}", f"{name} ({where})"))
            self.phones.emit(phones)
            if not phones:
                self.state.emit("waiting", "Liga o telemóvel por USB ou põe a app em Wireless")
                self._stop.wait(1)
                continue
            ids = [i for i, _ in phones]
            chosen = self.serial if self.serial in ids else ids[0]
            name = names.get(chosen)
            code = self.codes.get(name)
            if name and not code:
                self.state.emit("waiting", f"Escreve o código que aparece no {name}")
                self.need_code.emit(name)
                self._stop.wait(2)
                continue
            args = SimpleNamespace(out=None, preview=False, device=link.find_loopback(),
                                   horizontal=self.horizontal)
            try:
                if name:
                    host = chosen[4:]
                else:
                    host = "127.0.0.1"
                    link.adb_forward(link.PORT, chosen)
                with socket.create_connection((host, link.PORT), timeout=5) as sock:
                    self._sock = sock
                    sock.settimeout(10)
                    link.handshake(sock, code)
                    self.state.emit("live", "Ligado, à espera do vídeo…")
                    link.stream(sock, args, self)
            except link.WrongCode:
                self.codes.pop(name, None)
                self.wrong_code.emit(name)
                self.state.emit("waiting", f"Código errado: vê-o outra vez no {name}")
                self.need_code.emit(name)
            except (link.Disconnected, OSError):
                if not self._stop.is_set():
                    self.state.emit("waiting", "Abre a app no telemóvel e carrega em Iniciar")
            finally:
                self._sock = None
            self._stop.wait(1)
        self.state.emit("off", "Desligado")

    # eventos do link.stream(), chamados na thread do ciclo
    def info(self, width, height, rotation):
        w, h = link.output_size(width, height, rotation, self.horizontal)
        self.problem = ""  # volta a tentar a câmara do OBS a cada ligação
        self.state.emit("live", f"A transmitir {w}×{h}")

    def stats(self, fps, mbps):
        self.rate.emit(fps, mbps)

    def warn(self, text):
        self.problem = text
        self.warning.emit(text)

    def preview(self, rgb, width, height):
        self.frame.emit(QImage(rgb, width, height, width * 3, QImage.Format.Format_RGB888).copy())

    def ended(self):
        self.frame.emit(QImage())


def dot(color, size=12):
    pix = QPixmap(size, size)
    pix.fill(Qt.GlobalColor.transparent)
    p = QPainter(pix)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setBrush(QColor(color))
    p.setPen(Qt.PenStyle.NoPen)
    p.drawEllipse(0, 0, size, size)
    p.end()
    return pix


def tray_icon(base, color):
    """Ícone da app com uma bolinha de estado no canto."""
    pix = base.pixmap(64, 64)
    p = QPainter(pix)
    p.drawPixmap(36, 36, dot(color, 26))
    p.end()
    return QIcon(pix)


def autostart_on():
    if not link.IS_WINDOWS:
        return AUTOSTART.exists()
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as key:
            winreg.QueryValueEx(key, "SnapLink")
        return True
    except OSError:
        return False


def set_autostart(on):
    if link.IS_WINDOWS:
        import winreg
        # pythonw.exe para não abrir uma consola ao iniciar sessão
        exe = Path(sys.executable).with_name("pythonw.exe")
        command = f'"{exe if exe.exists() else sys.executable}" "{Path(__file__).resolve()}" --hidden'
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as key:
            if on:
                winreg.SetValueEx(key, "SnapLink", 0, winreg.REG_SZ, command)
            else:
                try:
                    winreg.DeleteValue(key, "SnapLink")
                except FileNotFoundError:
                    pass
        return
    if on:
        AUTOSTART.parent.mkdir(parents=True, exist_ok=True)
        AUTOSTART.write_text(
            "[Desktop Entry]\nType=Application\nName=SnapLink\n"
            f"Exec={sys.executable} {Path(__file__).resolve()} --hidden\n"
            "Icon=camera-web\nX-GNOME-Autostart-enabled=true\n")
    else:
        AUTOSTART.unlink(missing_ok=True)


class Window(QWidget):
    def __init__(self, engine, settings):
        super().__init__()
        self.engine = engine
        self.settings = settings
        self.base_icon = QIcon.fromTheme("snaplink", QIcon(str(Path(__file__).resolve().parent / "assets" / "snaplink.svg")))
        self.setWindowTitle(link.CARD_LABEL)
        self.setWindowIcon(self.base_icon)

        self.dot = QLabel()
        self.status = QLabel()
        self.status.setWordWrap(True)
        top = QHBoxLayout()
        top.addWidget(self.dot)
        top.addWidget(self.status, 1)

        self.view = QLabel("Sem imagem")
        self.view.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.view.setFixedSize(320, 320)
        self.view.setStyleSheet("background:#111; color:#777; border-radius:6px;")

        self.rate = QLabel()
        self.rate.setStyleSheet("color:palette(placeholder-text);")
        self.warning = QLabel()
        self.warning.setWordWrap(True)
        self.warning.setStyleSheet("color:#c0392b;")

        self.phone = QComboBox()
        self.phone.setPlaceholderText("Nenhum telemóvel ligado")
        self.phone.currentIndexChanged.connect(self.choose_phone)

        self.horizontal = QCheckBox("Imagem deitada (16:9) com o telemóvel em pé")
        self.horizontal.setChecked(settings.value("horizontal", False, type=bool))
        self.horizontal.toggled.connect(self.set_horizontal)
        engine.horizontal = self.horizontal.isChecked()

        self.autostart = QCheckBox("Abrir ao iniciar sessão (na bandeja)")
        self.autostart.setChecked(autostart_on())
        self.autostart.toggled.connect(set_autostart)

        self.toggle = QPushButton()
        self.toggle.clicked.connect(self.toggle_engine)

        layout = QVBoxLayout(self)
        layout.addLayout(top)
        layout.addWidget(self.view, 0, Qt.AlignmentFlag.AlignHCenter)
        layout.addWidget(self.rate)
        layout.addWidget(self.warning)
        layout.addWidget(QLabel("Telemóvel:"))
        layout.addWidget(self.phone)
        layout.addWidget(self.horizontal)
        layout.addWidget(self.autostart)
        layout.addWidget(self.toggle)

        self.tray = QSystemTrayIcon(self.base_icon, self)
        menu = QMenu()
        menu.addAction("Abrir janela", self.show_window)
        self.tray_toggle = QAction(self)
        self.tray_toggle.triggered.connect(self.toggle_engine)
        menu.addAction(self.tray_toggle)
        menu.addSeparator()
        menu.addAction("Sair", self.quit)
        self.tray.setContextMenu(menu)
        self.tray.activated.connect(self.tray_clicked)
        self.tray.show()
        self.told_about_tray = False

        engine.state.connect(self.show_state)
        engine.frame.connect(self.show_frame)
        engine.warning.connect(self.warning.setText)
        engine.rate.connect(lambda fps, mbps: self.rate.setText(f"{fps:.1f} fps · {mbps:.1f} Mbps"))
        engine.phones.connect(self.show_phones)
        engine.need_code.connect(self.ask_code)
        engine.wrong_code.connect(lambda name: self.settings.remove(f"codes/{name}"))
        self.asking = False
        self.declined = set()
        self.settings.beginGroup("codes")
        engine.codes = {k: self.settings.value(k) for k in self.settings.childKeys()}
        self.settings.endGroup()
        self.show_state("off", "Desligado")

    def show_state(self, kind, text):
        self.dot.setPixmap(dot(COLORS[kind]))
        self.status.setText(text)
        self.tray.setIcon(tray_icon(self.base_icon, COLORS[kind]))
        self.tray.setToolTip(f"{link.CARD_LABEL}: {text}")
        label = "Desligar" if self.engine.running() and kind != "off" else "Ligar"
        self.toggle.setText(label)
        self.tray_toggle.setText(label)
        if kind != "live":
            self.rate.clear()
        if link.find_loopback():
            self.warning.setText(self.engine.problem)
        elif link.IS_WINDOWS:
            self.warning.setText("Falta o pyvirtualcam: corre pc\\instalar-windows.ps1 e instala o OBS Studio. "
                                 "Até lá só aparece a pré-visualização.")
        else:
            self.warning.setText("Webcam virtual não encontrada: corre pc/instalar.sh e reinicia. "
                                 "Até lá só aparece a pré-visualização.")

    def show_frame(self, image):
        if image.isNull():
            self.view.setPixmap(QPixmap())
            self.view.setText("Sem imagem")
            return
        self.view.setPixmap(QPixmap.fromImage(image).scaled(
            self.view.size(), Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation))

    def show_phones(self, phones):
        current = [self.phone.itemData(i) for i in range(self.phone.count())]
        if current == [i for i, _ in phones]:
            return
        self.phone.blockSignals(True)
        self.phone.clear()
        for phone_id, label in phones:
            self.phone.addItem(label, phone_id)
        wanted = self.settings.value("serial", "")
        index = self.phone.findData(wanted)
        self.phone.setCurrentIndex(index if index >= 0 else (0 if phones else -1))
        self.phone.blockSignals(False)
        self.engine.serial = self.phone.currentData()

    def ask_code(self, name):
        """Pede uma vez o código que a app mostra em modo Wireless e guarda-o."""
        if self.asking or name in self.declined:
            return
        self.asking = True
        self.show_window()
        code, ok = QInputDialog.getText(self, link.CARD_LABEL,
                                        f"Código que aparece na app SnapLink do {name}:",
                                        QLineEdit.EchoMode.Normal, "")
        self.asking = False
        code = code.strip()
        if not ok or not code:
            self.declined.add(name)  # não volta a perguntar até escolheres o telemóvel outra vez
            return
        self.settings.setValue(f"codes/{name}", code)
        self.engine.codes[name] = code

    def choose_phone(self):
        serial = self.phone.currentData()
        self.declined.clear()
        if serial and serial != self.engine.serial:
            self.settings.setValue("serial", serial)
            self.engine.serial = serial
            self.engine.reconnect()

    def set_horizontal(self, on):
        self.settings.setValue("horizontal", on)
        self.engine.horizontal = on
        self.engine.reconnect()  # o filtro do ffmpeg só muda numa ligação nova

    def toggle_engine(self):
        self.declined.clear()
        if self.engine.running() and not self.engine._stop.is_set():
            self.engine.stop()
        else:
            self.engine.start()
            self.show_state("waiting", "A procurar o telemóvel…")

    def tray_clicked(self, reason):
        if reason == QSystemTrayIcon.ActivationReason.Trigger:
            self.hide() if self.isVisible() else self.show_window()

    def show_window(self):
        self.declined.clear()  # ao abrir a janela, volta a pedir o código que ficou por escrever
        self.show()
        self.raise_()
        self.activateWindow()

    def closeEvent(self, event):
        if not QSystemTrayIcon.isSystemTrayAvailable():
            self.quit()
            return
        event.ignore()
        self.hide()
        if not self.told_about_tray:
            self.tray.showMessage(link.CARD_LABEL, "Continua a funcionar aqui na bandeja.",
                                  self.base_icon, 3000)
            self.told_about_tray = True

    def quit(self):
        self.engine.stop()
        QApplication.quit()


def main():
    app = QApplication(sys.argv)
    app.setApplicationName("SnapLink")
    app.setDesktopFileName("snaplink")
    app.setQuitOnLastWindowClosed(False)
    engine = Engine()
    window = Window(engine, QSettings("RibeiroMD", "Link"))
    if "--hidden" not in sys.argv:
        window.show()
    engine.start()
    window.show_state("waiting", "A procurar o telemóvel…")
    code = app.exec()
    engine.stop()
    os._exit(code)  # a thread do ciclo pode estar presa num subprocess; não vale a pena esperar


if __name__ == "__main__":
    main()
