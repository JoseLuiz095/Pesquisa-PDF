@echo off
setlocal EnableExtensions
cd /d "%~dp0"
call "%~dp0GERAR_INSTALADOR_EXE.bat"
exit /b %ERRORLEVEL%
