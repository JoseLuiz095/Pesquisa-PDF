@echo off
setlocal EnableExtensions
cd /d "%~dp0.."
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0preparar_ocr_portatil.ps1"
set "RC=%ERRORLEVEL%"
echo.
pause
exit /b %RC%
