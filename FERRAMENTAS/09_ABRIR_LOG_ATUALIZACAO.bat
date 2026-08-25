@echo off
setlocal
set "LOG=%LOCALAPPDATA%\PesquisaPDF\logs\update.log"
if exist "%LOG%" (
  notepad "%LOG%"
) else (
  echo O log ainda nao existe:
  echo %LOG%
  pause
)
