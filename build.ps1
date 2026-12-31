# Builds dist\AMS2Telemetry.exe, the single file to give to each driver.
Set-Location $PSScriptRoot
if (-not (Test-Path .venv)) { python -m venv .venv }
& .venv\Scripts\python -m pip install -q --disable-pip-version-check pywebview pyinstaller
& .venv\Scripts\python -m PyInstaller --noconfirm --onefile --windowed --name AMS2Telemetry --icon logo.ico --add-data "ams2tel\web;ams2tel\web" desktop.py
# Builds dist\AMS2LapServer.exe, for the server laptop only.
& .venv\Scripts\python -m PyInstaller --noconfirm --onefile --console --name AMS2LapServer --icon logo.ico --add-data "ams2tel\web;ams2tel\web" lapserver.py
