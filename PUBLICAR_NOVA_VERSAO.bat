@echo off
setlocal EnableExtensions
cd /d "%~dp0"
if "%~1"=="" (
    echo Uso: PUBLICAR_NOVA_VERSAO.bat 1.5.3
    echo.
    pause
    exit /b 1
)
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0FERRAMENTAS\publicar_versao.ps1" -Version "%~1"
set "RC=%ERRORLEVEL%"
echo.
pause
exit /b %RC%
