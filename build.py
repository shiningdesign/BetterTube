"""Pack BetterTube into a Windows .exe with PyInstaller.

Easiest:  double-click build.bat
Manual:   python build.py            -> dist/BetterTube/BetterTube.exe (folder app)
          python build.py --onefile  -> dist/BetterTube.exe (single file, slower start)

config.py is compiled INTO the app, so the packed app has no settings file
to edit. To change the blocked channels: edit config.py here and rebuild.
icon.ico in this folder is used for the .exe and the window icon.
"""

import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
NAME = "BetterTube"


def main():
    onefile = "--onefile" in sys.argv[1:]

    try:
        import PySide6  # noqa: F401
    except ImportError:
        sys.exit("PySide6 is not installed in this Python. Run build.bat, "
                 "or first: pip install -r requirements.txt")
    try:
        import PyInstaller.__main__ as pyinstaller
    except ImportError:
        subprocess.check_call([sys.executable, "-m", "pip", "install", "pyinstaller"])
        import PyInstaller.__main__ as pyinstaller

    args = [
        str(ROOT / "bettertube.py"),
        "--name", NAME,
        "--onefile" if onefile else "--onedir",
        "--windowed",            # no console window
        "--noconfirm",
        "--clean",
        "--distpath", str(ROOT / "dist"),
        "--workpath", str(ROOT / "build"),
        "--specpath", str(ROOT / "build"),
    ]
    icon = ROOT / "icon.ico"
    if icon.exists():
        # exe icon, plus a copy inside the bundle for the window/taskbar icon
        args += ["--icon", str(icon), "--add-data", f"{icon}{os.pathsep}."]

    # Bake config.py into the app as the compiled module "bettertube_config".
    cfg_dir = Path(tempfile.mkdtemp(prefix="bettertube_cfg_"))
    shutil.copy2(ROOT / "config.py", cfg_dir / "bettertube_config.py")
    args += ["--paths", str(cfg_dir), "--hidden-import", "bettertube_config"]
    try:
        pyinstaller.run(args)
    finally:
        shutil.rmtree(cfg_dir, ignore_errors=True)

    out_dir = ROOT / "dist" if onefile else ROOT / "dist" / NAME

    # PyInstaller's work folder holds a half-built BetterTube.exe that cannot
    # run on its own; remove it so the only exe left is the real one in dist.
    shutil.rmtree(ROOT / "build", ignore_errors=True)

    exe = out_dir / (NAME + (".exe" if sys.platform == "win32" else ""))
    print(f"\nBuilt: {exe}")
    print("Settings from config.py are compiled in; rebuild to change them.")


if __name__ == "__main__":
    main()
