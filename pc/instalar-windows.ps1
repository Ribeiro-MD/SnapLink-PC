# Instala o SnapLink no Windows 10/11: Python, ffmpeg, adb, OBS Studio (dá a câmara virtual)
# e as bibliotecas Python. No fim cria um atalho "SnapLink" no menu Iniciar.
# Correr numa consola PowerShell normal (não precisa de administrador; o winget pede o que precisar):
#   powershell -ExecutionPolicy Bypass -File pc\instalar-windows.ps1
$ErrorActionPreference = "Stop"
$here = Split-Path -Parent $MyInvocation.MyCommand.Path

if (-not (Get-Command winget -ErrorAction SilentlyContinue)) {
    Write-Error "Falta o winget: instala o 'App Installer' da Microsoft Store e volta a correr."
}

# winget devolve erro quando o programa já está instalado; isso não é problema
foreach ($id in "Python.Python.3.12", "Gyan.FFmpeg", "Google.PlatformTools", "OBSProject.OBSStudio") {
    Write-Host "== $id"
    winget install --id $id -e --silent --accept-source-agreements --accept-package-agreements
}

# O winget muda o PATH, mas esta consola ainda tem o antigo
$env:Path = [Environment]::GetEnvironmentVariable("Path", "Machine") + ";" +
            [Environment]::GetEnvironmentVariable("Path", "User")

$py = (Get-Command python -ErrorAction SilentlyContinue).Source
if (-not $py -or $py -like "*WindowsApps*") {
    # o "python" da pasta WindowsApps é só um atalho para a Store
    $py = Get-ChildItem "$env:LOCALAPPDATA\Programs\Python\Python3*\python.exe" -ErrorAction SilentlyContinue | Select-Object -Last 1 -ExpandProperty FullName
}
if (-not $py) { Write-Error "Não encontrei o Python. Fecha esta consola, abre outra e corre outra vez." }

& $py -m pip install --upgrade --user pyside6 pyvirtualcam numpy
if ($LASTEXITCODE -ne 0) { Write-Error "O pip falhou." }

$pyw = Join-Path (Split-Path $py) "pythonw.exe"
$link = Join-Path ([Environment]::GetFolderPath("Programs")) "SnapLink.lnk"
$shell = New-Object -ComObject WScript.Shell
$shortcut = $shell.CreateShortcut($link)
$shortcut.TargetPath = $pyw
$shortcut.Arguments = "`"$here\ribeiromd_link_gui.py`""
$shortcut.WorkingDirectory = $here
$shortcut.Description = "Usa o telemóvel Android como webcam do PC"
$shortcut.Save()

Write-Host ""
Write-Host "Pronto: procura 'SnapLink' no menu Iniciar."
Write-Host "A webcam chama-se 'OBS Virtual Camera' nos outros programas (o OBS não precisa de estar aberto)."
