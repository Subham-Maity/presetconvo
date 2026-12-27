@echo off
cd /d "%~dp0"
if not exist .venv\Scripts\python.exe (
  echo First start: installing, this takes a minute...
  python -m venv .venv || goto fail
  .venv\Scripts\python -m pip install -q --disable-pip-version-check -e . || goto fail
)
if "%~1"=="" (start "" .venv\Scripts\pythonw -m presetlut) else (.venv\Scripts\python -m presetlut %*)
exit /b
:fail
echo Setup failed. Install Python 3.10 or newer from python.org, delete the .venv folder and try again.
pause
