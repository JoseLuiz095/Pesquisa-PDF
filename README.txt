PESQUISA PDF - DESKTOP V1.5.3
==============================

ESTRUTURA DO PROJETO

PesquisaPDF_Desktop_V1_5_3\
|
|-- APP\                        Codigo-fonte do aplicativo
|-- CONFIG\                     Arquivos modelo de configuracao
|-- DOCUMENTACAO\               Manuais do projeto
|-- FERRAMENTAS\                Build, GitHub, OCR e diagnostico
|-- INSTALADOR\                 PyInstaller + Inno Setup
|-- LOGS\                       Logs de compilacao/publicacao
|-- RECURSOS\                   Icone oficial do aplicativo
|-- REQUISITOS\                 Dependencias Python
|-- RUNTIME\                    Runtime OCR portatil
|-- SAIDA\                      Aplicativo, build e Release final
|-- GERAR_INSTALADOR_EXE.bat
|-- INICIAR_DESENVOLVIMENTO.bat
|-- CONFIGURAR_GITHUB_PRIMEIRA_VEZ.bat
|-- PUBLICAR_NOVA_VERSAO.bat
`-- VERSAO.txt

ICONE UNIFICADO
---------------
O mesmo icone PDF + lupa e usado em:
- cabecalho do aplicativo;
- barra de titulo;
- barra de tarefas;
- PesquisaPDF.exe;
- atalhos do Windows;
- PesquisaPDF-Setup.exe.

INSTALADOR
----------
Execute:

  GERAR_INSTALADOR_EXE.bat

Resultado:

  SAIDA\RELEASE\PesquisaPDF-Setup.exe
  SAIDA\RELEASE\PesquisaPDF-Setup.exe.sha256

ATUALIZACOES
------------
Nao use somente git push para publicar uma atualizacao. O aplicativo procura
uma GitHub Release contendo o instalador e o SHA-256.

A forma recomendada agora e simplesmente dar duplo clique em:

  PUBLICAR_NOVA_VERSAO.bat

O script pergunta/sugere a nova versao e executa build + push + Release.

Repositorio oficial:

  https://github.com/JoseLuiz095/Pesquisa-PDF.git

DIAGNOSTICO
-----------
Build:
  LOGS\gerar_instalador.log

Publicacao:
  LOGS\publicar_versao.log

USUARIO FINAL
-------------
Entregue somente:

  SAIDA\RELEASE\PesquisaPDF-Setup.exe
