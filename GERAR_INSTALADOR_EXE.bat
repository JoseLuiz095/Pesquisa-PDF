@echo off
setlocal EnableExtensions
cd /d "%~dp0"

cls
echo ============================================================
echo Pesquisa PDF - Gerador do Instalador EXE
echo ============================================================
echo.

powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0FERRAMENTAS\gerar_instalador.ps1"
set "RC=%ERRORLEVEL%"

echo.
if not "%RC%"=="0" (
    echo Consulte tambem: LOGS\gerar_instalador.log
)
pause
exit /b %RC%
