#!/usr/bin/env bash
# Instala a app gráfica no menu do ambiente de trabalho. Só mexe na pasta pessoal (sem sudo).
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"
bin="$HOME/.local/bin"
apps="$HOME/.local/share/applications"
icons="$HOME/.local/share/icons/hicolor/scalable/apps"

python3 -c "import PySide6" 2>/dev/null || { echo "Falta o PySide6: corre primeiro ./pc/instalar.sh (instala-o na tua distribuição)"; exit 1; }

mkdir -p "$bin" "$apps" "$icons"
# Nomes antigos (RibeiroMD Link, SnapLink)
rm -f "$bin/ribeiromd-link-gui" "$apps/ribeiromd-link.desktop" "$icons/ribeiromd-link.svg" "$HOME/.local/share/icons/hicolor/96x96/apps/snaplink.png" \
      "$bin/snaplink-gui" "$apps/snaplink.desktop" "$icons/snaplink.svg"
old="$HOME/.config/autostart/snaplink.desktop"
[ -f "$old" ] && sed 's/snaplink/camwire/g; s/SnapLink/CamWire/g' "$old" > "$HOME/.config/autostart/camwire.desktop" && rm "$old"
chmod +x "$here/ribeiromd_link_gui.py"
ln -sf "$here/ribeiromd_link_gui.py" "$bin/camwire-gui"
cp "$here/assets/camwire.svg" "$icons/camwire.svg"
cat > "$apps/camwire.desktop" <<DESKTOP
[Desktop Entry]
Type=Application
Name=CamWire
GenericName=Webcam do telemóvel
Comment=Usa o telemóvel Android como webcam do PC
Exec=$bin/camwire-gui
Icon=camwire
Terminal=false
Categories=AudioVideo;Video;
Keywords=webcam;camera;câmara;android;telemóvel;
StartupWMClass=camwire
DESKTOP

command -v update-desktop-database >/dev/null && update-desktop-database "$apps" || true
command -v gtk-update-icon-cache >/dev/null && gtk-update-icon-cache -q "$HOME/.local/share/icons/hicolor" 2>/dev/null || true
command -v kbuildsycoca6 >/dev/null && kbuildsycoca6 >/dev/null 2>&1 || true
echo "Pronto: procura \"CamWire\" no menu de aplicações."
