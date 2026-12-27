"""Build dist/PresetLUT/PresetLUT.exe, which runs without Python. Your reference photos are not included."""
import shutil
from pathlib import Path

import PyInstaller.__main__

ROOT = Path(__file__).resolve().parent.parent
WORK, APP = ROOT / "build", ROOT / "dist" / "PresetLUT"


def main():
    WORK.mkdir(exist_ok=True)
    start = WORK / "PresetLUT.py"
    start.write_text("import sys\nfrom presetlut.__main__ import main\nsys.exit(main())\n", encoding="utf-8")
    PyInstaller.__main__.run([
        str(start), "--name", "PresetLUT", "--windowed", "--noconfirm", "--log-level", "WARN",
        "--paths", str(ROOT), "--distpath", str(ROOT / "dist"), "--workpath", str(WORK), "--specpath", str(WORK),
        "--add-data", f"{ROOT / 'samples'}:samples", "--collect-all", "imagecodecs", "--collect-all", "imageio_ffmpeg",
        "--hidden-import", "win32com.client", "--hidden-import", "pythoncom",
        "--exclude-module", "tkinter", "--exclude-module", "matplotlib", "--exclude-module", "pytest"])
    (APP / "references").mkdir(exist_ok=True)
    shutil.copy(ROOT / "references" / "README.md", APP / "references")
    print("Built", APP / "PresetLUT.exe")


if __name__ == "__main__":
    main()
