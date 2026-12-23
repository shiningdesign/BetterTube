@echo off
rem BetterTube launcher: creates a local venv on first run, then starts the app.
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
    echo Setting up BetterTube for the first time...
    python -m venv .venv || goto :error
    ".venv\Scripts\python.exe" -m pip install -r requirements.txt || goto :error
)
start "" ".venv\Scripts\pythonw.exe" bettertube.py
exit /b 0
:error
echo Setup failed. Check that Python 3.9+ is on PATH.
pause
