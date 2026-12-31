# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec for FocusDesk desktop launcher spike."""

from pathlib import Path

from PyInstaller.utils.hooks import collect_data_files, collect_submodules

ROOT = Path(SPECPATH).resolve().parent

datas = [
    (str(ROOT / "frontend"), "frontend"),
    (str(ROOT / "backend" / "app" / "learning_config.json"), "backend/app"),
    (str(ROOT / "backend" / "app" / "game_config.json"), "backend/app"),
]
datas += collect_data_files("docx")
datas += collect_data_files("pptx")

hiddenimports = sorted(
    set(
        [
            "backend.app.main",
            "uvicorn.logging",
            "_cffi_backend",
        ]
        + collect_submodules("uvicorn.loops")
        + collect_submodules("uvicorn.protocols")
        + collect_submodules("uvicorn.lifespan")
        + collect_submodules("keyring.backends")
        + collect_submodules("argon2")
    )
)

a = Analysis(
    [str(ROOT / "packaging" / "desktop_spike.py")],
    pathex=[str(ROOT)],
    binaries=[],
    datas=datas,
    hiddenimports=hiddenimports,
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
    name="focusdesk",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=True,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name="focusdesk",
)
