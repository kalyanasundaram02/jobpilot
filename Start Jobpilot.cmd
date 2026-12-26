@echo off
setlocal
cd /d "%~dp0"
title Jobpilot - Local job search
echo Starting Jobpilot. Keep this window open while using the app.
echo If the browser does not open, go to http://127.0.0.1:8741/
echo To stop the server, press Ctrl+C here.
echo.
if not exist "runtime\python.exe" goto missing
"runtime\python.exe" "app.py"
if errorlevel 1 pause
exit /b
:missing
echo Please extract the entire ZIP before running this launcher.
pause
