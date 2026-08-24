PESQUISA PDF - DESKTOP V1.5.2
==============================

ESTRUTURA DO PROJETO

PesquisaPDF_Desktop_V1_5_2\
|
|-- APP\
|   `-- pesquisa_pdf_app\        Codigo-fonte do aplicativo
|
|-- CONFIG\                     Arquivos modelo de configuracao
|
|-- DOCUMENTACAO\               Manuais do projeto
|
|-- FERRAMENTAS\                Scripts auxiliares de build/GitHub/OCR
|
|-- INSTALADOR\                 PyInstaller + Inno Setup
|
|-- LOGS\                       Logs de compilacao
|
|-- REQUISITOS\                 Dependencias Python
|
|-- RUNTIME\                    Runtime OCR portatil
|
|-- SAIDA\
|   |-- APP\                    Aplicativo compilado
|   |-- BUILD\                  Arquivos temporarios do PyInstaller
|   `-- RELEASE\                Instalador final para distribuicao
|
|-- GERAR_INSTALADOR_EXE.bat    Gera o instalador final
|-- INICIAR_DESENVOLVIMENTO.bat Executa pelo codigo-fonte
|-- CONFIGURAR_GITHUB_PRIMEIRA_VEZ.bat
|-- PUBLICAR_NOVA_VERSAO.bat
`-- VERSAO.txt

INSTALADOR
Execute:

  GERAR_INSTALADOR_EXE.bat

O resultado final sera:

  SAIDA\RELEASE\PesquisaPDF-Setup.exe
  SAIDA\RELEASE\PesquisaPDF-Setup.exe.sha256

A V1.5.2 procura automaticamente o Inno Setup nestes locais, entre outros:

  %LOCALAPPDATA%\Programs\Inno Setup 6\ISCC.exe
  C:\Program Files (x86)\Inno Setup 6\ISCC.exe
  C:\Program Files\Inno Setup 6\ISCC.exe

O primeiro caminho e especialmente importante quando o Inno Setup foi instalado
por usuario/winget.

DIAGNOSTICO
Se houver falha no build, execute:

  FERRAMENTAS\DIAGNOSTICO_BUILD.bat

E consulte:

  LOGS\gerar_instalador.log

GITHUB
Repositorio:

  https://github.com/JoseLuiz095/Pesquisa-PDF.git

Primeira configuracao:

  CONFIGURAR_GITHUB_PRIMEIRA_VEZ.bat

Publicar nova versao:

  PUBLICAR_NOVA_VERSAO.bat 1.5.3

USUARIO FINAL
Entregue somente:

  SAIDA\RELEASE\PesquisaPDF-Setup.exe

O usuario final nao precisa de Python, PyInstaller, Inno Setup ou Tesseract instalados.
