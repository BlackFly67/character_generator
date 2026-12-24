"""Сборка Windows x64 из корня проекта: python tools/build_exe.py."""

import json
import os
import shutil
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from constants import APP_NAME, APP_VERSION

AUTHOR = "BlackFly67"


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
                StringStruct("Author", AUTHOR),
                StringStruct("CompanyName", AUTHOR),
                StringStruct("FileDescription", APP_NAME),
                StringStruct("FileVersion", APP_VERSION),
                StringStruct("LegalCopyright", AUTHOR),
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
    args += ["--hidden-import", "secrets"]
    for module in (
        "matplotlib", "scipy", "pandas", "cv2", "IPython", "PyQt5", "PyQt6",
        "PySide2", "PySide6", "setuptools", "pip", "pytest", "numpy.testing",
        "numpy.f2py", "pydoc_data", "PIL.ImageQt", "ssl", "_ssl", "_hashlib",
        "PIL.AvifImagePlugin", "PIL.BlpImagePlugin", "PIL.BufrStubImagePlugin",
        "PIL.CurImagePlugin", "PIL.DcxImagePlugin", "PIL.DdsImagePlugin",
        "PIL.EpsImagePlugin", "PIL.FitsImagePlugin", "PIL.FliImagePlugin",
        "PIL.FpxImagePlugin", "PIL.FtexImagePlugin", "PIL.GbrImagePlugin",
        "PIL.GribStubImagePlugin", "PIL.Hdf5StubImagePlugin",
        "PIL.IcnsImagePlugin", "PIL.IcoImagePlugin", "PIL.ImImagePlugin",
        "PIL.ImtImagePlugin", "PIL.IptcImagePlugin", "PIL.Jpeg2KImagePlugin",
        "PIL.McIdasImagePlugin", "PIL.MicImagePlugin", "PIL.MpegImagePlugin",
        "PIL.MspImagePlugin", "PIL.PalmImagePlugin",
        "PIL.PcdImagePlugin", "PIL.PcxImagePlugin", "PIL.PdfImagePlugin",
        "PIL.PixarImagePlugin", "PIL.PpmImagePlugin", "PIL.PsdImagePlugin",
        "PIL.QoiImagePlugin", "PIL.SgiImagePlugin", "PIL.SpiderImagePlugin",
        "PIL.SunImagePlugin", "PIL.TgaImagePlugin", "PIL.WmfImagePlugin",
        "PIL.XVThumbImagePlugin", "PIL.XbmImagePlugin", "PIL.XpmImagePlugin",
        "PIL.ImageShow", "PIL.ImageWin",
        "numpy.fft", "numpy.polynomial", "numpy.ma", "numpy.rec",
        "numpy.char", "numpy.strings", "numpy._core._multiarray_tests",
        "asyncio", "multiprocessing", "concurrent", "email", "http",
        "urllib", "xml", "xmlrpc", "html", "_pyrepl", "pydoc", "pdb",
        "unittest", "doctest", "ftplib", "imaplib", "poplib", "smtplib",
        "nntplib", "telnetlib",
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
