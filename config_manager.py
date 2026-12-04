"""Configuration and persistence manager for Gemini 3.8 TTS Studio."""

from __future__ import annotations

import copy
import json
import os
import sys
import tempfile
from pathlib import Path
from typing import Any

try:
    from dotenv import load_dotenv
except ImportError:  # pragma: no cover - fallback when dotenv isn't installed yet
    load_dotenv = None


MAX_HISTORY_ITEMS = 25


def is_frozen() -> bool:
    """Return True when running from a PyInstaller bundle."""
    return bool(getattr(sys, "frozen", False))


def get_resource_path(relative_path: str | Path) -> Path:
    """Resolve bundled read-only resources (works in source and PyInstaller _MEIPASS)."""
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))
    return base / Path(relative_path)


def get_executable_dir() -> Path:
    """Return directory containing the running .exe (frozen) or script (source)."""
    if is_frozen():
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent


def get_default_data_dir() -> Path:
    """Return writable user-data directory for config.json and app state."""
    if is_frozen():
        if sys.platform == "win32":
            appdata = os.environ.get("APPDATA")
            base = Path(appdata) if appdata else Path.home() / "AppData" / "Roaming"
            return base / "GeminiTTSStudio"
        return Path.home() / ".config" / "GeminiTTSStudio"
    return Path(__file__).resolve().parent


class ConfigManager:
    """Manages persistent settings in config.json and .env API key fallback."""

    def __init__(
        self,
        app_dir: Path | str | None = None,
        config_path: Path | str | None = None,
        env_path: Path | str | None = None,
    ) -> None:
        self.app_dir = Path(app_dir) if app_dir else get_default_data_dir()
        self.config_path = Path(config_path) if config_path else self.app_dir / "config.json"
        self.env_path = Path(env_path) if env_path else self.app_dir / ".env"

        if load_dotenv is not None:
            if self.env_path.is_file():
                load_dotenv(dotenv_path=self.env_path, override=False)
            if is_frozen():
                portable_env = get_executable_dir() / ".env"
                if portable_env.is_file() and portable_env != self.env_path:
                    load_dotenv(dotenv_path=portable_env, override=False)

        self._data: dict[str, Any] = self._default_config()
        self.load()

    def _default_config(self) -> dict[str, Any]:
        default_output = (
            Path.home() / "Documents" / "GeminiTTS"
            if is_frozen()
            else self.app_dir / "output"
        )
        return {
            "api_key": "",
            "model": "gemini-3.8-flash-tts",
            "voice_mode": "prebuilt",
            "prebuilt_voice": "Kore",
            "selected_custom_voice_id": "",
            "custom_voices": [],
            "language": "tr",
            "last_preset": "Ruhig & Erzählend",
            "custom_style": "calm, warm, storytelling tone, natural pauses, relaxed pace",
            "output_dir": str(default_output),
            "output_format": "wav",
            "loudnorm_enabled": False,
            "history": [],
        }

    def load(self) -> dict[str, Any]:
        """Load configuration from disk, merging missing defaults cleanly."""
        defaults = self._default_config()
        if not self.config_path.is_file():
            self._data = defaults
            return copy.deepcopy(self._data)

        try:
            raw = self.config_path.read_text(encoding="utf-8")
            loaded = json.loads(raw)
            if not isinstance(loaded, dict):
                loaded = {}
        except (OSError, json.JSONDecodeError):
            loaded = {}

        merged = defaults
        for key, default_val in defaults.items():
            if key in loaded and type(loaded[key]) is type(default_val):
                merged[key] = loaded[key]
            elif key in loaded and default_val is None:
                merged[key] = loaded[key]

        # Normalize custom_voices entries
        cleaned_voices: list[dict[str, str]] = []
        seen_ids: set[str] = set()
        for item in merged.get("custom_voices", []):
            if not isinstance(item, dict):
                continue
            vid = str(item.get("id", "")).strip()
            name = str(item.get("name", "")).strip()
            if not vid or vid in seen_ids:
                continue
            seen_ids.add(vid)
            cleaned_voices.append({"name": name or vid, "id": vid})
        merged["custom_voices"] = cleaned_voices

        # Ensure voice_mode consistency
        if merged["voice_mode"] not in ("custom", "prebuilt"):
            merged["voice_mode"] = "custom" if cleaned_voices else "prebuilt"
        elif "voice_mode" not in loaded and cleaned_voices:
            merged["voice_mode"] = "custom"

        if merged["output_format"] not in ("wav", "mp3"):
            merged["output_format"] = "wav"

        merged["history"] = [
            entry for entry in merged.get("history", []) if isinstance(entry, dict)
        ][:MAX_HISTORY_ITEMS]

        self._data = merged
        return copy.deepcopy(self._data)

    def save(self) -> None:
        """Atomically write configuration to config.json."""
        self.config_path.parent.mkdir(parents=True, exist_ok=True)
        payload = json.dumps(self._data, indent=2, ensure_ascii=False)
        fd, tmp_name = tempfile.mkstemp(
            prefix=".config_",
            suffix=".tmp",
            dir=str(self.config_path.parent),
        )
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                f.write(payload)
            os.replace(tmp_name, self.config_path)
        except Exception:
            try:
                if os.path.exists(tmp_name):
                    os.unlink(tmp_name)
            except OSError:
                pass
            raise

    def get(self, key: str, default: Any = None) -> Any:
        return copy.deepcopy(self._data.get(key, default))

    def set(self, key: str, value: Any, auto_save: bool = True) -> None:
        self._data[key] = copy.deepcopy(value)
        if auto_save:
            self.save()

    def get_api_key(self) -> str:
        """Return configured API key, falling back to GEMINI_API_KEY env var."""
        stored = str(self._data.get("api_key", "")).strip()
        if stored:
            return stored
        return os.getenv("GEMINI_API_KEY", "").strip()

    def set_api_key(self, key: str) -> None:
        self._data["api_key"] = key.strip()
        self.save()

    def api_key_source(self) -> str:
        """Return 'config', 'env', or 'none' indicating where the active key comes from."""
        if str(self._data.get("api_key", "")).strip():
            return "config"
        if os.getenv("GEMINI_API_KEY", "").strip():
            return "env"
        return "none"

    def get_custom_voices(self) -> list[dict[str, str]]:
        return copy.deepcopy(self._data.get("custom_voices", []))

    def add_custom_voice(self, name: str, voice_id: str) -> tuple[bool, str]:
        """Add or update a custom voice profile. Returns (added_new, message)."""
        clean_id = voice_id.strip()
        clean_name = name.strip() or clean_id
        if not clean_id:
            return False, "Bitte eine gültige Voice-ID eingeben."

        voices: list[dict[str, str]] = self._data.setdefault("custom_voices", [])
        for existing in voices:
            if existing["id"] == clean_id:
                existing["name"] = clean_name
                self._data["selected_custom_voice_id"] = clean_id
                self._data["voice_mode"] = "custom"
                self.save()
                return False, f"Stimme '{clean_name}' aktualisiert."

        voices.append({"name": clean_name, "id": clean_id})
        self._data["selected_custom_voice_id"] = clean_id
        self._data["voice_mode"] = "custom"
        self.save()
        return True, f"Stimme '{clean_name}' gespeichert."

    def remove_custom_voice(self, voice_id: str) -> bool:
        """Remove a custom voice profile by ID."""
        clean_id = voice_id.strip()
        voices: list[dict[str, str]] = self._data.get("custom_voices", [])
        new_voices = [v for v in voices if v.get("id") != clean_id]
        if len(new_voices) == len(voices):
            return False

        self._data["custom_voices"] = new_voices
        if self._data.get("selected_custom_voice_id") == clean_id:
            self._data["selected_custom_voice_id"] = (
                new_voices[0]["id"] if new_voices else ""
            )
        if not new_voices and self._data.get("voice_mode") == "custom":
            self._data["voice_mode"] = "prebuilt"
        self.save()
        return True

    def merge_account_voices(self, voices: list[dict[str, str]]) -> int:
        """Merge voices fetched from the API without overwriting user renames."""
        existing: list[dict[str, str]] = self._data.setdefault("custom_voices", [])
        existing_ids = {v["id"] for v in existing}
        added = 0
        for item in voices:
            vid = str(item.get("id", "")).strip()
            name = str(item.get("name", "")).strip() or vid
            if vid and vid not in existing_ids:
                existing.append({"name": name, "id": vid})
                existing_ids.add(vid)
                added += 1
        if added > 0:
            if not self._data.get("selected_custom_voice_id"):
                self._data["selected_custom_voice_id"] = existing[0]["id"]
            self.save()
        return added

    def get_history(self) -> list[dict[str, Any]]:
        return copy.deepcopy(self._data.get("history", []))

    def add_history_entry(self, entry: dict[str, Any]) -> None:
        history: list[dict[str, Any]] = self._data.setdefault("history", [])
        entry_path = entry.get("path")
        history = [item for item in history if item.get("path") != entry_path]
        history.insert(0, copy.deepcopy(entry))
        self._data["history"] = history[:MAX_HISTORY_ITEMS]
        self.save()

    def clear_history(self) -> None:
        self._data["history"] = []
        self.save()

    def get_output_dir(self, create: bool = False) -> Path:
        raw_dir = str(self._data.get("output_dir", "")).strip()
        path = Path(raw_dir) if raw_dir else self.app_dir / "output"
        if create:
            path.mkdir(parents=True, exist_ok=True)
        return path
