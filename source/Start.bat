@echo off
rem Starts the tool from the source (needs Python and requirements.txt). Staff use KathirVault.exe instead.
cd /d "%~dp0"
python kathirvault_app.py
if errorlevel 1 pause
