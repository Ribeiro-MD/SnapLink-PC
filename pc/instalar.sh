#!/usr/bin/env bash
# Instala o que o CamWire precisa (webcam virtual, adb, ffmpeg, PySide6) e deixa a webcam sempre carregada.
# Funciona em Arch, Debian/Ubuntu, Fedora e openSUSE (e derivadas). Com CAMWIRE_DRY=1 só mostra os comandos.
set -euo pipefail

OPCOES='devices=1 video_nr=10 card_label="CamWire" exclusive_caps=1'

run() {
    if [ "${CAMWIRE_DRY:-}" = 1 ]; then echo "+ $*"; else "$@"; fi
}

# Lê o ID e o ID_LIKE (ex.: "linuxmint ubuntu debian") para saber a família.
# CAMWIRE_OS_RELEASE serve para testar outra distro.
. "${CAMWIRE_OS_RELEASE:-/etc/os-release}"
familia=""
for id in ${ID:-} ${ID_LIKE:-}; do
    case "$id" in
        arch|manjaro|endeavouros|cachyos) familia=arch ;;
        debian|ubuntu) familia=debian ;;
        fedora|rhel|centos) familia=fedora ;;
        opensuse*|suse|sles) familia=suse ;;
    esac
    [ -n "$familia" ] && break
done

case "$familia" in
arch)
    # Headers de cada kernel instalado (linux, linux-lts, linux-zen, linux612 no Manjaro, linux-cachyos...),
    # para o DKMS compilar o módulo.
    headers=$(pacman -Qq | grep -E '^linux([0-9]+|-lts|-zen|-hardened|-rt|-cachyos[a-z-]*)?$' | sed 's/$/-headers/' || true)
    run sudo pacman -S --needed $headers v4l2loopback-dkms android-tools ffmpeg pyside6
    ;;
debian)
    run sudo apt-get update
    run sudo apt-get install -y "linux-headers-$(uname -r)" v4l2loopback-dkms adb ffmpeg
    # O PySide6 só existe no Debian 13 / Ubuntu 24.10 ou mais recentes; sem ele só falta a janela.
    run sudo apt-get install -y python3-pyside6.qtwidgets python3-pyside6.qtgui python3-pyside6.qtcore \
        || echo "Aviso: não há PySide6 nesta versão: o comando camwire funciona, a janela não."
    ;;
fedora)
    # O v4l2loopback e o ffmpeg com H.264 estão no RPM Fusion (free), não no Fedora.
    if ! rpm -q rpmfusion-free-release >/dev/null 2>&1; then
        run sudo dnf install -y "https://mirrors.rpmfusion.org/free/fedora/rpmfusion-free-release-$(rpm -E %fedora).noarch.rpm"
    fi
    if rpm -q ffmpeg-free >/dev/null 2>&1; then
        run sudo dnf swap -y ffmpeg-free ffmpeg --allowerasing
    fi
    run sudo dnf install -y akmod-v4l2loopback android-tools ffmpeg python3-pyside6
    run sudo akmods --force
    ;;
suse)
    # o PySide6 tem a versão do Python no nome (python313-pyside6)
    pyside="python3$(python3 -c 'import sys; print(sys.version_info.minor)' 2>/dev/null || echo 13)-pyside6"
    run sudo zypper --non-interactive install v4l2loopback-kmp-default android-tools ffmpeg "$pyside"
    echo "Nota: se o vídeo não aparecer, o ffmpeg do openSUSE pode não ter H.264; instala o do repositório Packman."
    ;;
*)
    echo "Não conheço esta distribuição (${PRETTY_NAME:-${ID:-?}})."
    echo "Instala à mão: o módulo v4l2loopback, o adb, o ffmpeg e (para a janela) o PySide6, e volta a correr."
    command -v adb >/dev/null && command -v ffmpeg >/dev/null || exit 1
    ;;
esac

run sudo mkdir -p /etc/modules-load.d /etc/modprobe.d
echo v4l2loopback | run sudo tee /etc/modules-load.d/v4l2loopback.conf >/dev/null
echo "options v4l2loopback $OPCOES" | run sudo tee /etc/modprobe.d/v4l2loopback.conf >/dev/null

run sudo modprobe -r v4l2loopback 2>/dev/null || true
if ! run sudo modprobe v4l2loopback; then
    echo "O módulo não carregou. Se o kernel foi atualizado, reinicia o PC e corre outra vez."
    echo "Com o Secure Boot ligado, o módulo tem de ser assinado (o instalador do DKMS/akmods costuma pedir"
    echo "uma palavra-passe e, ao reiniciar, um ecrã azul 'Enroll MOK': escolhe Enroll e escreve-a)."
    exit 1
fi

run mkdir -p ~/.local/bin
run rm -f ~/.local/bin/snaplink  # nome antigo
run ln -sf "$(cd "$(dirname "$0")" && pwd)/ribeiromd_link.py" ~/.local/bin/camwire

echo
for n in /sys/class/video4linux/video*/name; do
    [ -e "$n" ] && [ "$(cat "$n")" = "CamWire" ] && echo "Webcam virtual pronta: /dev/$(basename "$(dirname "$n")")"
done
echo "Comando disponível: camwire (se não for encontrado, junta ~/.local/bin ao PATH)"
echo "Para a janela no menu de aplicações: ./pc/instalar-app.sh"
