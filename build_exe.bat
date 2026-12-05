@echo off
rem Builds dist\SpectraSoft.exe (one file, runs on any Windows laptop, no Python needed).
rem Needs the project venv with the packages from requirements.txt.
cd /d "%~dp0"
.venv\Scripts\python tools\make_logo.py
.venv\Scripts\python -m PyInstaller --noconfirm SpectraSoft.spec
echo.
echo Done: dist\SpectraSoft.exe
