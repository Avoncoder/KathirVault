@echo off
rem Builds KathirVault.exe (one file, everything inside) in this folder.
rem It uses the config, data, signature ... folders next to it.
rem Needs Python with requirements.txt and pyinstaller installed.
cd /d "%~dp0"
python -m PyInstaller --noconfirm --onefile --windowed --name KathirVault ^
  --icon "%~dp0assets\kathirvault.ico" --add-data "%~dp0assets;assets" --add-data "%~dp0kvdocs\webui;kvdocs\webui" ^
  --collect-all webview --collect-all clr_loader --collect-all pythonnet ^
  --collect-all ttkbootstrap --collect-all docxtpl --collect-all fitz --collect-all pymupdf ^
  --hidden-import win32com.client --hidden-import pythoncom --hidden-import pywintypes ^
  --distpath "%~dp0." --workpath "%~dp0build" --specpath "%~dp0build" ^
  kathirvault_app.py
echo.
echo Done: KathirVault.exe
pause
