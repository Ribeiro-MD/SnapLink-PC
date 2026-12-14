# SnapLink (PC)

Usa o telemóvel Android como webcam do PC, por cabo USB, Wi-Fi ou Tailscale.
Este repositório tem só a parte do PC; a app do telemóvel é o APK.

## Instalar

1. **No telemóvel (Android 7+):** instala o [SnapLink.apk](https://www.mediafire.com/file/aw7z1gvvzk76uyc/SnapLink.apk/file).
2. **No PC (Linux):** descarrega este repositório (botão **Code → Download ZIP**, ou `git clone`),
   guarda a pasta num sítio fixo (a app corre a partir dela) e, dentro da pasta, corre:

   ```bash
   ./pc/instalar.sh       # webcam virtual, adb, ffmpeg e PySide6 (pede a palavra-passe)
   ./pc/instalar-app.sh   # põe o SnapLink no menu de aplicações
   ```

   Serve Arch, Manjaro, Debian, Ubuntu, Mint, Pop!_OS, Fedora e openSUSE.
   Se o kernel tiver sido atualizado, reinicia antes. Com o Secure Boot ligado, aceita o ecrã "Enroll MOK" ao reiniciar.

3. **Por cabo:** liga a depuração USB no telemóvel. **Sem cabo:** no telemóvel escolhe *Wireless* e escreve no PC o código que aparece.

Nos outros programas (Discord, OBS, browser), a câmara chama-se **SnapLink**.

## Windows (ainda não aperfeiçoado)

Precisa do OBS Studio instalado (a câmara chama-se *OBS Virtual Camera*). No PowerShell, dentro da pasta:

```powershell
powershell -ExecutionPolicy Bypass -File pc\instalar-windows.ps1
```

## Terminal

```bash
snaplink              # liga ao telemóvel e envia para a webcam virtual
snaplink --preview    # só mostra a imagem numa janela
snaplink --find       # procura telemóveis em modo Wireless
```
