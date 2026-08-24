@echo off
setlocal EnableExtensions
cd /d "%~dp0"

echo ============================================================
echo Pesquisa PDF - Publicar nova versao
 echo ============================================================
echo.

set "VERSION=%~1"
if not defined VERSION (
    powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0FERRAMENTAS\publicar_versao.ps1"
) else (
    powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0FERRAMENTAS\publicar_versao.ps1" -Version "%VERSION%"
)

set "RC=%ERRORLEVEL%"
echo.
if "%RC%"=="0" (
    echo Publicacao concluida.
) else (
    echo A publicacao nao foi concluida. Consulte LOGS\publicar_versao.log.
)
echo.
pause
exit /b %RC%
