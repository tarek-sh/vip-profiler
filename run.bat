@echo off
rem Start VIP Profiler. The first start creates a local Python environment (needs internet once).
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
    echo Creating Python environment...
    py -3 -m venv .venv 2>nul || python -m venv .venv
    if errorlevel 1 (
        echo Python 3.10 or newer is needed: https://www.python.org/downloads/windows/
        pause
        exit /b 1
    )
    ".venv\Scripts\python.exe" -m pip install --upgrade pip
    ".venv\Scripts\python.exe" -m pip install -r requirements.txt
    if errorlevel 1 (
        echo Installing packages failed.
        pause
        exit /b 1
    )
)
start "" ".venv\Scripts\pythonw.exe" -m vipprofiler %*
