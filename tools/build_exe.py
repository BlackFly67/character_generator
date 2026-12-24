"""Сборка Windows x64 из корня проекта: python tools/build_exe.py."""

import json
import os
import shutil
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from constants import APP_NAME, APP_VERSION


def write_version_file(path, filename):
    from PyInstaller.utils.win32.versioninfo import (
        FixedFileInfo, StringFileInfo, StringStruct, StringTable,
        VarFileInfo, VarStruct, VSVersionInfo,
    )

    version = (*map(int, APP_VERSION.split(".")), 0)
    info = VSVersionInfo(
        ffi=FixedFileInfo(filevers=version, prodvers=version),
        kids=[
            StringFileInfo([StringTable("040904B0", [
                StringStruct("FileDescription", APP_NAME),
                StringStruct("FileVersion", APP_VERSION),
                StringStruct("OriginalFilename", filename),
                StringStruct("ProductName", APP_NAME),
                StringStruct("ProductVersion", APP_VERSION),
            ])]),
            VarFileInfo([VarStruct("Translation", [1033, 1200])]),
        ],
    )
    path.write_text(str(info), encoding="utf-8")


def main():
    os.chdir(ROOT)
    work = ROOT / "build" / "windows"
    work.mkdir(parents=True, exist_ok=True)
    os.environ["PYINSTALLER_CONFIG_DIR"] = str(work / "cache")
    from PyInstaller.__main__ import run

    config = json.loads(Path("auto-py-to-exe.json").read_text(encoding="utf-8"))
    opts = {item["optionDest"]: item["value"] for item in config["pyinstallerOptions"]}
    name = f"CharacterGenerator-{APP_VERSION}"
    version_file = work / "version.txt"
    write_version_file(version_file, name + ".exe")
    args = [
        "--onefile", "--windowed", "--noconfirm", "--optimize", "2",
        "--name", name, "--version-file", str(version_file),
        "--specpath", str(work), "--workpath", str(work),
        "--log-level", "WARN",
    ]
    if Path(opts["icon_file"]).is_file():
        args += ["--icon", opts["icon_file"]]
    for resource in ("languages.json", "patterns.json", "style_presets.json"):
        args += ["--add-data", f"{ROOT / resource}{os.pathsep}."]
    for module in (
        "matplotlib", "scipy", "pandas", "cv2", "IPython", "PyQt5", "PyQt6",
        "PySide2", "PySide6", "setuptools", "pip", "pytest", "numpy.testing",
        "numpy.f2py", "pydoc_data", "PIL.ImageQt", "ssl", "_ssl", "_hashlib",
    ):
        args += ["--exclude-module", module]

    variants = {"plain": ["--noupx"]}
    if (Path(opts["upx_dir"]) / "upx.exe").is_file():
        variants["upx"] = ["--upx-dir", opts["upx_dir"]]
    candidates = []
    for variant, options in variants.items():
        folder = work / variant
        run([*args, *options, "--distpath", str(folder), str(ROOT / "main.py")])
        exe = folder / f"{name}.exe"
        print(f"{variant}  {exe.stat().st_size:,} bytes", flush=True)
        candidates.append(exe)

    smallest = min(candidates, key=lambda f: f.stat().st_size)
    dist = ROOT / "dist"
    dist.mkdir(exist_ok=True)
    print(shutil.copy2(smallest, dist / smallest.name))


if __name__ == "__main__":
    main()
