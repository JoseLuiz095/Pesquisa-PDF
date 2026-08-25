@echo off
setlocal EnableExtensions EnableDelayedExpansion
for %%I in ("%~dp0..") do set "ROOT=%%~fI"
cd /d "%ROOT%"

set "REPO=JoseLuiz095/Pesquisa-PDF"
set "REPO_URL=https://github.com/%REPO%.git"
set "SETUP=%ROOT%\SAIDA\RELEASE\PesquisaPDF-Setup.exe"
set "SHA_FILE=%SETUP%.sha256"
set "SOURCE_PUSH_OK=0"

where git.exe >nul 2>nul
if errorlevel 1 (
  echo [AVISO] Git nao encontrado. O codigo fonte nao sera sincronizado automaticamente.
)

set "GH=gh.exe"
where gh.exe >nul 2>nul
if errorlevel 1 if exist "%ProgramFiles%\GitHub CLI\gh.exe" set "GH=%ProgramFiles%\GitHub CLI\gh.exe"
if /I "%GH%"=="gh.exe" (
  where gh.exe >nul 2>nul
  if errorlevel 1 (
    echo GitHub CLI nao encontrado. Tentando instalar pelo WinGet...
    where winget.exe >nul 2>nul
    if not errorlevel 1 winget install --id GitHub.cli -e --source winget --accept-package-agreements --accept-source-agreements
    if exist "%ProgramFiles%\GitHub CLI\gh.exe" set "GH=%ProgramFiles%\GitHub CLI\gh.exe"
  )
)
if /I "%GH%"=="gh.exe" (
  where gh.exe >nul 2>nul
  if errorlevel 1 (
    echo GitHub CLI nao foi localizado. Instale em https://cli.github.com/
    pause
    exit /b 1
  )
)

"%GH%" auth status -h github.com >nul 2>nul
if errorlevel 1 (
  echo Autenticacao do GitHub CLI necessaria. O navegador sera aberto.
  "%GH%" auth login -h github.com --git-protocol https --web
  if errorlevel 1 (
    echo Falha ao autenticar no GitHub CLI.
    pause
    exit /b 1
  )
)

if "%~1"=="" (
  set "SUGGESTED="
  if exist "%ROOT%\VERSAO.txt" set /p SUGGESTED=<"%ROOT%\VERSAO.txt"
  if not defined SUGGESTED set "SUGGESTED=1.6.0"
  set /p VERSION=Informe a versao sem v [!SUGGESTED!]: 
  if not defined VERSION set "VERSION=!SUGGESTED!"
) else (
  set "VERSION=%~1"
)
if not defined VERSION exit /b 1

echo %VERSION%| findstr /r "^[0-9][0-9]*\.[0-9][0-9]*\.[0-9][0-9]*$" >nul
if errorlevel 1 (
  echo Versao invalida: %VERSION%
  pause
  exit /b 1
)

set "PORTABLE=%ROOT%\SAIDA\RELEASE\PesquisaPDF-Portatil-v%VERSION%.zip"
set "PORTABLE_SHA=%PORTABLE%.sha256"
>"%ROOT%\VERSAO.txt" echo %VERSION%

REM Prepara o Git, mas uma falha de push NAO bloqueia a Release.
where git.exe >nul 2>nul
if not errorlevel 1 (
  if not exist ".git" (
    git init >nul 2>nul
    git branch -M main >nul 2>nul
  )

  git remote get-url origin >nul 2>nul
  if errorlevel 1 (
    git remote add origin "%REPO_URL%" >nul 2>nul
  ) else (
    git remote set-url origin "%REPO_URL%" >nul 2>nul
  )

  REM Se a pasta veio de ZIP, tenta ancora-la no historico remoto.
  git rev-parse --verify HEAD >nul 2>nul
  if errorlevel 1 (
    echo Sincronizando historico da branch main...
    git fetch origin main >nul 2>nul
    if not errorlevel 1 (
      git reset origin/main >nul 2>nul
      git branch -M main >nul 2>nul
    ) else (
      echo [AVISO] Nao foi possivel buscar origin/main. A Release ainda sera tentada.
    )
  )
)

REM Gera o instalador localmente. A Release usa estes arquivos locais.
echo.
echo ============================================================
echo Gerando instalador da versao v%VERSION%
echo ============================================================
call "%ROOT%\GERAR_INSTALADOR_EXE.bat" --silent
if errorlevel 1 (
  echo Falha ao gerar o instalador local.
  pause
  exit /b 1
)
if not exist "%SETUP%" (
  echo Setup.exe nao encontrado: %SETUP%
  pause
  exit /b 1
)
if not exist "%SHA_FILE%" (
  echo SHA-256 nao encontrado: %SHA_FILE%
  pause
  exit /b 1
)
if not exist "%PORTABLE%" (
  echo [AVISO] Pacote portatil nao encontrado: %PORTABLE%
)

REM Sincroniza o codigo, mas segue para a Release mesmo se o push falhar.
where git.exe >nul 2>nul
if not errorlevel 1 if exist ".git" (
  git add -A
  git diff --cached --quiet
  if errorlevel 1 git commit -m "release source v%VERSION%"

  echo.
  echo Enviando codigo-fonte para origin/main...
  git push origin main
  if errorlevel 1 (
    echo [AVISO] O push do codigo falhou. A Release ainda sera publicada.
    echo [AVISO] Isso nao impede a atualizacao dos usuarios, desde que o GitHub CLI consiga criar a Release.
  ) else (
    set "SOURCE_PUSH_OK=1"
  )
)

set "TAG=v%VERSION%"
echo.
echo ============================================================
echo Publicando GitHub Release %TAG%
echo ============================================================
"%GH%" release view "%TAG%" --repo "%REPO%" >nul 2>nul
if errorlevel 1 (
  echo Criando Release %TAG% com instalador, SHA-256 e pacote portatil...
  if exist "%PORTABLE%" (
    "%GH%" release create "%TAG%" "%SETUP%" "%SHA_FILE%" "%PORTABLE%" "%PORTABLE_SHA%" --repo "%REPO%" --target main --title "Pesquisa PDF %TAG%" --notes "Atualizacao do Pesquisa PDF %TAG%." --latest
  ) else (
    "%GH%" release create "%TAG%" "%SETUP%" "%SHA_FILE%" --repo "%REPO%" --target main --title "Pesquisa PDF %TAG%" --notes "Atualizacao do Pesquisa PDF %TAG%." --latest
  )
  if errorlevel 1 (
    echo.
    echo Falha ao criar a Release no GitHub.
    echo Teste a conectividade com: FERRAMENTAS\11_DIAGNOSTICAR_GITHUB.bat
    pause
    exit /b 1
  )
) else (
  echo Release %TAG% ja existe. Atualizando os arquivos...
  if exist "%PORTABLE%" (
    "%GH%" release upload "%TAG%" "%SETUP%" "%SHA_FILE%" "%PORTABLE%" "%PORTABLE_SHA%" --repo "%REPO%" --clobber
  ) else (
    "%GH%" release upload "%TAG%" "%SETUP%" "%SHA_FILE%" --repo "%REPO%" --clobber
  )
  if errorlevel 1 (
    echo Falha ao atualizar os arquivos da Release.
    pause
    exit /b 1
  )
  "%GH%" release edit "%TAG%" --repo "%REPO%" --latest >nul 2>nul
)

REM Confirma os dois assets obrigatorios, igual ao fluxo da Automacao Agilize.
set "HAS_SETUP="
set "HAS_SHA="
for /f "delims=" %%J in ('"%GH%" release view "%TAG%" --repo "%REPO%" --json assets --jq ".assets[].name"') do (
  if /I "%%J"=="PesquisaPDF-Setup.exe" set "HAS_SETUP=1"
  if /I "%%J"=="PesquisaPDF-Setup.exe.sha256" set "HAS_SHA=1"
)
if not defined HAS_SETUP (
  echo Release criada sem PesquisaPDF-Setup.exe.
  pause
  exit /b 1
)
if not defined HAS_SHA (
  echo Release criada sem PesquisaPDF-Setup.exe.sha256.
  pause
  exit /b 1
)

echo.
echo ============================================================
echo RELEASE PUBLICADA COM SUCESSO
echo ============================================================
echo Versao: %TAG%
echo https://github.com/%REPO%/releases/tag/%TAG%
echo.
if "%SOURCE_PUSH_OK%"=="1" (
  echo Codigo-fonte: sincronizado com origin/main.
) else (
  echo Codigo-fonte: push nao confirmado. Isso pode ser enviado depois.
)
echo Atualizacao: ativa pela ultima GitHub Release.
echo O aplicativo NAO usa VERSAO.txt da branch main para decidir atualizacao.
echo.
pause
exit /b 0
