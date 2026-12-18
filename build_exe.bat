@echo off
rem Builds dist\SpectraSoft.exe (one file, runs on any Windows laptop, no Python needed).
rem Needs the project venv with the packages from requirements.txt.
cd /d "%~dp0"

rem Windows cannot replace an exe that is running, so stop here with a clear message.
tasklist /FI "IMAGENAME eq SpectraSoft.exe" 2>nul | find /I "SpectraSoft.exe" >nul
if not errorlevel 1 (
    echo.
    echo SpectraSoft.exe is still running. Close the app, then run this again.
    exit /b 1
)

.venv\Scripts\python tools\make_logo.py
if errorlevel 1 goto failed
.venv\Scripts\python -m PyInstaller --noconfirm SpectraSoft.spec
if errorlevel 1 goto failed

echo.
echo Done: dist\SpectraSoft.exe
exit /b 0

:failed
echo.
echo BUILD FAILED - dist\SpectraSoft.exe was not updated. Read the error above.
exit /b 1
