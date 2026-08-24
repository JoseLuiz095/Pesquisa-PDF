from pathlib import Path
import re

root = Path(__file__).resolve().parent.parent
version = (root / "VERSAO.txt").read_text(encoding="utf-8").strip()
if not re.fullmatch(r"\d+\.\d+\.\d+", version):
    raise SystemExit(f"Versao invalida: {version}")
major, minor, patch = (int(x) for x in version.split("."))
quad = f"{major}.{minor}.{patch}.0"
content = f'''# UTF-8
VSVersionInfo(
  ffi=FixedFileInfo(
    filevers=({major}, {minor}, {patch}, 0),
    prodvers=({major}, {minor}, {patch}, 0),
    mask=0x3f,
    flags=0x0,
    OS=0x40004,
    fileType=0x1,
    subtype=0x0,
    date=(0, 0)
  ),
  kids=[
    StringFileInfo([
      StringTable(
        u'041604E4',
        [
          StringStruct(u'CompanyName', u'Moveis Linhares'),
          StringStruct(u'FileDescription', u'Pesquisa PDF - Localizador de Documentos'),
          StringStruct(u'FileVersion', u'{quad}'),
          StringStruct(u'InternalName', u'PesquisaPDF'),
          StringStruct(u'OriginalFilename', u'PesquisaPDF.exe'),
          StringStruct(u'ProductName', u'Pesquisa PDF'),
          StringStruct(u'ProductVersion', u'{version}')
        ]
      )
    ]),
    VarFileInfo([VarStruct(u'Translation', [1046, 1252])])
  ]
)
'''
out = root / "INSTALADOR" / "version_info.txt"
out.write_text(content, encoding="utf-8")
print(out)
