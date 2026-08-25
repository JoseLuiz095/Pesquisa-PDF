@echo off
setlocal EnableExtensions
for %%I in ("%~dp0..") do set "ROOT=%%~fI"
cd /d "%ROOT%"
set "PYTHONPATH=%ROOT%\APP"

set "PY="
if exist "%ROOT%\.buildenv\Scripts\python.exe" set "PY=%ROOT%\.buildenv\Scripts\python.exe"
if not defined PY where py.exe >nul 2>nul && set "PY=py -3"
if not defined PY where python.exe >nul 2>nul && set "PY=python"
if not defined PY (
  echo Python nao encontrado.
  pause
  exit /b 1
)

echo ============================================================
echo Pesquisa PDF - Diagnostico de atualizacao
echo ============================================================
echo Fonte oficial:
echo https://github.com/JoseLuiz095/Pesquisa-PDF/releases/latest
echo.
%PY% -m pesquisa_pdf_app.updater

echo.
echo O atualizador considera SOMENTE a ultima GitHub Release.
echo VERSAO.txt da branch main nao anuncia atualizacao.
echo.
echo Log: %%LOCALAPPDATA%%\PesquisaPDF\logs\update.log
pause
