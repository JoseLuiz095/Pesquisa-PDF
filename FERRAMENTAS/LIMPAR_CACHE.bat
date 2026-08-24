@echo off
setlocal EnableExtensions
set "CACHE=%LOCALAPPDATA%\PesquisaPDF\data"
if not exist "%CACHE%" (
    echo Nenhum cache foi encontrado.
    pause
    exit /b 0
)
del /q "%CACHE%\pesquisa_pdf_*.db" 2>nul
del /q "%CACHE%\pesquisa_pdf_*.db-wal" 2>nul
del /q "%CACHE%\pesquisa_pdf_*.db-shm" 2>nul
echo Cache removido de %CACHE%.
echo Nenhum PDF foi alterado.
pause
