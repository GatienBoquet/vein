@echo off
if not "%~1"=="petit" (start "Vein et pi" /min cmd /c "%~f0" petit & exit /b)
cd /d "%~dp0"
wsl.exe python3 ./tester-vein.py
wsl.exe bash -lic "python3 ./course-next.py 3"
