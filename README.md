# SnapLink (PC)

Use your Android phone as a webcam for your PC, over USB, Wi-Fi or Tailscale.
This repository holds only the PC side; the phone app is the APK.

The app and its messages are in Portuguese.

## Install

1. **On the phone (Android 7+):** install [SnapLink.apk](https://www.mediafire.com/file/aw7z1gvvzk76uyc/SnapLink.apk/file).
2. **On the PC (Linux):** download this repository (**Code > Download ZIP**, or `git clone`),
   keep the folder somewhere permanent (the app runs from it) and, inside the folder, run:

   ```bash
   ./pc/instalar.sh       # virtual webcam, adb, ffmpeg and PySide6 (asks for your password)
   ./pc/instalar-app.sh   # adds SnapLink to the applications menu
   ```

   Works on Arch, Manjaro, Debian, Ubuntu, Mint, Pop!_OS, Fedora and openSUSE.
   If the kernel was just updated, reboot first. With Secure Boot on, accept the "Enroll MOK" screen when rebooting.

3. **By cable:** turn on USB debugging on the phone. **Without a cable:** pick *Wireless* on the phone and type the code it shows into the PC app.

In other programs (Discord, OBS, the browser), the camera is called **SnapLink**.

## Windows (not polished yet)

Needs OBS Studio installed (the camera shows up as *OBS Virtual Camera*). In PowerShell, inside the folder:

```powershell
powershell -ExecutionPolicy Bypass -File pc\instalar-windows.ps1
```

## Terminal

```bash
snaplink              # connects to the phone and sends the video to the virtual webcam
snaplink --preview    # only shows the picture in a window
snaplink --find       # looks for phones in Wireless mode
```
