"""PyInstaller build script for GeminiTTS.exe (Standalone Windows GUI)."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path


APP_NAME = "GeminiTTS"


def main() -> int:
    root = Path(__file__).resolve().parent
    icon_path = root / "assets" / "icon.ico"
    logo_path = root / "assets" / "logo.png"
    entry_script = root / "main.py"

    if not icon_path.is_file() or not logo_path.is_file():
        print("[FEHLER] assets/icon.ico oder assets/logo.png fehlt.")
        return 1

    # Clean previous build folder to ensure reproducible output
    build_dir = root / "build"
    if build_dir.exists():
        shutil.rmtree(build_dir, ignore_errors=True)

    sep = os.pathsep
    cmd = [
        sys.executable,
        "-m",
        "PyInstaller",
        "--noconfirm",
        "--clean",
        "--onefile",
        "--windowed",
        f"--name={APP_NAME}",
        f"--icon={icon_path}",
        f"--add-data={icon_path}{sep}assets",
        f"--add-data={logo_path}{sep}assets",
        "--collect-data=customtkinter",
        "--collect-data=certifi",
        "--collect-submodules=google.genai",
        "--collect-binaries=pygame",
        "--hidden-import=dotenv",
        str(entry_script),
    ]

    print("[INFO] Starte PyInstaller-Build fuer GeminiTTS.exe ...")
    proc = subprocess.run(cmd, cwd=str(root))
    if proc.returncode != 0:
        print(f"[FEHLER] PyInstaller beendet mit Code {proc.returncode}.")
        return proc.returncode

    exe_name = f"{APP_NAME}.exe" if sys.platform == "win32" else APP_NAME
    output_exe = root / "dist" / exe_name
    if not output_exe.is_file():
        print(f"[FEHLER] Erwartete Ausgabe nicht gefunden: {output_exe}")
        return 1

    size_mb = output_exe.stat().st_size / (1024 * 1024)
    print(f"[OK] Build erfolgreich: {output_exe} ({size_mb:.2f} MB)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
