@echo off
if not "%~1"=="petit" (start "Essais de Vein" /min cmd /c "%~f0" petit & exit /b)
cd /d "%~dp0"
wsl.exe python3 ./tester-vein.py
