# PyInstaller-Bauplan. Aufruf im Projektordner: pyinstaller packaging/navigator.spec
from pathlib import Path

from PyInstaller.utils.hooks import collect_all, collect_data_files, copy_metadata

ROOT = Path(SPECPATH).parent
datas = [(str(ROOT / "config" / "*.yaml"), "config")]
binaries, hidden = [], []
# Pakete, die Teile erst zur Laufzeit laden
for package in ("navigator", "streamlit", "cvxpy", "clarabel", "hmmlearn", "curl_cffi", "yfinance"):
    d, b, h = collect_all(package, include_py_files=package == "navigator")
    datas, binaries, hidden = datas + d, binaries + b, hidden + h
for package in ("plotly", "certifi"):
    datas += collect_data_files(package)
for package in ("streamlit", "plotly", "cvxpy", "pandas", "pyarrow"):
    datas += copy_metadata(package)
hidden += ["xlrd", "openpyxl", "lxml.etree", "pyarrow.parquet", "webview", "clr"]

analysis = Analysis(
    [str(ROOT / "packaging" / "start.py")],
    pathex=[str(ROOT / "src")],
    datas=datas,
    binaries=binaries,
    hiddenimports=hidden,
    excludes=["tkinter", "pytest", "mypy", "ruff", "IPython", "matplotlib"],
)
pyz = PYZ(analysis.pure)
common = {"exclude_binaries": True, "icon": str(ROOT / "packaging" / "navigator.ico"), "upx": False}
window = EXE(pyz, analysis.scripts, name="Allokations-Navigator", console=False, **common)
cli = EXE(pyz, analysis.scripts, name="navigator-cli", console=True, **common)
COLLECT(window, cli, analysis.binaries, analysis.datas, name="Allokations-Navigator", upx=False)
