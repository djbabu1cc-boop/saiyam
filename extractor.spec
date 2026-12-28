# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec file for PDF Text & OCR Extractor (standalone Windows .exe)."""

from pathlib import Path
from PyInstaller.utils.hooks import collect_all, collect_submodules

block_cipher = None
project_root = Path(SPECPATH)

icon_file = project_root / "assets" / "icon.ico"

# Bundle rapidocr_onnxruntime config.yaml, ONNX models, and binaries
rapid_datas, rapid_binaries, rapid_hidden = collect_all("rapidocr_onnxruntime")

hiddenimports = [
    "pypdf",
    "pypdfium2",
    "PIL",
    "PIL.Image",
    "pytesseract",
    "openpyxl",
    "tkinter",
    "tkinter.ttk",
    "tkinter.filedialog",
    "tkinter.messagebox",
    "tkinter.scrolledtext",
]
hiddenimports += collect_submodules("src")
hiddenimports += rapid_hidden

a = Analysis(
    ["run_extractor.py"],
    pathex=[str(project_root)],
    binaries=rapid_binaries,
    datas=[
        (str(project_root / "assets"), "assets"),
        *rapid_datas,
    ],
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=["matplotlib", "scipy", "pandas"],
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    cipher=block_cipher,
    noarchive=False,
)

pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.zipfiles,
    a.datas,
    [],
    name="PDFTextOCRExtractor",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,  # GUI mode; change to True if you want a console window for CLI debugging
    disable_windowed_traceback=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=str(icon_file) if icon_file.is_file() else None,
)
