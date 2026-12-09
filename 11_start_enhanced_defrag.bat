@echo off
chcp 65001 >nul
cd /d "%~dp0"
py -3.12 "%~dp0windows_cover_studio.py" start --mode gpu --profile vocals+defrag
set "rc=%errorlevel%"
pause
exit /b %rc%
