@echo off
setlocal EnableExtensions
for %%I in ("%~dp0..") do set "ROOT=%%~fI"
cd /d "%ROOT%"

set "REPO=JoseLuiz095/Pesquisa-PDF"
set "REPO_URL=https://github.com/%REPO%.git"

where git.exe >nul 2>nul || (
  echo Git nao encontrado.
  pause
  exit /b 1
)

if not exist ".git" git init
git branch -M main >nul 2>nul
git remote remove origin >nul 2>nul
git remote add origin "%REPO_URL%"

echo ============================================================
echo Pesquisa PDF - GitHub
echo ============================================================
echo Remote configurado:
git remote -v

echo.
echo Validando acesso ao repositorio...
git ls-remote origin >nul 2>nul
if errorlevel 1 (
  echo.
  echo [ATENCAO] O repositorio nao esta acessivel neste momento.
  echo Repositorio esperado:
  echo https://github.com/%REPO%
  echo.
  echo Isso pode ser bloqueio de rede, proxy, VPN ou indisponibilidade temporaria.
  pause
  exit /b 2
)

echo [OK] Repositorio acessivel.
pause
exit /b 0
