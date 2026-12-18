#!/usr/bin/env python3
"""CamWire: recebe o vídeo H.264 do telemóvel e mete-o numa webcam virtual (v4l2loopback)."""
import argparse
import glob
import importlib.util
import json
import socket
import struct
import subprocess
import sys
import threading
import time

PORT = 27184
MAGIC = b"RMDL"
VERSION = 3
BEACON_PORT = 27185
BEACON_MAGIC = b"CAMWIRE|"
NO_CODE = "000000"  # por USB o telemóvel não pede código
HEADER = struct.Struct(">BBIq")  # tipo, flags, tamanho, pts (µs)
TYPE_VIDEO_CONFIG = 1
TYPE_VIDEO_FRAME = 2
TYPE_STREAM_INFO = 3
STREAM_INFO = struct.Struct(">HHH")  # largura, altura, rotação (graus, sentido horário)
CARD_LABEL = "CamWire"
IS_WINDOWS = sys.platform == "win32"
OBS_CAMERA = "obs"  # no Windows a webcam virtual é a OBS Virtual Camera, via pyvirtualcam
# No Windows, sem isto cada adb/ffmpeg abria uma janela de consola por cima da app.
NO_WINDOW = {"creationflags": subprocess.CREATE_NO_WINDOW} if IS_WINDOWS else {}

LOW_LATENCY_INPUT = [
    "-hide_banner", "-loglevel", "warning",
    "-flags", "low_delay",  # sem -fflags nobuffer: deita fora o SPS/PPS lido na sondagem
    "-probesize", "32", "-analyzeduration", "0",
    "-use_wallclock_as_timestamps", "1",
    "-f", "h264", "-i", "pipe:0",
]


class Disconnected(Exception):
    pass


class WrongCode(Disconnected):
    pass


def recv_exact(sock, n):
    buf = bytearray(n)
    view = memoryview(buf)
    got = 0
    while got < n:
        r = sock.recv_into(view[got:])
        if r == 0:
            raise Disconnected()
        got += r
    return bytes(buf)


def handshake(sock, code=None):
    """O PC fala primeiro com o código de emparelhamento; o telemóvel responde com a versão (0 = código errado)."""
    code = (code or NO_CODE).strip()
    if len(code) != 6 or not (code.isascii() and code.isdigit()):
        raise WrongCode("o código tem 6 algarismos")
    sock.sendall(MAGIC + code.encode())
    data = recv_exact(sock, len(MAGIC) + 1)
    if data[:4] != MAGIC:
        raise Disconnected("do outro lado não está o CamWire")
    if data[4] == 0:
        raise WrongCode("código errado (vê-o na app do telemóvel)")
    if data[4] != VERSION:
        raise Disconnected(f"a app usa o protocolo v{data[4]} e este cliente a v{VERSION}")


def packets(sock):
    while True:
        kind, flags, size, pts = HEADER.unpack(recv_exact(sock, HEADER.size))
        yield kind, flags, pts, recv_exact(sock, size)


def output_size(width, height, rotation, horizontal=False):
    """Tamanho da imagem depois de video_filter()."""
    if rotation in (90, 270):
        width, height = height, width
    if horizontal and height > width:
        width, height = height, width
    return width, height


def preview_size(width, height, target_width=320):
    return target_width, max(2, round(target_width * height / width / 2) * 2)


def video_filter(width, height, rotation, horizontal=False):
    """Filtro do ffmpeg que põe a imagem direita (e, se pedido, deitada com barras pretas)."""
    filters = {90: ["transpose=1"], 180: ["hflip", "vflip"], 270: ["transpose=2"]}.get(rotation, [])
    if rotation in (90, 270):
        width, height = height, width
    if horizontal and height > width:
        w, h = height, width
        filters += [f"scale=-2:{h}", f"pad={w}:{h}:(ow-iw)/2:0"]
    return ",".join(filters) or None


def find_loopback():
    if IS_WINDOWS:
        return OBS_CAMERA if importlib.util.find_spec("pyvirtualcam") else None
    for path in sorted(glob.glob("/sys/class/video4linux/video*/name")):
        with open(path) as f:
            if f.read().strip() in (CARD_LABEL, "SnapLink"):  # SnapLink: webcam instalada antes da mudança de nome
                return "/dev/" + path.split("/")[-2]
    return None


def list_phones():
    """[(serial, modelo)] dos telemóveis prontos no adb."""
    try:
        out = subprocess.run(["adb", "devices", "-l"], capture_output=True, text=True, timeout=5, **NO_WINDOW).stdout
    except (OSError, subprocess.TimeoutExpired):
        return []
    return parse_adb_devices(out)


def parse_adb_devices(out):
    phones = []
    for line in out.splitlines()[1:]:
        parts = line.split()
        if len(parts) >= 2 and parts[1] == "device":
            model = next((p.split(":", 1)[1] for p in parts[2:] if p.startswith("model:")), parts[0])
            phones.append((parts[0], model.replace("_", " ")))
    return phones


def list_tailscale_phones():
    """[(ip, nome)] dos telemóveis Android ligados à mesma rede Tailscale."""
    try:
        out = subprocess.run(["tailscale", "status", "--json"], capture_output=True, text=True, timeout=5, **NO_WINDOW).stdout
    except (OSError, subprocess.TimeoutExpired):
        return []
    return parse_tailscale_status(out)


def parse_tailscale_status(out):
    try:
        peers = (json.loads(out).get("Peer") or {}).values()
    except ValueError:
        return []
    return [(p["TailscaleIPs"][0], p.get("HostName", "?")) for p in peers
            if p.get("OS") == "android" and p.get("Online") and p.get("TailscaleIPs")]


def parse_beacon(data):
    """Aviso UDP que o telemóvel envia em modo Wireless: b"CAMWIRE|<nome>"."""
    if not data.startswith(BEACON_MAGIC):
        return None
    return data[len(BEACON_MAGIC):].decode("utf-8", "replace").strip() or "Telemóvel"


def listen_beacons(seconds=1.2, port=BEACON_PORT):
    """[(ip, nome)] dos telemóveis em modo Wireless na mesma rede Wi-Fi."""
    found = {}
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as udp:
            udp.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            udp.bind(("", port))
            end = time.monotonic() + seconds
            while (left := end - time.monotonic()) > 0:
                udp.settimeout(left)
                try:
                    data, (ip, _) = udp.recvfrom(256)
                except socket.timeout:
                    break
                name = parse_beacon(data)
                if name:
                    found[ip] = name
    except OSError:
        pass
    return list(found.items())


def adb_forward(port, serial):
    cmd = ["adb", *(["-s", serial] if serial else []), "forward", f"tcp:{port}", f"tcp:{port}"]
    result = subprocess.run(cmd, capture_output=True, text=True, **NO_WINDOW)
    if result.returncode != 0:
        raise Disconnected(f"adb forward falhou: {result.stderr.strip() or 'telemóvel ligado e com depuração USB?'}")


def ffmpeg_cmd(device, vf, preview=None):
    """ffmpeg que escreve na webcam virtual e, se pedido, também uma miniatura RGB24 a 10 fps no stdout.
    Um só ffmpeg com split: descodificar duas vezes custaria o dobro."""
    if device == OBS_CAMERA:
        # Windows: as imagens inteiras saem em RGB para o Python, que as passa à câmara do OBS;
        # a miniatura sai das mesmas imagens (ver feed_obs).
        return ["ffmpeg", *LOW_LATENCY_INPUT, *(["-vf", vf] if vf else []), "-fps_mode", "passthrough",
                "-f", "rawvideo", "-pix_fmt", "rgb24", "pipe:1"]
    if not preview:
        return ["ffmpeg", *LOW_LATENCY_INPUT, *(["-vf", vf] if vf else []), "-fps_mode", "passthrough",
                "-pix_fmt", "yuv420p", "-f", "v4l2", device]
    pw, ph = preview
    head = f"[0:v]{vf + ',' if vf else ''}"
    small = f"fps=10,scale={pw}:{ph}"
    if device:
        graph = f"{head}split=2[cam][pv];[pv]{small}[small]"
        cam = ["-map", "[cam]", "-fps_mode", "passthrough", "-pix_fmt", "yuv420p", "-f", "v4l2", device]
    else:  # sem v4l2loopback: só a miniatura
        graph = f"{head}{small}[small]"
        cam = []
    return ["ffmpeg", *LOW_LATENCY_INPUT, "-filter_complex", graph, *cam,
            "-map", "[small]", "-f", "rawvideo", "-pix_fmt", "rgb24", "pipe:1"]


class ConsoleEvents:
    """O que o stream() conta a quem o usa. A interface gráfica tem a sua versão."""
    want_preview = False

    def info(self, width, height, rotation):
        print(f"Vídeo {width}x{height}, rodar {rotation}°")

    def stats(self, fps, mbps):
        print(f"\r{fps:5.1f} fps  {mbps:5.2f} Mbps", end="", flush=True)

    def preview(self, rgb, width, height):
        pass

    def warn(self, text):
        print(f"\n{text}")

    def ended(self):
        print()


def open_sink(args, vf, preview=None):
    """Devolve (ficheiro onde escrever o H.264, processo ou None). Com a câmara do OBS, o stdout traz as imagens."""
    if args.out:
        return open(args.out, "wb"), None  # H.264 cru, sem rodar
    if args.preview:
        cmd = ["ffplay", *LOW_LATENCY_INPUT, *(["-vf", vf] if vf else []), "-framedrop", "-window_title", CARD_LABEL]
    else:
        cmd = ffmpeg_cmd(args.device, vf, preview)
    piped = preview or args.device == OBS_CAMERA
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE if piped else None, bufsize=0, **NO_WINDOW)
    return proc.stdin, proc


def read_frames(stdout, size):
    # stdout sem buffer: read() pode devolver bocados, por isso junta até ter um frame inteiro.
    # Quem lê tem de ir até ao fim: se parasse cedo, o ffmpeg ficava bloqueado a escrever
    # e o stream() nunca acabava.
    w, h = size
    frame = bytearray(w * h * 3)
    view = memoryview(frame)
    while True:
        got = 0
        while got < len(frame):
            n = stdout.readinto(view[got:])
            if not n:
                return
            got += n
        yield bytes(frame)


def read_previews(stdout, size, events):
    for frame in read_frames(stdout, size):
        events.preview(frame, *size)


def feed_obs(stdout, size, events, fps=30):
    """Windows: passa as imagens do ffmpeg à OBS Virtual Camera e tira daí a miniatura (~10 fps)."""
    w, h = size
    frames = read_frames(stdout, size)
    try:
        import numpy as np
        import pyvirtualcam
        cam = pyvirtualcam.Camera(w, h, fps, fmt=pyvirtualcam.PixelFormat.RGB, backend="obs")
    except Exception as e:  # sem OBS, ou câmara já usada por outro programa
        events.warn(f"Câmara virtual do OBS indisponível ({e}). Instala o OBS Studio 28 ou mais recente.")
        cam = None
    try:
        for i, frame in enumerate(frames):
            if cam:
                cam.send(np.frombuffer(frame, np.uint8).reshape(h, w, 3))
            if events.want_preview and i % max(1, fps // 10) == 0:
                events.preview(frame, w, h)
    finally:
        if cam:
            cam.close()


def stream(sock, args, events=None):
    # O ffmpeg só arranca no primeiro pacote de vídeo, depois de sabermos a rotação.
    events = events or ConsoleEvents()
    sink = proc = reader = None
    vf = preview = size = None
    frames = total = 0
    last = time.monotonic()
    try:
        for kind, _flags, _pts, data in packets(sock):
            if kind == TYPE_STREAM_INFO:
                width, height, rotation = STREAM_INFO.unpack(data)
                vf = video_filter(width, height, rotation, args.horizontal)
                size = output_size(width, height, rotation, args.horizontal)
                if events.want_preview and not (args.out or args.preview) and args.device != OBS_CAMERA:
                    preview = preview_size(*size)
                events.info(width, height, rotation)
                continue
            if kind not in (TYPE_VIDEO_CONFIG, TYPE_VIDEO_FRAME):
                continue  # tipos novos (áudio, fase 2) ficam para versões futuras
            if sink is None:
                sink, proc = open_sink(args, vf, preview)
                if args.device == OBS_CAMERA and not (args.out or args.preview):
                    reader = threading.Thread(target=feed_obs, args=(proc.stdout, size, events), daemon=True)
                    reader.start()
                elif preview:
                    threading.Thread(target=read_previews, args=(proc.stdout, preview, events), daemon=True).start()
            sink.write(data)
            frames += kind == TYPE_VIDEO_FRAME
            total += len(data)
            now = time.monotonic()
            if now - last >= 2:
                events.stats(frames / (now - last), total * 8 / (now - last) / 1e6)
                frames = total = 0
                last = now
    finally:
        events.ended()
        if sink:
            sink.close()
        if proc:
            proc.wait()
        if reader:
            # a câmara do OBS só aceita um dono: fechá-la antes de voltar a ligar
            reader.join(timeout=5)


def parse_args(argv=None):
    p = argparse.ArgumentParser(prog="camwire", description=__doc__)
    mode = p.add_mutually_exclusive_group()
    mode.add_argument("--usb", action="store_true", help="ligar por USB via adb forward (por defeito)")
    mode.add_argument("--host", help="ligar direto a este IP, sem adb")
    p.add_argument("--code", help="código de 6 algarismos que a app mostra em modo Wireless")
    p.add_argument("--find", action="store_true", help="listar os telemóveis em modo Wireless e sair")
    p.add_argument("--serial", help="número de série do adb, se houver mais que um telemóvel")
    p.add_argument("--port", type=int, default=PORT)
    out = p.add_mutually_exclusive_group()
    out.add_argument("--device", help="dispositivo v4l2loopback (por defeito procura o 'CamWire'); no Windows, 'obs'")
    out.add_argument("--preview", action="store_true", help="mostrar numa janela ffplay em vez da webcam virtual")
    out.add_argument("--out", help="gravar o H.264 cru neste ficheiro (para testes)")
    p.add_argument("--horizontal", action="store_true",
                   help="com o telemóvel na vertical, enviar 16:9 com barras pretas em vez de imagem vertical")
    p.add_argument("--once", action="store_true", help="sair quando a ligação cair, em vez de tentar outra vez")
    return p.parse_args(argv)


def main(argv=None):
    args = parse_args(argv)
    if args.find:
        phones = listen_beacons(3) + list_tailscale_phones()
        for ip, name in phones:
            print(f"{ip}\t{name}")
        if not phones:
            print("Nenhum telemóvel em modo Wireless (a app está em Iniciar?)")
        return
    if not (args.out or args.preview or args.device):
        args.device = find_loopback()
        if not args.device:
            sys.exit("Não encontrei o pyvirtualcam: corre pc\\instalar-windows.ps1 ou usa --preview."
                     if IS_WINDOWS else
                     f"Não encontrei a webcam virtual '{CARD_LABEL}'. "
                     "Carrega o v4l2loopback (ver README) ou usa --preview.")

    host = args.host or "127.0.0.1"
    print(f"Destino: {args.out or ('janela ffplay' if args.preview else args.device)}")
    while True:
        try:
            if not args.host:
                adb_forward(args.port, args.serial)
            with socket.create_connection((host, args.port), timeout=5) as sock:
                sock.settimeout(10)
                handshake(sock, args.code)
                print(f"Ligado ao telemóvel ({host}:{args.port})")
                stream(sock, args)
        except KeyboardInterrupt:
            return
        except WrongCode as e:
            sys.exit(f"Não ligou: {e}")
        except Disconnected as e:
            print(f"Ligação perdida{': ' + str(e) if str(e) else ' (a app está a transmitir?)'}")
        except OSError as e:
            print(f"Erro de rede: {e}")
        if args.once:
            return
        try:
            time.sleep(1)
        except KeyboardInterrupt:
            return


if __name__ == "__main__":
    main()
