# PyInstaller recipe for the Windows program (DEVELOPING.md, "Build the installer").
# Run from the project folder:  pyinstaller installer\PriceChangeExplainer.spec --noconfirm
# Output: dist\PriceChangeExplainer\PriceChangeExplainer.exe plus its _internal folder.
# Not bundled on purpose: .env, logs, output, tests, the full legacy data. The prompts and the
# sample data are copied next to the .exe by the Inno Setup script, as read-only files.
import os
import sys
from pathlib import Path

ROOT = Path(SPECPATH).parent

# Bundle the OpenSSL DLLs that belong to this Python, not another copy found on PATH (Git for
# Windows ships its own, and the wrong one breaks HTTPS: "DLL load failed while importing _ssl").
for d in (Path(sys.base_prefix) / "Library" / "bin", Path(sys.base_prefix) / "DLLs"):
    if d.is_dir():
        os.environ["PATH"] = str(d) + os.pathsep + os.environ.get("PATH", "")

a = Analysis(
    [str(ROOT / "src" / "run_app.py")],
    pathex=[str(ROOT / "src")],
    datas=[(str(ROOT / "src" / "pce" / "web"), "pce/web")],
    hiddenimports=["waitress", "openai"],
    excludes=["pytest", "matplotlib", "numpy", "pandas", "IPython", "PIL"],
    noarchive=False,
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz, a.scripts, [],
    exclude_binaries=True,
    name="PriceChangeExplainer",
    icon=str(ROOT / "installer" / "app.ico"),
    console=True,            # the launcher window: closing it stops the system (SUBMISSION.md 3.2)
    upx=False,
)
coll = COLLECT(exe, a.binaries, a.datas, name="PriceChangeExplainer", upx=False)
