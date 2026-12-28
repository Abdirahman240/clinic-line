@echo off
cd /d "%~dp0"
title Clinic Waiting Line

python -c "import sys; sys.exit(sys.version_info < (3, 10))" >nul 2>nul
if errorlevel 1 (
  echo.
  echo  You need Python 3.10 or newer: https://www.python.org/downloads/
  echo  Tick "Add python.exe to PATH" when you install it, then run this again.
  echo.
  pause
  exit /b 1
)

if not exist .venv\Scripts\python.exe (
  echo  Setting up. This only happens the first time...
  python -m venv .venv
)
.venv\Scripts\python -m pip install -q --disable-pip-version-check -r requirements.txt
if errorlevel 1 (
  echo.
  echo  Setup did not finish. Check your internet connection and run this again.
  echo.
  pause
  exit /b 1
)

set OPEN_BROWSER=1
.venv\Scripts\python app.py
pause
