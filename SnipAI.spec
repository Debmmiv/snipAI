# Build with:  pyinstaller snipai.spec
# Produces dist/SnipAI.exe (one file, no console window).
from PyInstaller.utils.hooks import collect_submodules

hidden = (
    collect_submodules("winrt")            # Windows OCR projection (loaded dynamically)
    + ["keyring.backends.Windows", "pytesseract"]
)

a = Analysis(
    ["src/snipai/__main__.py"],
    pathex=["src"],
    binaries=[],
    datas=[],
    hiddenimports=hidden,
    hookspath=[],
    runtime_hooks=[],
    excludes=["tkinter"],
    noarchive=False,
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name="SnipAI",
    debug=False,
    strip=False,
    upx=False,
    runtime_tmpdir=None,
    console=False,
)
