# -*- mode: python ; coding: utf-8 -*-
from pathlib import Path

project_root = Path(SPECPATH).parent
version_info = project_root / "INSTALADOR" / "version_info.txt"

app_source = project_root / "APP" / "pesquisa_pdf_app" / "desktop.py"

a = Analysis(
    [str(app_source)],
    pathex=[str(project_root / "APP"), str(project_root)],
    binaries=[],
    datas=[
        (str(project_root / "VERSAO.txt"), "."),
        (str(project_root / "CONFIG" / "config.example.ini"), "."),
        (str(project_root / "RECURSOS" / "icone_pesquisa_pdf.png"), "RECURSOS"),
        (str(project_root / "RECURSOS" / "icone_pesquisa_pdf.ico"), "RECURSOS"),
    ],
    hiddenimports=["PIL._tkinter_finder"],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="PesquisaPDF",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    version=str(version_info),
    icon=str(project_root / "RECURSOS" / "icone_pesquisa_pdf.ico"),
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=True,
    upx_exclude=[],
    name="PesquisaPDF",
)
