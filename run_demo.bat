@echo off
rem Khadamni - one-click local demo for Windows
cd /d "%~dp0"
if not exist .venv (
  echo Creating the virtual environment...
  python -m venv .venv || (echo Python 3.10+ is required: https://www.python.org/downloads/ & pause & exit /b 1)
)
call .venv\Scripts\activate.bat
echo Installing the dependencies...
if exist wheels (
  pip install --disable-pip-version-check -q --find-links wheels -r requirements.txt || (pause & exit /b 1)
) else (
  pip install --disable-pip-version-check -q -r requirements.txt || (pause & exit /b 1)
)
python manage.py migrate --noinput
python manage.py seed_demo --reset
echo.
echo  Khadamni is running at http://127.0.0.1:8000/   (password of every demo account: khadamni2026)
echo  Close this window to stop the server.
start "" http://127.0.0.1:8000/
python manage.py runserver
