@echo off
chcp 65001 >nul
cd /d "%~dp0"
set "PYTHONUTF8=1"
set "PYTHONIOENCODING=utf-8"

if "%~1"=="" (
    py -3.12 "%~dp0windows_cover_studio.py" start
) else if /i "%~1"=="install" (
    py -3.12 "%~dp0windows_cover_studio.py" %*
) else if /i "%~1"=="install-dettato" (
    py -3.12 "%~dp0windows_cover_studio.py" %*
) else if /i "%~1"=="install-enhanced" (
    py -3.12 "%~dp0windows_cover_studio.py" %*
) else if /i "%~1"=="check" (
    py -3.12 "%~dp0windows_cover_studio.py" %*
) else if /i "%~1"=="start" (
    py -3.12 "%~dp0windows_cover_studio.py" %*
) else if /i "%~1"=="-h" (
    py -3.12 "%~dp0windows_cover_studio.py" --help
) else if /i "%~1"=="--help" (
    py -3.12 "%~dp0windows_cover_studio.py" --help
) else (
    py -3.12 "%~dp0windows_cover_studio.py" start %*
)

set "rc=%errorlevel%"
if not "%rc%"=="0" (
    echo.
    echo ERROR: command failed with exit code %rc%.
)
echo.
pause
exit /b %rc%
