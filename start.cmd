@echo off
setlocal
cd /d "%~dp0"
if exist ".venv\Scripts\python.exe" goto local
where py.exe >nul 2>nul
if not errorlevel 1 goto launcher
where python.exe >nul 2>nul
if not errorlevel 1 goto python
echo Install Python 3.11 or later, then run start.cmd again.
exit /b 2

:local
".venv\Scripts\python.exe" "code\launch.py" %*
exit /b %errorlevel%

:launcher
py -3 "code\launch.py" %*
exit /b %errorlevel%

:python
python "code\launch.py" %*
exit /b %errorlevel%
