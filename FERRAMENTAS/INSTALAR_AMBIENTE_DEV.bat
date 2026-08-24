@echo off
setlocal EnableExtensions
cd /d "%~dp0.."

echo ============================================================
echo Pesquisa PDF - Ambiente de desenvolvimento
echo ============================================================
echo.

where py >nul 2>nul
if not errorlevel 1 (
    set "PY=py -3"
) else (
    where python >nul 2>nul
    if errorlevel 1 (
        echo [ERRO] Python 3 nao encontrado.
        pause
        exit /b 1
    )
    set "PY=python"
)

if not exist ".venv\Scripts\python.exe" (
    echo [1/2] Criando .venv...
    %PY% -m venv .venv
    if errorlevel 1 goto :erro
) else (
    echo [1/2] .venv ja existe.
)

echo [2/2] Instalando dependencias...
".venv\Scripts\python.exe" -m pip install --disable-pip-version-check -r "REQUISITOS\app.txt"
if errorlevel 1 goto :erro

echo.
echo Ambiente pronto.
pause
exit /b 0

:erro
echo.
echo [ERRO] Falha ao preparar o ambiente de desenvolvimento.
pause
exit /b 1
