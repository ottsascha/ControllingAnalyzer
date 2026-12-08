"""Create a standalone desktop build on the current operating system."""
import argparse
import os
import platform
from pathlib import Path
import subprocess
import sys
import sysconfig

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[1]
NAME = "Controlling Analyzer"


def create_icon(path):
    """High-resolution app icon: an abstract cost analysis chart."""
    image = Image.new("RGBA", (1024, 1024), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)
    draw.rounded_rectangle((56, 56, 968, 968), radius=205, fill="#102D4A")
    draw.rounded_rectangle((88, 88, 936, 936), radius=180, outline="#345B76", width=5)
    draw.rounded_rectangle((220, 735, 804, 755), radius=10, fill="#B9D2E0")
    for x, top, color in ((263, 518, "#75B4D3"), (443, 395, "#4DC3C6"),
                          (623, 267, "#A8E5C5")):
        draw.rounded_rectangle((x, top, x + 135, 713), radius=27, fill=color)
    image.save(path)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tag", default="", help="Optionaler Zusatz für einen erneuten Build.")
    args = parser.parse_args()
    if args.tag and not args.tag.replace("-", "").replace("_", "").isalnum():
        parser.error("Der Zusatz darf nur Buchstaben, Zahlen, - und _ enthalten.")
    system = sys.platform
    arch = platform.machine()
    if system == "win32":
        if sysconfig.get_platform() != "win-amd64":
            parser.error("Der Windows-Build benötigt eine x64-Python-Installation.")
        os_name, arch = "windows", "x64"
    elif system in ("darwin", "linux"):
        os_name = "macos" if system == "darwin" else "linux"
    else:
        parser.error("Dieses Buildskript unterstützt Windows x64, macOS und Linux.")
    target = f"{os_name}-{arch}" + (f"-{args.tag}" if args.tag else "")
    dist = ROOT / "dist" / target
    work = ROOT / "build" / target
    if dist.exists() or work.exists():
        parser.error(f"Buildordner existiert schon. Für einen neuen Build --tag v2 angeben: {dist}")
    work.mkdir(parents=True)
    dist.mkdir(parents=True)
    icon_suffix = {"darwin": "icns", "win32": "ico"}.get(system, "png")
    icon = work / f"ControllingAnalyzer.{icon_suffix}"
    create_icon(icon)
    asset_path = ROOT / "controlling_analyzer" / "assets" / "dhzc"
    for name in ("cover.png", "body.png", "template.pptx"):
        if not (asset_path / name).is_file():
            raise FileNotFoundError(f"Benötigtes Design-Asset fehlt: {name}")
    command = [
        sys.executable, "-m", "PyInstaller",
        "--onedir", "--name", NAME,
        "--paths", str(ROOT),
        "--workpath", str(work / "pyinstaller"),
        "--distpath", str(dist),
        "--specpath", str(work),
        "--add-data", f"{asset_path}:controlling_analyzer/assets/dhzc",
        "--hidden-import", "matplotlib.backends.backend_agg",
        "--hidden-import", "reportlab.graphics.barcode",
    ]
    if system == "darwin":
        command.extend(["--windowed", "--icon", str(icon),
                        "--osx-bundle-identifier", "de.controllinganalyzer.desktop",
                        "--target-arch", arch])
    elif system == "win32":
        command.extend(["--windowed", "--icon", str(icon)])
    command.append(str(ROOT / "desktop_build" / "desktop_entry.py"))
    print(f"Erstelle {NAME} für {target} …", flush=True)
    subprocess.run(command, cwd=ROOT, check=True)
    if system == "darwin":
        app_path = dist / f"{NAME}.app"
        executable = app_path / "Contents" / "MacOS" / NAME
    else:
        app_path = dist / NAME
        executable = app_path / (f"{NAME}.exe" if system == "win32" else NAME)
    print("Paket-Selbsttest läuft …", flush=True)
    test_log = work / "self-test.txt"
    env = dict(os.environ, QT_QPA_PLATFORM="offscreen",
               CONTROLLING_ANALYZER_SELFTEST_LOG=str(test_log))
    result = subprocess.run([str(executable), "--self-test"], cwd=work, env=env, timeout=180)
    if test_log.is_file():
        print(test_log.read_text(encoding="utf-8").strip(), flush=True)
    result.check_returncode()
    if not test_log.is_file():
        raise RuntimeError("Das Startprogramm hat kein Selbsttest-Protokoll geschrieben.")
    print(f"BUILD UND SELBSTTEST ERFOLGREICH\n{app_path}", flush=True)


if __name__ == "__main__":
    main()
