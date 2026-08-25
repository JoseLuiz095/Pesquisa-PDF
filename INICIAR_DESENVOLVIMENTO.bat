@echo off
setlocal EnableExtensions
cd /d "%~dp0"

echo [DESENVOLVIMENTO] Este arquivo exige Python e nao deve ser usado nas estacoes dos usuarios.
echo [DESENVOLVIMENTO] Para usuarios, gere SAIDA\RELEASE com GERAR_DISTRIBUICAO.bat.
echo.

if not exist ".venv\Scripts\pythonw.exe" (
    call "%~dp0FERRAMENTAS\INSTALAR_AMBIENTE_DEV.bat"
    if errorlevel 1 exit /b 1
)

set "PYTHONPATH=%~dp0APP"
start "" ".venv\Scripts\pythonw.exe" -m pesquisa_pdf_app.desktop
exit /b 0
