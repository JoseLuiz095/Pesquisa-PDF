@echo off
setlocal EnableExtensions
for %%I in ("%~dp0..") do set "ROOT=%%~fI"
cd /d "%ROOT%"
set "REPO=JoseLuiz095/Pesquisa-PDF"
set "REPO_URL=https://github.com/%REPO%.git"

set "GH=gh.exe"
where gh.exe >nul 2>nul
if errorlevel 1 if exist "%ProgramFiles%\GitHub CLI\gh.exe" set "GH=%ProgramFiles%\GitHub CLI\gh.exe"

echo ============================================================
echo Pesquisa PDF - Diagnostico GitHub
echo ============================================================
echo Repositorio: %REPO%
echo.

echo [1] Teste HTTPS com Git...
where git.exe >nul 2>nul
if errorlevel 1 (
  echo [ERRO] Git nao encontrado.
) else (
  git ls-remote "%REPO_URL%" HEAD
  if errorlevel 1 (echo [ERRO] Git nao conseguiu acessar github.com:443.) else (echo [OK] Git acessou o repositorio.)
)

echo.
echo [2] GitHub CLI...
"%GH%" --version
if errorlevel 1 (
  echo [ERRO] GitHub CLI nao encontrado.
  goto :fim
)
"%GH%" auth status -h github.com

echo.
echo [3] API do repositorio...
"%GH%" api "repos/%REPO%" --jq ".full_name + \" | branch: \" + .default_branch"
if errorlevel 1 (echo [ERRO] API do GitHub indisponivel.) else (echo [OK] API do GitHub acessivel.)

echo.
echo [4] Releases existentes...
"%GH%" release list --repo "%REPO%" --limit 10
if errorlevel 1 (echo [ERRO] Nao foi possivel consultar Releases.)

echo.
echo [5] Ultima Release...
"%GH%" api "repos/%REPO%/releases/latest" --jq ".tag_name"
if errorlevel 1 (
  echo [INFO] Ainda nao existe uma Release publicada ou a API esta indisponivel.
) else (
  echo [OK] Canal de atualizacao publicado.
)

:fim
echo.
pause
