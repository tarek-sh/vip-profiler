@echo off
rem Build the portable program dist\VIP_Profiler_<version>_Portable.exe
rem Needs Python 3.12 (64-bit) from python.org, and internet for the first build.
cd /d "%~dp0"
if not exist ".venv-build\Scripts\python.exe" (
    py -3.12 -m venv .venv-build 2>nul || python -m venv .venv-build
    if errorlevel 1 (
        echo Python 3.12 is needed: https://www.python.org/downloads/windows/
        pause
        exit /b 1
    )
)
".venv-build\Scripts\python.exe" -m pip install -r packaging\requirements-build.txt
if errorlevel 1 goto failed
".venv-build\Scripts\python.exe" -m PyInstaller --noconfirm --clean packaging\vipprofiler.spec
if errorlevel 1 goto failed
echo.
echo Done. The program is in the folder dist.
pause
exit /b 0
:failed
echo.
echo The build failed. See the messages above.
pause
exit /b 1
