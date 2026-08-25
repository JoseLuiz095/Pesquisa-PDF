PESQUISA PDF - V1.6.0
=====================

Aplicativo desktop para localizar valores, codigos e textos em PDFs, inclusive
PDFs escaneados/imagem com OCR.

DISTRIBUICAO PARA USUARIO FINAL
-------------------------------
O usuario final NAO deve executar INICIAR_DESENVOLVIMENTO.bat e NAO precisa ter
Python instalado.

No computador de desenvolvimento execute:
GERAR_DISTRIBUICAO.bat

Sao gerados em SAIDA\RELEASE:
- PesquisaPDF-Setup.exe                  -> recomendado; instala por usuario, sem admin
- PesquisaPDF-Setup.exe.sha256
- PesquisaPDF-Portatil-v1.6.0.zip        -> fallback sem instalacao
- PesquisaPDF-Portatil-v1.6.0.zip.sha256

O Setup instala em %%LOCALAPPDATA%%\Programs\PesquisaPDF, com
PrivilegesRequired=lowest. Portanto nao precisa de credencial administrativa.
Python, PyMuPDF e Tesseract ficam empacotados no aplicativo final.

PESQUISA V1.6.0
---------------
- numeros sao pesquisados de forma exata;
- 423 nao encontra 343423859 nem 1423;
- 423 encontra o valor 423,00;
- 7043,51 encontra 7.043,51;
- CPF/CNPJ/codigos estruturados precisam corresponder ao token completo;
- textos curtos respeitam limites de palavra;
- se a pesquisa rapida nao encontrar, o sistema faz OCR profundo automaticamente
  para cobrir PDFs hibridos e conteudo visual que nao entrou na camada de texto.

VISUALIZADOR
------------
Ao clicar em um resultado, o PDF abre dentro do Pesquisa PDF:
- ocorrencia atual em verde;
- demais ocorrencias da mesma pesquisa em amarelo;
- Ctrl+F pesquisa dentro do PDF;
- Enter/F3 proxima ocorrencia;
- Shift+Enter/Shift+F3 ocorrencia anterior;
- setas para cima/baixo rolam o documento;
- Page Up/Page Down rolam por tela;
- Ctrl + / Ctrl - ajustam zoom.

GITHUB / ATUALIZACAO
--------------------
Repositorio:
https://github.com/JoseLuiz095/Pesquisa-PDF.git

Fonte oficial do atualizador:
https://github.com/JoseLuiz095/Pesquisa-PDF/releases/latest

Para publicar:
PUBLICAR_NOVA_VERSAO.bat

O publicador gera a distribuicao, tenta sincronizar o codigo e cria/atualiza a
GitHub Release. Setup + SHA-256 continuam sendo os assets obrigatorios para a
atualizacao automatica. O pacote portatil tambem e anexado quando disponivel.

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
RUNTIME       Tesseract temporario no build
SAIDA         distribuicao final

DESENVOLVIMENTO
---------------
INICIAR_DESENVOLVIMENTO.bat exige Python e serve SOMENTE para desenvolvimento.
Nao leve a pasta do projeto para a estacao do usuario.
