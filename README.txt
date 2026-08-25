PESQUISA PDF - V1.5.8
=====================

Aplicativo desktop para localizar valores e textos em PDFs, incluindo PDFs
escaneados por OCR.

PASTAS PRINCIPAIS
-----------------
APP           codigo do aplicativo
CONFIG        configuracoes de exemplo
DOCUMENTACAO  instrucoes
FERRAMENTAS   scripts de desenvolvimento/publicacao
INSTALADOR    PyInstaller e Inno Setup
LOGS          logs de build/publicacao
RECURSOS      icone do aplicativo
REQUISITOS    dependencias Python
RUNTIME       Tesseract OCR portatil
SAIDA         build e instalador final

USO EM DESENVOLVIMENTO
----------------------
INICIAR_DESENVOLVIMENTO.bat

GERAR INSTALADOR
----------------
GERAR_INSTALADOR_EXE.bat

Resultado:
SAIDA\RELEASE\PesquisaPDF-Setup.exe
SAIDA\RELEASE\PesquisaPDF-Setup.exe.sha256

GITHUB - PRIMEIRA CONFIGURACAO
-----------------------------
CONFIGURAR_GITHUB_PRIMEIRA_VEZ.bat

PUBLICAR NOVA VERSAO
--------------------
PUBLICAR_NOVA_VERSAO.bat

O fluxo de publicacao da V1.5.7 segue o modelo da Automacao Agilize: o git push
do codigo e desejavel, mas uma falha de push nao bloqueia a tentativa de criar
a GitHub Release pelo GitHub CLI.

Fonte oficial de atualizacao do aplicativo:
https://github.com/JoseLuiz095/Pesquisa-PDF/releases/latest

O aplicativo NAO usa o VERSAO.txt remoto da branch main para anunciar updates.

DIAGNOSTICO GITHUB
------------------
FERRAMENTAS\11_DIAGNOSTICAR_GITHUB.bat

Mais detalhes:
DOCUMENTACAO\ATUALIZACOES_GITHUB.txt


ESPACO DE BUILD - V1.5.7
------------------------
O build agora reutiliza um unico ambiente em %%LOCALAPPDATA%%\PesquisaPDFBuild.
Arquivos temporarios sao apagados ao final do build.
Antes de publicar, mantenha pelo menos 2 GB livres no disco.
Se necessario, execute FERRAMENTAS\LIMPAR_TEMPORARIOS_BUILD.bat.

Nao mantenha varias pastas antigas ja compiladas em Downloads: cada versao antiga
pode conter centenas de MB em .buildenv, SAIDA e RUNTIME.

V1.5.8 - VISUALIZADOR DE OCORRENCIA
-----------------------------------
Ao clicar em um resultado, o Pesquisa PDF abre um visualizador interno na pagina
localizada e destaca em verde a palavra/valor encontrado. Isso funciona tanto em
PDF com texto quanto em PDF de imagem processado por OCR e nao depende de Edge,
Chrome ou Adobe Reader. O PDF original nao e alterado. O visualizador inclui zoom,
rolagem, pagina anterior/proxima e opcao de abrir no programa padrao do Windows.

Nesta versao o cache de pesquisa e atualizado para armazenar as coordenadas das
palavras. Na primeira pesquisa apos atualizar, PDFs ja conhecidos podem ser
reindexados uma unica vez para gerar essas coordenadas.
