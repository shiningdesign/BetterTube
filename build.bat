@echo off
rem Packs BetterTube into dist\BetterTube\BetterTube.exe (pass --onefile for a single exe).
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
    python -m venv .venv || goto :error
)
".venv\Scripts\python.exe" -m pip install -q -r requirements.txt pyinstaller || goto :error
".venv\Scripts\python.exe" build.py %* || goto :error
pause
exit /b 0
:error
echo Build failed.
pause
exit /b 1
