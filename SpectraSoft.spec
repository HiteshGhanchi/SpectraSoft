# PyInstaller recipe for the SpectraSoft Windows app.
# Build:  .venv\Scripts\python -m PyInstaller --noconfirm SpectraSoft.spec
# Result: dist\SpectraSoft.exe  (one file; data.db is created next to it)
from PyInstaller.utils.hooks import collect_submodules

hidden = (
    collect_submodules("core")
    + collect_submodules("ui")
    + collect_submodules("import_data")
    + ["serial", "serial.tools.list_ports"]
)

a = Analysis(
    ["main.py"],
    pathex=["."],
    binaries=[],
    datas=[("assets", "assets"), ("import_data", "import_data")],
    hiddenimports=hidden,
    hookspath=[],
    runtime_hooks=[],
    excludes=["pytest", "tkinter", "matplotlib", "scipy", "IPython"],
    noarchive=False,
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name="SpectraSoft",
    icon="assets/spectrasoft.ico",
    debug=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
)
