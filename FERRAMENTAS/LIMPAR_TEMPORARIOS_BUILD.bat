@echo off
setlocal EnableExtensions
for %%I in ("%~dp0..") do set "ROOT=%%~fI"
cd /d "%ROOT%"

echo ============================================================
echo Pesquisa PDF - Limpar temporarios de build
 echo ============================================================
echo.
echo Serao removidos apenas arquivos GERADOS desta pasta:
echo   .buildenv ^(legado^)
echo   SAIDA\BUILD
echo   SAIDA\APP
echo   RUNTIME\tesseract
echo.
echo O instalador em SAIDA\RELEASE sera preservado.
echo.

if exist "%ROOT%\.buildenv" rmdir /s /q "%ROOT%\.buildenv"
if exist "%ROOT%\SAIDA\BUILD" rmdir /s /q "%ROOT%\SAIDA\BUILD"
if exist "%ROOT%\SAIDA\APP" rmdir /s /q "%ROOT%\SAIDA\APP"
if exist "%ROOT%\RUNTIME\tesseract" rmdir /s /q "%ROOT%\RUNTIME\tesseract"

echo Limpeza concluida.
echo.
echo Ambiente compartilhado de build preservado em:
echo %%LOCALAPPDATA%%\PesquisaPDFBuild\venv
pause
exit /b 0
