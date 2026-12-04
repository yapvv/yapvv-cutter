@echo off
cd /d "%~dp0"
set "PYTHONUTF8=1"
if exist "runtime\READY" goto portable
if not exist ".venv\Scripts\python.exe" (
  echo Please run Install.cmd first.
  pause
  exit /b 1
)
".venv\Scripts\python.exe" studio.py
if errorlevel 1 pause

exit /b %errorlevel%
:portable
set "PYTHONDONTWRITEBYTECODE=1"
"runtime\python\python.exe" portable.py
if errorlevel 1 pause
