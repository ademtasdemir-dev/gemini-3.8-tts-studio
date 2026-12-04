"""Entry point for Gemini 3.8 TTS Studio (Windows Dark Mode Desktop App)."""

from __future__ import annotations

import ctypes
import sys

import customtkinter as ctk

from config_manager import ConfigManager, get_executable_dir
from tts_engine import AudioPlayer, TTSEngine
from ui import GeminiTTSApp


def _configure_windows_shell_and_dpi() -> None:
    """Enable per-monitor DPI awareness and set explicit AppUserModelID on Windows."""
    if sys.platform != "win32":
        return
    try:
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(
            "AdemTasdemir.GeminiTTSStudio.1.0"
        )
    except Exception:
        pass
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except Exception:
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        except Exception:
            pass


def main() -> None:
    _configure_windows_shell_and_dpi()

    ctk.set_appearance_mode("dark")
    ctk.set_default_color_theme("blue")

    config = ConfigManager()
    engine = TTSEngine(app_dir=get_executable_dir())
    player = AudioPlayer()

    app = GeminiTTSApp(config=config, engine=engine, player=player)
    app.mainloop()


if __name__ == "__main__":
    main()
