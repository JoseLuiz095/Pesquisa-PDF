@echo off
setlocal EnableExtensions
cd /d "%~dp0.."
set "REPO=JoseLuiz095/Pesquisa-PDF"
set "GH=gh"

echo ============================================================
echo Pesquisa PDF - Configurar GitHub
 echo ============================================================
echo Repositorio: https://github.com/%REPO%.git
echo.

where git >nul 2>nul
if errorlevel 1 (
    echo [ERRO] Git nao encontrado. Instale Git for Windows.
    pause
    exit /b 1
)

where gh >nul 2>nul
if errorlevel 1 (
    if exist "C:\Program Files\GitHub CLI\gh.exe" (
        set "GH=C:\Program Files\GitHub CLI\gh.exe"
    ) else (
        echo [ERRO] GitHub CLI nao encontrado. Instale GitHub CLI.
        pause
        exit /b 1
    )
)

"%GH%" auth status >nul 2>nul
if errorlevel 1 (
    "%GH%" auth login --web --git-protocol https
    if errorlevel 1 goto :erro
)

if not exist ".git" (
    git init
    if errorlevel 1 goto :erro
    git branch -M main
)

git remote get-url origin >nul 2>nul
if errorlevel 1 (
    git remote add origin https://github.com/%REPO%.git
) else (
    git remote set-url origin https://github.com/%REPO%.git
)

"%GH%" repo view "%REPO%" >nul 2>nul
if errorlevel 1 (
    echo [ERRO] O repositorio %REPO% nao foi localizado pela conta autenticada.
    goto :erro
)

echo.
echo GitHub configurado com sucesso.
echo Origin: https://github.com/%REPO%.git
pause
exit /b 0

:erro
echo.
echo [ERRO] Nao foi possivel concluir a configuracao do GitHub.
pause
exit /b 1
