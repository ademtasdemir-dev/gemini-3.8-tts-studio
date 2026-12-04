"""Modern Dark Mode 2-column desktop UI for Gemini 3.8 TTS Studio."""

from __future__ import annotations

import datetime
import os
import subprocess
import sys
import threading
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox
from typing import Any

import customtkinter as ctk

from config_manager import ConfigManager, get_resource_path
from tts_engine import (
    LANGUAGES,
    MAX_CHUNK_CHARS,
    MODELS,
    NON_VERBAL_TAGS,
    PREBUILT_VOICES,
    STYLE_PRESETS,
    AudioPlayer,
    FFmpegNotFoundError,
    GenerationResult,
    InvalidAPIKeyError,
    InvalidVoiceError,
    QuotaExceededError,
    TTSEngine,
    TTSError,
    estimate_usage,
)

# Dark Mode Color Palette
BG_WINDOW = "#0F1117"
BG_CARD = "#171A23"
BG_SURFACE = "#1F2430"
BG_HOVER = "#282F40"
BORDER_COLOR = "#2B3142"
ACCENT_BLUE = "#3B82F6"
ACCENT_BLUE_HOVER = "#2563EB"
ACCENT_GREEN = "#10B981"
ACCENT_GREEN_HOVER = "#059669"
ACCENT_RED = "#EF4444"
ACCENT_RED_HOVER = "#DC2626"
ACCENT_AMBER = "#F59E0B"
TEXT_PRIMARY = "#F3F4F6"
TEXT_SECONDARY = "#9CA3AF"
TEXT_MUTED = "#6B7280"

FONT_FAMILY = "Segoe UI" if sys.platform == "win32" else "DejaVu Sans"
FONT_MONO = "Consolas" if sys.platform == "win32" else "DejaVu Sans Mono"


def _format_duration(seconds: float) -> str:
    total = max(0, int(round(seconds)))
    mins, secs = divmod(total, 60)
    hours, mins = divmod(mins, 60)
    if hours > 0:
        return f"{hours:d}:{mins:02d}:{secs:02d}"
    return f"{mins:02d}:{secs:02d}"


def _open_folder_in_explorer(folder: Path) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    if sys.platform == "win32":
        os.startfile(str(folder))  # type: ignore[attr-defined]
    elif sys.platform == "darwin":
        subprocess.Popen(["open", str(folder)])
    else:
        subprocess.Popen(["xdg-open", str(folder)])


class GeminiTTSApp(ctk.CTk):
    """Main application window for Gemini 3.8 TTS Studio."""

    def __init__(
        self,
        config: ConfigManager,
        engine: TTSEngine,
        player: AudioPlayer,
    ) -> None:
        super().__init__()
        self.config_mgr = config
        self.engine = engine
        self.player = player

        self._is_generating = False
        self._is_fetching_voices = False
        self._api_key_visible = False
        self._last_generated_path: Path | None = None
        self._active_preset: str = str(self.config_mgr.get("last_preset", ""))

        self._model_display_to_id = {label: mid for mid, label in MODELS}
        self._model_id_to_display = {mid: label for mid, label in MODELS}
        self._lang_display_to_code = {label: code for label, code in LANGUAGES}
        self._lang_code_to_display = {code: label for label, code in LANGUAGES}
        self._prebuilt_display_to_id = {label: vid for vid, label in PREBUILT_VOICES}
        self._prebuilt_id_to_display = {vid: label for vid, label in PREBUILT_VOICES}
        self._custom_display_to_id: dict[str, str] = {}

        self._configure_window()
        self._build_layout()
        self._load_initial_state()
        self._refresh_ffmpeg_badge()
        self._refresh_history_list()
        self._update_text_stats()
        self._poll_playback_state()

    def _configure_window(self) -> None:
        self.title("Gemini 3.8 TTS Studio")
        self.geometry("1280x840")
        self.minsize(1060, 720)
        self.configure(fg_color=BG_WINDOW)
        self.protocol("WM_DELETE_WINDOW", self._on_close)

        icon_path = get_resource_path("assets/icon.ico")
        if icon_path.is_file():
            self._apply_window_icon(icon_path)
            # Re-apply after CTk's delayed default icon call on Windows
            self.after(250, lambda p=icon_path: self._apply_window_icon(p))

        self.grid_columnconfigure(0, weight=0)
        self.grid_columnconfigure(1, weight=1)
        self.grid_rowconfigure(0, weight=1)

    def _apply_window_icon(self, icon_path: Path) -> None:
        try:
            if sys.platform == "win32":
                self.iconbitmap(default=str(icon_path))
                self.wm_iconbitmap(str(icon_path))
        except Exception:
            pass

    def _build_layout(self) -> None:
        # Left Sidebar
        self.sidebar = ctk.CTkScrollableFrame(
            self,
            width=355,
            fg_color=BG_CARD,
            corner_radius=0,
            border_width=0,
            scrollbar_button_color=BG_HOVER,
            scrollbar_button_hover_color=BORDER_COLOR,
        )
        self.sidebar.grid(row=0, column=0, sticky="nsew")
        self.sidebar.grid_columnconfigure(0, weight=1)

        # Right Main Content Area
        self.main_area = ctk.CTkFrame(self, fg_color=BG_WINDOW, corner_radius=0)
        self.main_area.grid(row=0, column=1, sticky="nsew", padx=18, pady=16)
        self.main_area.grid_columnconfigure(0, weight=1)
        self.main_area.grid_rowconfigure(1, weight=3)  # Text editor grows
        self.main_area.grid_rowconfigure(3, weight=1)  # History list grows gently

        self._build_sidebar_content()
        self._build_main_content()

    # ------------------------------------------------------------------
    # Sidebar Sections
    # ------------------------------------------------------------------
    def _make_section_card(self, parent: Any, title: str, row: int) -> ctk.CTkFrame:
        card = ctk.CTkFrame(
            parent,
            fg_color=BG_SURFACE,
            corner_radius=10,
            border_width=1,
            border_color=BORDER_COLOR,
        )
        card.grid(row=row, column=0, sticky="ew", padx=14, pady=(0, 12))
        card.grid_columnconfigure(0, weight=1)

        lbl = ctk.CTkLabel(
            card,
            text=title,
            font=ctk.CTkFont(family=FONT_FAMILY, size=13, weight="bold"),
            text_color=TEXT_PRIMARY,
            anchor="w",
        )
        lbl.grid(row=0, column=0, sticky="ew", padx=12, pady=(10, 6))
        return card

    def _build_sidebar_content(self) -> None:
        # App Header
        header_frame = ctk.CTkFrame(self.sidebar, fg_color="transparent")
        header_frame.grid(row=0, column=0, sticky="ew", padx=16, pady=(16, 12))
        header_frame.grid_columnconfigure(0, weight=1)

        ctk.CTkLabel(
            header_frame,
            text="Gemini 3.8 TTS Studio",
            font=ctk.CTkFont(family=FONT_FAMILY, size=20, weight="bold"),
            text_color=TEXT_PRIMARY,
            anchor="w",
        ).grid(row=0, column=0, sticky="w")

        ctk.CTkLabel(
            header_frame,
            text="v1beta · Voice Replication & Acting",
            font=ctk.CTkFont(family=FONT_FAMILY, size=12),
            text_color=TEXT_SECONDARY,
            anchor="w",
        ).grid(row=1, column=0, sticky="w", pady=(2, 6))

        self.ffmpeg_badge = ctk.CTkLabel(
            header_frame,
            text="FFmpeg wird geprüft...",
            font=ctk.CTkFont(family=FONT_FAMILY, size=11, weight="bold"),
            fg_color=BG_SURFACE,
            corner_radius=6,
            padx=8,
            pady=3,
            text_color=TEXT_SECONDARY,
        )
        self.ffmpeg_badge.grid(row=2, column=0, sticky="w")

        # 1. API Key Card
        api_card = self._make_section_card(self.sidebar, "Gemini API-Key", row=1)
        api_row = ctk.CTkFrame(api_card, fg_color="transparent")
        api_row.grid(row=1, column=0, sticky="ew", padx=12, pady=(0, 6))
        api_row.grid_columnconfigure(0, weight=1)

        self.api_key_entry = ctk.CTkEntry(
            api_row,
            placeholder_text="AIza...",
            show="•",
            fg_color=BG_CARD,
            border_color=BORDER_COLOR,
            text_color=TEXT_PRIMARY,
            height=34,
        )
        self.api_key_entry.grid(row=0, column=0, sticky="ew", padx=(0, 6))

        self.toggle_key_btn = ctk.CTkButton(
            api_row,
            text="Zeigen",
            width=64,
            height=34,
            fg_color=BG_HOVER,
            hover_color=BORDER_COLOR,
            text_color=TEXT_PRIMARY,
            command=self._toggle_api_key_visibility,
        )
        self.toggle_key_btn.grid(row=0, column=1)

        api_actions = ctk.CTkFrame(api_card, fg_color="transparent")
        api_actions.grid(row=2, column=0, sticky="ew", padx=12, pady=(0, 10))
        api_actions.grid_columnconfigure(0, weight=1)

        self.api_source_label = ctk.CTkLabel(
            api_actions,
            text="",
            font=ctk.CTkFont(family=FONT_FAMILY, size=11),
            text_color=TEXT_SECONDARY,
            anchor="w",
        )
        self.api_source_label.grid(row=0, column=0, sticky="w")

        self.save_key_btn = ctk.CTkButton(
            api_actions,
            text="Speichern",
            width=92,
            height=30,
            fg_color=ACCENT_BLUE,
            hover_color=ACCENT_BLUE_HOVER,
            command=self._save_api_key,
        )
        self.save_key_btn.grid(row=0, column=1, sticky="e")

        # 2. Model & Language Card
        model_card = self._make_section_card(self.sidebar, "Modell & Sprache", row=2)

        ctk.CTkLabel(
            model_card,
            text="TTS-Modell",
            font=ctk.CTkFont(family=FONT_FAMILY, size=11),
            text_color=TEXT_SECONDARY,
            anchor="w",
        ).grid(row=1, column=0, sticky="ew", padx=12, pady=(0, 2))

        self.model_menu = ctk.CTkOptionMenu(
            model_card,
            values=[label for _, label in MODELS],
            fg_color=BG_CARD,
            button_color=BG_HOVER,
            button_hover_color=BORDER_COLOR,
            dropdown_fg_color=BG_CARD,
            dropdown_hover_color=BG_HOVER,
            text_color=TEXT_PRIMARY,
            height=34,
            command=self._on_model_changed,
        )
        self.model_menu.grid(row=2, column=0, sticky="ew", padx=12, pady=(0, 10))

        ctk.CTkLabel(
            model_card,
            text="Sprache",
            font=ctk.CTkFont(family=FONT_FAMILY, size=11),
            text_color=TEXT_SECONDARY,
            anchor="w",
        ).grid(row=3, column=0, sticky="ew", padx=12, pady=(0, 2))

        self.language_menu = ctk.CTkOptionMenu(
            model_card,
            values=[label for label, _ in LANGUAGES],
            fg_color=BG_CARD,
            button_color=BG_HOVER,
            button_hover_color=BORDER_COLOR,
            dropdown_fg_color=BG_CARD,
            dropdown_hover_color=BG_HOVER,
            text_color=TEXT_PRIMARY,
            height=34,
            command=self._on_language_changed,
        )
        self.language_menu.grid(row=4, column=0, sticky="ew", padx=12, pady=(0, 12))

        # 3. Voice Profile Card (Voice Replication + Prebuilt Fallback)
        voice_card = self._make_section_card(
            self.sidebar, "Stimmen-Profile (Voice Replication)", row=3
        )

        self.voice_mode_switch = ctk.CTkSegmentedButton(
            voice_card,
            values=["Eigene Stimmen", "Standard-Stimmen"],
            fg_color=BG_CARD,
            selected_color=ACCENT_BLUE,
            selected_hover_color=ACCENT_BLUE_HOVER,
            unselected_color=BG_CARD,
            unselected_hover_color=BG_HOVER,
            text_color=TEXT_PRIMARY,
            height=32,
            command=self._on_voice_mode_changed,
        )
        self.voice_mode_switch.grid(row=1, column=0, sticky="ew", padx=12, pady=(0, 10))

        # Custom Voices Container
        self.custom_voice_frame = ctk.CTkFrame(voice_card, fg_color="transparent")
        self.custom_voice_frame.grid(row=2, column=0, sticky="ew", padx=12, pady=(0, 10))
        self.custom_voice_frame.grid_columnconfigure(0, weight=1)

        self.custom_voice_menu = ctk.CTkOptionMenu(
            self.custom_voice_frame,
            values=["Keine eigene Stimme gespeichert"],
            fg_color=BG_CARD,
            button_color=BG_HOVER,
            button_hover_color=BORDER_COLOR,
            dropdown_fg_color=BG_CARD,
            dropdown_hover_color=BG_HOVER,
            text_color=TEXT_PRIMARY,
            height=34,
            command=self._on_custom_voice_selected,
        )
        self.custom_voice_menu.grid(row=0, column=0, sticky="ew", pady=(0, 6))

        custom_btn_row = ctk.CTkFrame(self.custom_voice_frame, fg_color="transparent")
        custom_btn_row.grid(row=1, column=0, sticky="ew", pady=(0, 10))
        custom_btn_row.grid_columnconfigure((0, 1), weight=1)

        self.load_api_voices_btn = ctk.CTkButton(
            custom_btn_row,
            text="Aus API laden",
            height=30,
            fg_color=BG_HOVER,
            hover_color=BORDER_COLOR,
            text_color=TEXT_PRIMARY,
            command=self._fetch_api_voices_async,
        )
        self.load_api_voices_btn.grid(row=0, column=0, sticky="ew", padx=(0, 4))

        self.delete_voice_btn = ctk.CTkButton(
            custom_btn_row,
            text="Löschen",
            height=30,
            fg_color="#3B1D24",
            hover_color=ACCENT_RED_HOVER,
            text_color="#FCA5A5",
            command=self._delete_selected_custom_voice,
        )
        self.delete_voice_btn.grid(row=0, column=1, sticky="ew", padx=(4, 0))

        ctk.CTkLabel(
            self.custom_voice_frame,
            text="Neue geklonte Voice-ID hinzufügen:",
            font=ctk.CTkFont(family=FONT_FAMILY, size=11),
            text_color=TEXT_SECONDARY,
            anchor="w",
        ).grid(row=2, column=0, sticky="ew", pady=(0, 4))

        self.new_voice_name_entry = ctk.CTkEntry(
            self.custom_voice_frame,
            placeholder_text="Profil-Name (z. B. Meine Stimme)",
            fg_color=BG_CARD,
            border_color=BORDER_COLOR,
            text_color=TEXT_PRIMARY,
            height=32,
        )
        self.new_voice_name_entry.grid(row=3, column=0, sticky="ew", pady=(0, 6))

        self.new_voice_id_entry = ctk.CTkEntry(
            self.custom_voice_frame,
            placeholder_text="Voice-ID (voice_... oder voicekey_...)",
            fg_color=BG_CARD,
            border_color=BORDER_COLOR,
            text_color=TEXT_PRIMARY,
            height=32,
        )
        self.new_voice_id_entry.grid(row=4, column=0, sticky="ew", pady=(0, 6))

        self.add_voice_btn = ctk.CTkButton(
            self.custom_voice_frame,
            text="+ Voice-Profil hinzufügen",
            height=32,
            fg_color=ACCENT_BLUE,
            hover_color=ACCENT_BLUE_HOVER,
            command=self._add_custom_voice,
        )
        self.add_voice_btn.grid(row=5, column=0, sticky="ew")

        # Prebuilt Voices Container
        self.prebuilt_voice_frame = ctk.CTkFrame(voice_card, fg_color="transparent")
        self.prebuilt_voice_frame.grid(row=2, column=0, sticky="ew", padx=12, pady=(0, 12))
        self.prebuilt_voice_frame.grid_columnconfigure(0, weight=1)

        ctk.CTkLabel(
            self.prebuilt_voice_frame,
            text="Standard-Gemini-Stimme (Fallback)",
            font=ctk.CTkFont(family=FONT_FAMILY, size=11),
            text_color=TEXT_SECONDARY,
            anchor="w",
        ).grid(row=0, column=0, sticky="ew", pady=(0, 4))

        self.prebuilt_voice_menu = ctk.CTkOptionMenu(
            self.prebuilt_voice_frame,
            values=[label for _, label in PREBUILT_VOICES],
            fg_color=BG_CARD,
            button_color=BG_HOVER,
            button_hover_color=BORDER_COLOR,
            dropdown_fg_color=BG_CARD,
            dropdown_hover_color=BG_HOVER,
            text_color=TEXT_PRIMARY,
            height=34,
            command=self._on_prebuilt_voice_selected,
        )
        self.prebuilt_voice_menu.grid(row=1, column=0, sticky="ew")

        # 4. Export & Post-Processing Card
        export_card = self._make_section_card(self.sidebar, "Export & Nachbearbeitung", row=4)

        ctk.CTkLabel(
            export_card,
            text="Ausgabeformat",
            font=ctk.CTkFont(family=FONT_FAMILY, size=11),
            text_color=TEXT_SECONDARY,
            anchor="w",
        ).grid(row=1, column=0, sticky="ew", padx=12, pady=(0, 4))

        self.format_switch = ctk.CTkSegmentedButton(
            export_card,
            values=["WAV", "MP3"],
            fg_color=BG_CARD,
            selected_color=ACCENT_BLUE,
            selected_hover_color=ACCENT_BLUE_HOVER,
            unselected_color=BG_CARD,
            unselected_hover_color=BG_HOVER,
            text_color=TEXT_PRIMARY,
            height=32,
            command=self._on_format_changed,
        )
        self.format_switch.grid(row=2, column=0, sticky="ew", padx=12, pady=(0, 10))

        self.loudnorm_var = ctk.BooleanVar(value=False)
        self.loudnorm_checkbox = ctk.CTkCheckBox(
            export_card,
            text="FFmpeg Studio-Loudnorm\n(-16 LUFS, 48kHz Mono)",
            variable=self.loudnorm_var,
            fg_color=ACCENT_BLUE,
            hover_color=ACCENT_BLUE_HOVER,
            border_color=BORDER_COLOR,
            text_color=TEXT_PRIMARY,
            font=ctk.CTkFont(family=FONT_FAMILY, size=12),
            command=self._on_loudnorm_toggled,
        )
        self.loudnorm_checkbox.grid(row=3, column=0, sticky="w", padx=12, pady=(0, 10))

        ctk.CTkLabel(
            export_card,
            text="Ausgabeordner",
            font=ctk.CTkFont(family=FONT_FAMILY, size=11),
            text_color=TEXT_SECONDARY,
            anchor="w",
        ).grid(row=4, column=0, sticky="ew", padx=12, pady=(0, 4))

        self.output_dir_label = ctk.CTkLabel(
            export_card,
            text="",
            font=ctk.CTkFont(family=FONT_MONO, size=11),
            fg_color=BG_CARD,
            corner_radius=6,
            padx=8,
            pady=6,
            text_color=TEXT_SECONDARY,
            anchor="w",
            wraplength=290,
            justify="left",
        )
        self.output_dir_label.grid(row=5, column=0, sticky="ew", padx=12, pady=(0, 8))

        dir_btn_row = ctk.CTkFrame(export_card, fg_color="transparent")
        dir_btn_row.grid(row=6, column=0, sticky="ew", padx=12, pady=(0, 12))
        dir_btn_row.grid_columnconfigure((0, 1), weight=1)

        ctk.CTkButton(
            dir_btn_row,
            text="Ordner wählen",
            height=30,
            fg_color=BG_HOVER,
            hover_color=BORDER_COLOR,
            text_color=TEXT_PRIMARY,
            command=self._choose_output_dir,
        ).grid(row=0, column=0, sticky="ew", padx=(0, 4))

        ctk.CTkButton(
            dir_btn_row,
            text="Ordner öffnen",
            height=30,
            fg_color=BG_HOVER,
            hover_color=BORDER_COLOR,
            text_color=TEXT_PRIMARY,
            command=self._open_output_dir,
        ).grid(row=0, column=1, sticky="ew", padx=(4, 0))

    # ------------------------------------------------------------------
    # Main Area
    # ------------------------------------------------------------------
    def _build_main_content(self) -> None:
        # 1. Temperament & Emotions-Presets Card
        style_card = ctk.CTkFrame(
            self.main_area,
            fg_color=BG_CARD,
            corner_radius=10,
            border_width=1,
            border_color=BORDER_COLOR,
        )
        style_card.grid(row=0, column=0, sticky="ew", pady=(0, 12))
        style_card.grid_columnconfigure(0, weight=1)

        style_header = ctk.CTkFrame(style_card, fg_color="transparent")
        style_header.grid(row=0, column=0, sticky="ew", padx=14, pady=(10, 6))
        style_header.grid_columnconfigure(0, weight=1)

        ctk.CTkLabel(
            style_header,
            text="Temperament & Regieanweisung (speech_metadata.style)",
            font=ctk.CTkFont(family=FONT_FAMILY, size=13, weight="bold"),
            text_color=TEXT_PRIMARY,
            anchor="w",
        ).grid(row=0, column=0, sticky="w")

        ctk.CTkLabel(
            style_header,
            text="Wird strikt getrennt vom Sprechtext übergeben",
            font=ctk.CTkFont(family=FONT_FAMILY, size=11),
            text_color=TEXT_MUTED,
        ).grid(row=0, column=1, sticky="e")

        presets_row = ctk.CTkFrame(style_card, fg_color="transparent")
        presets_row.grid(row=1, column=0, sticky="ew", padx=14, pady=(0, 8))

        self.preset_buttons: dict[str, ctk.CTkButton] = {}
        for idx, (preset_name, preset_style) in enumerate(STYLE_PRESETS.items()):
            presets_row.grid_columnconfigure(idx, weight=1)
            btn = ctk.CTkButton(
                presets_row,
                text=preset_name,
                height=32,
                fg_color=BG_SURFACE,
                hover_color=BG_HOVER,
                border_width=1,
                border_color=BORDER_COLOR,
                text_color=TEXT_PRIMARY,
                font=ctk.CTkFont(family=FONT_FAMILY, size=12),
                command=lambda name=preset_name, st=preset_style: self._apply_style_preset(
                    name, st
                ),
            )
            btn.grid(row=0, column=idx, sticky="ew", padx=(0 if idx == 0 else 6, 0))
            self.preset_buttons[preset_name] = btn

        style_input_row = ctk.CTkFrame(style_card, fg_color="transparent")
        style_input_row.grid(row=2, column=0, sticky="ew", padx=14, pady=(0, 12))
        style_input_row.grid_columnconfigure(0, weight=1)

        self.style_entry = ctk.CTkEntry(
            style_input_row,
            placeholder_text="Freitext für Regieanweisung (z. B. whispered urgently, warm narrator) — leer = neutral",
            fg_color=BG_SURFACE,
            border_color=BORDER_COLOR,
            text_color=TEXT_PRIMARY,
            height=34,
        )
        self.style_entry.grid(row=0, column=0, sticky="ew", padx=(0, 8))
        self.style_entry.bind("<KeyRelease>", self._on_style_entry_edited)

        ctk.CTkButton(
            style_input_row,
            text="Leeren",
            width=72,
            height=34,
            fg_color=BG_SURFACE,
            hover_color=BG_HOVER,
            text_color=TEXT_SECONDARY,
            command=self._clear_style_entry,
        ).grid(row=0, column=1)

        # 2. Text Editor & Non-Verbal Tags Card
        editor_card = ctk.CTkFrame(
            self.main_area,
            fg_color=BG_CARD,
            corner_radius=10,
            border_width=1,
            border_color=BORDER_COLOR,
        )
        editor_card.grid(row=1, column=0, sticky="nsew", pady=(0, 12))
        editor_card.grid_columnconfigure(0, weight=1)
        editor_card.grid_rowconfigure(2, weight=1)

        editor_header = ctk.CTkFrame(editor_card, fg_color="transparent")
        editor_header.grid(row=0, column=0, sticky="ew", padx=14, pady=(10, 6))
        editor_header.grid_columnconfigure(0, weight=1)

        ctk.CTkLabel(
            editor_header,
            text="Sprechtext / Skript (Verbatim-Transkript)",
            font=ctk.CTkFont(family=FONT_FAMILY, size=13, weight="bold"),
            text_color=TEXT_PRIMARY,
            anchor="w",
        ).grid(row=0, column=0, sticky="w")

        editor_actions = ctk.CTkFrame(editor_header, fg_color="transparent")
        editor_actions.grid(row=0, column=1, sticky="e")

        ctk.CTkButton(
            editor_actions,
            text="Textdatei laden",
            width=110,
            height=28,
            fg_color=BG_SURFACE,
            hover_color=BG_HOVER,
            text_color=TEXT_PRIMARY,
            font=ctk.CTkFont(family=FONT_FAMILY, size=11),
            command=self._load_text_file,
        ).grid(row=0, column=0, padx=(0, 6))

        ctk.CTkButton(
            editor_actions,
            text="Text leeren",
            width=86,
            height=28,
            fg_color=BG_SURFACE,
            hover_color=BG_HOVER,
            text_color=TEXT_SECONDARY,
            font=ctk.CTkFont(family=FONT_FAMILY, size=11),
            command=self._clear_script_text,
        ).grid(row=0, column=1)

        # Quick-Insert Non-Verbal Tags Bar
        tags_bar = ctk.CTkFrame(editor_card, fg_color="transparent")
        tags_bar.grid(row=1, column=0, sticky="ew", padx=14, pady=(0, 8))

        ctk.CTkLabel(
            tags_bar,
            text="Non-Verbal:",
            font=ctk.CTkFont(family=FONT_FAMILY, size=11, weight="bold"),
            text_color=TEXT_SECONDARY,
        ).pack(side="left", padx=(0, 8))

        tags_wrap = ctk.CTkFrame(tags_bar, fg_color="transparent")
        tags_wrap.pack(side="left", fill="x", expand=True)

        for idx, (label, tag) in enumerate(NON_VERBAL_TAGS):
            row_idx, col_idx = divmod(idx, 5)
            tags_wrap.grid_columnconfigure(col_idx, weight=1)
            ctk.CTkButton(
                tags_wrap,
                text=f"{label} ({tag})",
                height=26,
                fg_color=BG_SURFACE,
                hover_color=BG_HOVER,
                border_width=1,
                border_color=BORDER_COLOR,
                text_color="#D1D5DB",
                font=ctk.CTkFont(family=FONT_FAMILY, size=11),
                command=lambda t=tag: self._insert_non_verbal_tag(t),
            ).grid(row=row_idx, column=col_idx, sticky="ew", padx=2, pady=2)

        self.script_textbox = ctk.CTkTextbox(
            editor_card,
            fg_color=BG_SURFACE,
            border_color=BORDER_COLOR,
            border_width=1,
            text_color=TEXT_PRIMARY,
            font=ctk.CTkFont(family=FONT_FAMILY, size=14),
            wrap="word",
            undo=True,
        )
        self.script_textbox.grid(row=2, column=0, sticky="nsew", padx=14, pady=(0, 8))
        self.script_textbox.bind("<KeyRelease>", lambda _e: self._update_text_stats())

        stats_bar = ctk.CTkFrame(editor_card, fg_color="transparent")
        stats_bar.grid(row=3, column=0, sticky="ew", padx=14, pady=(0, 10))
        stats_bar.grid_columnconfigure(0, weight=1)

        self.stats_label = ctk.CTkLabel(
            stats_bar,
            text="0 Zeichen · 0 Wörter · Geschätzte Dauer: 00:00 · Geschätzte Kosten: ~$0.0000",
            font=ctk.CTkFont(family=FONT_FAMILY, size=12),
            text_color=TEXT_SECONDARY,
            anchor="w",
        )
        self.stats_label.grid(row=0, column=0, sticky="w")

        self.chunk_info_label = ctk.CTkLabel(
            stats_bar,
            text="Verarbeitung: am Stück",
            font=ctk.CTkFont(family=FONT_FAMILY, size=11),
            text_color=TEXT_MUTED,
            anchor="e",
        )
        self.chunk_info_label.grid(row=0, column=1, sticky="e")

        # 3. Generation & Player Control Bar
        control_card = ctk.CTkFrame(
            self.main_area,
            fg_color=BG_CARD,
            corner_radius=10,
            border_width=1,
            border_color=BORDER_COLOR,
        )
        control_card.grid(row=2, column=0, sticky="ew", pady=(0, 12))
        control_card.grid_columnconfigure(1, weight=1)

        self.generate_btn = ctk.CTkButton(
            control_card,
            text="Audio generieren",
            width=190,
            height=42,
            fg_color=ACCENT_BLUE,
            hover_color=ACCENT_BLUE_HOVER,
            font=ctk.CTkFont(family=FONT_FAMILY, size=14, weight="bold"),
            command=self._start_generation,
        )
        self.generate_btn.grid(row=0, column=0, padx=(14, 12), pady=(12, 8))

        player_box = ctk.CTkFrame(control_card, fg_color=BG_SURFACE, corner_radius=8)
        player_box.grid(row=0, column=1, sticky="ew", padx=(0, 14), pady=(12, 8))
        player_box.grid_columnconfigure(1, weight=1)

        self.play_stop_btn = ctk.CTkButton(
            player_box,
            text="▶ Abspielen",
            width=116,
            height=34,
            fg_color=ACCENT_GREEN,
            hover_color=ACCENT_GREEN_HOVER,
            state="disabled",
            command=self._toggle_play_last,
        )
        self.play_stop_btn.grid(row=0, column=0, padx=8, pady=6)

        self.player_file_label = ctk.CTkLabel(
            player_box,
            text="Noch keine Audiodatei generiert",
            font=ctk.CTkFont(family=FONT_FAMILY, size=12),
            text_color=TEXT_SECONDARY,
            anchor="w",
        )
        self.player_file_label.grid(row=0, column=1, sticky="ew", padx=(4, 8))

        self.open_folder_btn = ctk.CTkButton(
            player_box,
            text="Ausgabeordner öffnen",
            width=150,
            height=34,
            fg_color=BG_HOVER,
            hover_color=BORDER_COLOR,
            text_color=TEXT_PRIMARY,
            command=self._open_output_dir,
        )
        self.open_folder_btn.grid(row=0, column=2, padx=(0, 8), pady=6)

        progress_row = ctk.CTkFrame(control_card, fg_color="transparent")
        progress_row.grid(row=1, column=0, columnspan=2, sticky="ew", padx=14, pady=(0, 10))
        progress_row.grid_columnconfigure(1, weight=1)

        self.progress_bar = ctk.CTkProgressBar(
            progress_row,
            width=190,
            height=8,
            fg_color=BG_SURFACE,
            progress_color=ACCENT_BLUE,
            mode="indeterminate",
        )
        self.progress_bar.grid(row=0, column=0, padx=(0, 12))
        self.progress_bar.set(0)

        self.status_label = ctk.CTkLabel(
            progress_row,
            text="Bereit.",
            font=ctk.CTkFont(family=FONT_FAMILY, size=12),
            text_color=TEXT_SECONDARY,
            anchor="w",
        )
        self.status_label.grid(row=0, column=1, sticky="ew")

        # 4. History Card
        history_card = ctk.CTkFrame(
            self.main_area,
            fg_color=BG_CARD,
            corner_radius=10,
            border_width=1,
            border_color=BORDER_COLOR,
        )
        history_card.grid(row=3, column=0, sticky="nsew")
        history_card.grid_columnconfigure(0, weight=1)
        history_card.grid_rowconfigure(1, weight=1)

        hist_header = ctk.CTkFrame(history_card, fg_color="transparent")
        hist_header.grid(row=0, column=0, sticky="ew", padx=14, pady=(8, 4))
        hist_header.grid_columnconfigure(0, weight=1)

        ctk.CTkLabel(
            hist_header,
            text="Verlauf (Zuletzt generierte Dateien)",
            font=ctk.CTkFont(family=FONT_FAMILY, size=13, weight="bold"),
            text_color=TEXT_PRIMARY,
            anchor="w",
        ).grid(row=0, column=0, sticky="w")

        ctk.CTkButton(
            hist_header,
            text="Verlauf leeren",
            width=105,
            height=26,
            fg_color=BG_SURFACE,
            hover_color=BG_HOVER,
            text_color=TEXT_SECONDARY,
            font=ctk.CTkFont(family=FONT_FAMILY, size=11),
            command=self._clear_history,
        ).grid(row=0, column=1, sticky="e")

        self.history_scroll = ctk.CTkScrollableFrame(
            history_card,
            height=130,
            fg_color=BG_SURFACE,
            corner_radius=8,
            scrollbar_button_color=BG_HOVER,
            scrollbar_button_hover_color=BORDER_COLOR,
        )
        self.history_scroll.grid(row=1, column=0, sticky="nsew", padx=14, pady=(0, 12))
        self.history_scroll.grid_columnconfigure(0, weight=1)

    # ------------------------------------------------------------------
    # State Initialization & Persistence
    # ------------------------------------------------------------------
    def _load_initial_state(self) -> None:
        api_key = self.config_mgr.get_api_key()
        if api_key:
            self.api_key_entry.insert(0, api_key)
        self._update_api_source_label()

        model = self.config_mgr.get("model", "gemini-3.8-flash-tts")
        self.model_menu.set(self._model_id_to_display.get(model, MODELS[0][1]))

        lang = self.config_mgr.get("language", "tr")
        self.language_menu.set(self._lang_code_to_display.get(lang, LANGUAGES[0][0]))

        prebuilt = self.config_mgr.get("prebuilt_voice", "Kore")
        self.prebuilt_voice_menu.set(
            self._prebuilt_id_to_display.get(prebuilt, PREBUILT_VOICES[0][1])
        )

        self._refresh_custom_voices_menu()

        voice_mode = self.config_mgr.get("voice_mode", "prebuilt")
        custom_voices = self.config_mgr.get_custom_voices()
        if voice_mode == "custom" and custom_voices:
            self.voice_mode_switch.set("Eigene Stimmen")
        else:
            self.voice_mode_switch.set("Standard-Stimmen")
        self._apply_voice_mode_visibility()

        fmt = str(self.config_mgr.get("output_format", "wav")).upper()
        self.format_switch.set("MP3" if fmt == "MP3" else "WAV")
        self.loudnorm_var.set(bool(self.config_mgr.get("loudnorm_enabled", False)))

        self._update_output_dir_display()

        saved_style = str(self.config_mgr.get("custom_style", ""))
        if saved_style:
            self.style_entry.insert(0, saved_style)
        self._highlight_active_preset()

        # Restore last playable file if it still exists
        history = self.config_mgr.get_history()
        if history:
            latest = Path(str(history[0].get("path", "")))
            if latest.is_file():
                self._last_generated_path = latest
                dur = float(history[0].get("duration_sec", 0.0))
                self.player_file_label.configure(
                    text=f"{latest.name} ({_format_duration(dur)})",
                    text_color=TEXT_PRIMARY,
                )
                self.play_stop_btn.configure(state="normal")

    def _update_api_source_label(self) -> None:
        source = self.config_mgr.api_key_source()
        if source == "config":
            self.api_source_label.configure(
                text="Gespeichert in config.json", text_color=ACCENT_GREEN
            )
        elif source == "env":
            self.api_source_label.configure(
                text="Geladen aus .env (GEMINI_API_KEY)", text_color=ACCENT_BLUE
            )
        else:
            self.api_source_label.configure(
                text="Kein API-Key hinterlegt", text_color=ACCENT_AMBER
            )

    def _refresh_ffmpeg_badge(self) -> None:
        if self.engine.get_ffmpeg_path():
            self.ffmpeg_badge.configure(
                text="FFmpeg: Bereit (Loudnorm & MP3 verfügbar)",
                text_color=ACCENT_GREEN,
            )
        else:
            self.ffmpeg_badge.configure(
                text="FFmpeg: Nicht gefunden (nur Standard-WAV)",
                text_color=ACCENT_AMBER,
            )

    def _update_output_dir_display(self) -> None:
        self.output_dir_label.configure(text=str(self.config_mgr.get_output_dir(create=False)))

    def _set_status(self, message: str, color: str = TEXT_SECONDARY) -> None:
        self.status_label.configure(text=message, text_color=color)

    # ------------------------------------------------------------------
    # Sidebar Event Handlers
    # ------------------------------------------------------------------
    def _toggle_api_key_visibility(self) -> None:
        self._api_key_visible = not self._api_key_visible
        self.api_key_entry.configure(show="" if self._api_key_visible else "•")
        self.toggle_key_btn.configure(
            text="Verbergen" if self._api_key_visible else "Zeigen"
        )

    def _save_api_key(self) -> None:
        key = self.api_key_entry.get().strip()
        self.config_mgr.set_api_key(key)
        self._update_api_source_label()
        if key:
            self._set_status("API-Key in config.json gespeichert.", ACCENT_GREEN)
        else:
            self._set_status("Gespeicherter API-Key geleert.", ACCENT_AMBER)

    def _on_model_changed(self, selected_label: str) -> None:
        model_id = self._model_display_to_id.get(selected_label, MODELS[0][0])
        self.config_mgr.set("model", model_id)
        self._update_text_stats()

    def _on_language_changed(self, selected_label: str) -> None:
        lang_code = self._lang_display_to_code.get(selected_label, "tr")
        self.config_mgr.set("language", lang_code)

    def _on_voice_mode_changed(self, selected_tab: str) -> None:
        mode = "custom" if selected_tab == "Eigene Stimmen" else "prebuilt"
        self.config_mgr.set("voice_mode", mode)
        self._apply_voice_mode_visibility()

    def _apply_voice_mode_visibility(self) -> None:
        if self.voice_mode_switch.get() == "Eigene Stimmen":
            self.prebuilt_voice_frame.grid_remove()
            self.custom_voice_frame.grid()
        else:
            self.custom_voice_frame.grid_remove()
            self.prebuilt_voice_frame.grid()

    def _refresh_custom_voices_menu(self) -> None:
        voices = self.config_mgr.get_custom_voices()
        self._custom_display_to_id.clear()
        if not voices:
            self.custom_voice_menu.configure(values=["Keine eigene Stimme gespeichert"])
            self.custom_voice_menu.set("Keine eigene Stimme gespeichert")
            return

        labels: list[str] = []
        selected_id = str(self.config_mgr.get("selected_custom_voice_id", ""))
        selected_label = None
        for v in voices:
            vid = v["id"]
            short_id = vid if len(vid) <= 18 else f"{vid[:15]}..."
            label = f"{v['name']} ({short_id})"
            # Ensure unique display label if two names collide
            if label in self._custom_display_to_id:
                label = f"{v['name']} ({vid})"
            self._custom_display_to_id[label] = vid
            labels.append(label)
            if vid == selected_id:
                selected_label = label

        self.custom_voice_menu.configure(values=labels)
        if selected_label:
            self.custom_voice_menu.set(selected_label)
        else:
            self.custom_voice_menu.set(labels[0])
            self.config_mgr.set("selected_custom_voice_id", voices[0]["id"])

    def _on_custom_voice_selected(self, label: str) -> None:
        vid = self._custom_display_to_id.get(label)
        if vid:
            self.config_mgr.set("selected_custom_voice_id", vid)

    def _on_prebuilt_voice_selected(self, label: str) -> None:
        vid = self._prebuilt_display_to_id.get(label, "Kore")
        self.config_mgr.set("prebuilt_voice", vid)

    def _add_custom_voice(self) -> None:
        name = self.new_voice_name_entry.get().strip()
        vid = self.new_voice_id_entry.get().strip()
        if not vid:
            messagebox.showwarning(
                "Fehlende Voice-ID",
                "Bitte eine gültige Voice-ID (z. B. voice_... oder voicekey_...) eingeben.",
            )
            return

        _, msg = self.config_mgr.add_custom_voice(name, vid)
        self.new_voice_name_entry.delete(0, "end")
        self.new_voice_id_entry.delete(0, "end")
        self.voice_mode_switch.set("Eigene Stimmen")
        self._apply_voice_mode_visibility()
        self._refresh_custom_voices_menu()
        self._set_status(msg, ACCENT_GREEN)

    def _delete_selected_custom_voice(self) -> None:
        selected_label = self.custom_voice_menu.get()
        vid = self._custom_display_to_id.get(selected_label)
        if not vid:
            return
        if self.config_mgr.remove_custom_voice(vid):
            self._refresh_custom_voices_menu()
            if not self.config_mgr.get_custom_voices():
                self.voice_mode_switch.set("Standard-Stimmen")
                self._apply_voice_mode_visibility()
            self._set_status("Voice-Profil entfernt.", TEXT_SECONDARY)

    def _fetch_api_voices_async(self) -> None:
        if self._is_fetching_voices:
            return
        api_key = self.api_key_entry.get().strip() or self.config_mgr.get_api_key()
        if not api_key:
            messagebox.showerror(
                "API-Key fehlt",
                "Bitte zuerst einen gültigen Gemini API-Key eingeben.",
            )
            return

        self._is_fetching_voices = True
        self.load_api_voices_btn.configure(state="disabled", text="Lädt...")
        self._set_status("Lade gespeicherte Stimmen aus Google AI Studio...", ACCENT_BLUE)

        def _worker() -> None:
            try:
                voices = self.engine.list_account_voices(api_key)
                self.after(0, lambda: self._on_api_voices_loaded(voices))
            except Exception as exc:
                self.after(0, lambda err=exc: self._on_api_voices_error(err))

        threading.Thread(target=_worker, daemon=True).start()

    def _on_api_voices_loaded(self, voices: list[dict[str, str]]) -> None:
        self._is_fetching_voices = False
        self.load_api_voices_btn.configure(state="normal", text="Aus API laden")
        if not voices:
            self._set_status(
                "Keine gespeicherten Replicated/Designed Voices im Konto gefunden.",
                ACCENT_AMBER,
            )
            return
        added = self.config_mgr.merge_account_voices(voices)
        self._refresh_custom_voices_menu()
        self._set_status(
            f"{len(voices)} Konto-Stimme(n) geprüft, {added} neu hinzugefügt.",
            ACCENT_GREEN,
        )

    def _on_api_voices_error(self, exc: Exception) -> None:
        self._is_fetching_voices = False
        self.load_api_voices_btn.configure(state="normal", text="Aus API laden")
        self._set_status(f"Fehler beim Laden der Stimmen: {exc}", ACCENT_RED)
        messagebox.showerror("Stimmen konnten nicht geladen werden", str(exc))

    def _on_format_changed(self, value: str) -> None:
        self.config_mgr.set("output_format", value.lower())

    def _on_loudnorm_toggled(self) -> None:
        self.config_mgr.set("loudnorm_enabled", bool(self.loudnorm_var.get()))

    def _choose_output_dir(self) -> None:
        current = str(self.config_mgr.get_output_dir(create=False))
        chosen = filedialog.askdirectory(initialdir=current, title="Ausgabeordner wählen")
        if chosen:
            self.config_mgr.set("output_dir", chosen)
            self._update_output_dir_display()
            self._set_status(f"Ausgabeordner geändert: {chosen}", TEXT_SECONDARY)

    def _open_output_dir(self) -> None:
        try:
            _open_folder_in_explorer(self.config_mgr.get_output_dir(create=True))
        except Exception as exc:
            messagebox.showerror("Ordner konnte nicht geöffnet werden", str(exc))

    # ------------------------------------------------------------------
    # Style Presets & Script Editor
    # ------------------------------------------------------------------
    def _highlight_active_preset(self) -> None:
        current_text = self.style_entry.get().strip()
        for name, btn in self.preset_buttons.items():
            is_active = STYLE_PRESETS.get(name) == current_text
            btn.configure(
                fg_color=ACCENT_BLUE if is_active else BG_SURFACE,
                border_color=ACCENT_BLUE if is_active else BORDER_COLOR,
            )

    def _apply_style_preset(self, preset_name: str, style_text: str) -> None:
        self.style_entry.delete(0, "end")
        self.style_entry.insert(0, style_text)
        self._active_preset = preset_name
        self.config_mgr.set("last_preset", preset_name, auto_save=False)
        self.config_mgr.set("custom_style", style_text, auto_save=True)
        self._highlight_active_preset()

    def _on_style_entry_edited(self, _event: Any = None) -> None:
        self.config_mgr.set("custom_style", self.style_entry.get().strip(), auto_save=False)
        self._highlight_active_preset()

    def _clear_style_entry(self) -> None:
        self.style_entry.delete(0, "end")
        self.config_mgr.set("custom_style", "", auto_save=True)
        self._highlight_active_preset()

    def _insert_non_verbal_tag(self, tag: str) -> None:
        textbox = self.script_textbox
        try:
            idx = textbox.index("insert")
        except tk.TclError:
            idx = "end-1c"

        prev_char = textbox.get(f"{idx}-1c", idx) if idx != "1.0" else ""
        next_char = textbox.get(idx, f"{idx}+1c")

        prefix = " " if prev_char and not prev_char.isspace() else ""
        suffix = " " if next_char and not next_char.isspace() else " "
        textbox.insert(idx, f"{prefix}{tag}{suffix}")
        textbox.focus_set()
        self._update_text_stats()

    def _load_text_file(self) -> None:
        file_path = filedialog.askopenfilename(
            title="Skript oder Transkript laden",
            filetypes=[
                ("Text- & Untertiteldateien", "*.txt *.srt *.vtt *.md"),
                ("Alle Dateien", "*.*"),
            ],
        )
        if not file_path:
            return
        try:
            content = Path(file_path).read_text(encoding="utf-8")
        except UnicodeDecodeError:
            content = Path(file_path).read_text(encoding="cp1252", errors="replace")
        except OSError as exc:
            messagebox.showerror("Datei konnte nicht geladen werden", str(exc))
            return

        self.script_textbox.delete("1.0", "end")
        self.script_textbox.insert("1.0", content)
        self._update_text_stats()
        self._set_status(f"Datei geladen: {Path(file_path).name}", TEXT_SECONDARY)

    def _clear_script_text(self) -> None:
        self.script_textbox.delete("1.0", "end")
        self._update_text_stats()

    def _update_text_stats(self) -> None:
        text = self.script_textbox.get("1.0", "end-1c")
        selected_model_label = self.model_menu.get()
        model_id = self._model_display_to_id.get(selected_model_label, MODELS[0][0])
        usage = estimate_usage(text, model_id)

        dur_str = _format_duration(usage["est_seconds"])
        cost_str = f"~${usage['est_cost_usd']:.4f}"
        self.stats_label.configure(
            text=(
                f"{usage['chars']:,} Zeichen · {usage['words']:,} Wörter · "
                f"Geschätzte Dauer: {dur_str} · Geschätzte Kosten: {cost_str}"
            ).replace(",", ".")
        )

        chunks = usage["chunks"]
        if chunks <= 1:
            self.chunk_info_label.configure(
                text=f"Verarbeitung: am Stück (Limit {MAX_CHUNK_CHARS} Zeichen)",
                text_color=TEXT_MUTED,
            )
        else:
            self.chunk_info_label.configure(
                text=f"Langer Text: {chunks} saubere Teile an Satzenden (kein Overlap)",
                text_color=ACCENT_AMBER,
            )

    # ------------------------------------------------------------------
    # Generation & Playback
    # ------------------------------------------------------------------
    def _get_active_voice(self) -> tuple[str, str]:
        if self.voice_mode_switch.get() == "Eigene Stimmen":
            label = self.custom_voice_menu.get()
            vid = self._custom_display_to_id.get(label, "")
            if not vid:
                raise InvalidVoiceError(
                    "Bitte zuerst eine geklonte Voice-ID hinzufügen oder zu den Standard-Stimmen wechseln."
                )
            for item in self.config_mgr.get_custom_voices():
                if item["id"] == vid:
                    return vid, item["name"]
            return vid, vid

        label = self.prebuilt_voice_menu.get()
        vid = self._prebuilt_display_to_id.get(label, "Kore")
        return vid, vid

    def _persist_current_settings(self) -> None:
        self.config_mgr.set(
            "model",
            self._model_display_to_id.get(self.model_menu.get(), MODELS[0][0]),
            auto_save=False,
        )
        self.config_mgr.set(
            "language",
            self._lang_display_to_code.get(self.language_menu.get(), "tr"),
            auto_save=False,
        )
        self.config_mgr.set(
            "voice_mode",
            "custom" if self.voice_mode_switch.get() == "Eigene Stimmen" else "prebuilt",
            auto_save=False,
        )
        self.config_mgr.set(
            "prebuilt_voice",
            self._prebuilt_display_to_id.get(self.prebuilt_voice_menu.get(), "Kore"),
            auto_save=False,
        )
        self.config_mgr.set("custom_style", self.style_entry.get().strip(), auto_save=False)
        self.config_mgr.set("output_format", self.format_switch.get().lower(), auto_save=False)
        self.config_mgr.set("loudnorm_enabled", bool(self.loudnorm_var.get()), auto_save=False)
        self.config_mgr.save()

    def _start_generation(self) -> None:
        if self._is_generating:
            return

        api_key = self.api_key_entry.get().strip() or self.config_mgr.get_api_key()
        if not api_key:
            messagebox.showerror(
                "API-Key fehlt",
                "Bitte gib deinen Gemini API-Key in der linken Seitenleiste ein und speichere ihn.",
            )
            return

        text = self.script_textbox.get("1.0", "end-1c").strip()
        if not text:
            messagebox.showwarning(
                "Kein Text eingegeben",
                "Bitte gib zuerst einen Sprechtext in den Editor ein.",
            )
            return

        try:
            voice_id, voice_label = self._get_active_voice()
        except InvalidVoiceError as exc:
            messagebox.showerror("Stimme fehlt", str(exc))
            return

        self._persist_current_settings()

        model = self._model_display_to_id.get(self.model_menu.get(), MODELS[0][0])
        language_code = self._lang_display_to_code.get(self.language_menu.get(), "tr")
        style = self.style_entry.get().strip()
        output_format = self.format_switch.get().lower()
        loudnorm_enabled = bool(self.loudnorm_var.get())
        output_dir = self.config_mgr.get_output_dir(create=True)

        self._is_generating = True
        self.generate_btn.configure(state="disabled", text="Generiere...")
        self.progress_bar.start()
        self._set_status("Starte Synthese...", ACCENT_BLUE)

        def _worker() -> None:
            try:
                result = self.engine.generate_speech(
                    api_key=api_key,
                    text=text,
                    model=model,
                    voice_id=voice_id,
                    voice_label=voice_label,
                    style=style,
                    language_code=language_code,
                    output_dir=output_dir,
                    output_format=output_format,
                    loudnorm_enabled=loudnorm_enabled,
                    progress_callback=lambda msg: self.after(
                        0, lambda m=msg: self._set_status(m, ACCENT_BLUE)
                    ),
                )
                self.after(0, lambda r=result: self._on_generation_success(r))
            except Exception as exc:
                self.after(0, lambda e=exc: self._on_generation_error(e))

        threading.Thread(target=_worker, daemon=True).start()

    def _on_generation_success(self, result: GenerationResult) -> None:
        self._is_generating = False
        self.progress_bar.stop()
        self.progress_bar.set(1.0)
        self.generate_btn.configure(state="normal", text="Audio generieren")

        self._last_generated_path = result.output_path
        dur_str = _format_duration(result.duration_sec)
        self.player_file_label.configure(
            text=f"{result.output_path.name} ({dur_str})",
            text_color=TEXT_PRIMARY,
        )
        self.play_stop_btn.configure(state="normal", text="▶ Abspielen")

        loudnorm_tag = " · -16 LUFS" if result.loudnorm_applied else ""
        self._set_status(
            f"Fertig: {result.output_path.name} ({dur_str}{loudnorm_tag})",
            ACCENT_GREEN,
        )

        self.config_mgr.add_history_entry(
            {
                "path": str(result.output_path),
                "filename": result.output_path.name,
                "timestamp": datetime.datetime.now().strftime("%d.%m. %H:%M"),
                "model": result.model,
                "voice_label": result.voice_label,
                "duration_sec": round(result.duration_sec, 2),
                "chars": result.chars,
                "format": result.output_format.upper(),
            }
        )
        self._refresh_history_list()

    def _on_generation_error(self, exc: Exception) -> None:
        self._is_generating = False
        self.progress_bar.stop()
        self.progress_bar.set(0)
        self.generate_btn.configure(state="normal", text="Audio generieren")

        if isinstance(exc, InvalidAPIKeyError):
            title = "Ungültiger API-Key"
        elif isinstance(exc, InvalidVoiceError):
            title = "Ungültige Voice-ID"
        elif isinstance(exc, FFmpegNotFoundError):
            title = "FFmpeg nicht gefunden"
        elif isinstance(exc, QuotaExceededError):
            title = "API-Kontingent erschöpft"
        elif isinstance(exc, TTSError):
            title = "TTS-Fehler"
        else:
            title = "Unerwarteter Fehler"

        short_msg = str(exc).splitlines()[0]
        self._set_status(f"{title}: {short_msg}", ACCENT_RED)
        messagebox.showerror(title, str(exc))

    def _toggle_play_last(self) -> None:
        if self.player.is_playing():
            self.player.stop()
            self._update_play_button_ui()
            return
        if self._last_generated_path is not None:
            self._play_file(self._last_generated_path)

    def _play_file(self, path: Path) -> None:
        try:
            self.player.play(path)
            self._last_generated_path = path
            dur = get_audio_duration_safe(path, self.engine.get_ffmpeg_path())
            self.player_file_label.configure(
                text=f"{path.name} ({_format_duration(dur)})",
                text_color=TEXT_PRIMARY,
            )
            self.play_stop_btn.configure(state="normal")
            self._update_play_button_ui()
            self._set_status(f"Spiele ab: {path.name}", ACCENT_GREEN)
        except Exception as exc:
            messagebox.showerror("Wiedergabefehler", str(exc))

    def _update_play_button_ui(self) -> None:
        if self.player.is_playing():
            self.play_stop_btn.configure(
                text="⏹ Stopp",
                fg_color=ACCENT_RED,
                hover_color=ACCENT_RED_HOVER,
            )
        else:
            self.play_stop_btn.configure(
                text="▶ Abspielen",
                fg_color=ACCENT_GREEN,
                hover_color=ACCENT_GREEN_HOVER,
            )

    def _poll_playback_state(self) -> None:
        if self._last_generated_path is not None:
            self._update_play_button_ui()
        self.after(250, self._poll_playback_state)

    # ------------------------------------------------------------------
    # History List
    # ------------------------------------------------------------------
    def _refresh_history_list(self) -> None:
        for child in self.history_scroll.winfo_children():
            child.destroy()

        entries = self.config_mgr.get_history()
        if not entries:
            ctk.CTkLabel(
                self.history_scroll,
                text="Noch keine Dateien im Verlauf.",
                font=ctk.CTkFont(family=FONT_FAMILY, size=12),
                text_color=TEXT_MUTED,
            ).grid(row=0, column=0, pady=18)
            return

        for row_idx, entry in enumerate(entries):
            path = Path(str(entry.get("path", "")))
            exists = path.is_file()
            filename = str(entry.get("filename", path.name))
            ts = str(entry.get("timestamp", ""))
            voice_label = str(entry.get("voice_label", ""))
            model_short = "Flash" if "lite" not in str(entry.get("model", "")) else "Flash-Lite"
            dur = _format_duration(float(entry.get("duration_sec", 0.0)))

            row_frame = ctk.CTkFrame(
                self.history_scroll,
                fg_color=BG_CARD,
                corner_radius=6,
                border_width=1,
                border_color=BORDER_COLOR,
            )
            row_frame.grid(row=row_idx, column=0, sticky="ew", padx=4, pady=3)
            row_frame.grid_columnconfigure(0, weight=1)

            info_text = f"{ts}  ·  {filename}  ·  {voice_label} ({model_short})  ·  {dur}"
            if not exists:
                info_text += "  [nicht mehr vorhanden]"

            ctk.CTkLabel(
                row_frame,
                text=info_text,
                font=ctk.CTkFont(family=FONT_FAMILY, size=12),
                text_color=TEXT_PRIMARY if exists else TEXT_MUTED,
                anchor="w",
            ).grid(row=0, column=0, sticky="ew", padx=10, pady=6)

            ctk.CTkButton(
                row_frame,
                text="▶",
                width=34,
                height=26,
                fg_color=ACCENT_GREEN if exists else BG_HOVER,
                hover_color=ACCENT_GREEN_HOVER,
                state="normal" if exists else "disabled",
                command=lambda p=path: self._play_file(p),
            ).grid(row=0, column=1, padx=(0, 4), pady=4)

            ctk.CTkButton(
                row_frame,
                text="Ordner",
                width=62,
                height=26,
                fg_color=BG_HOVER,
                hover_color=BORDER_COLOR,
                text_color=TEXT_PRIMARY,
                font=ctk.CTkFont(family=FONT_FAMILY, size=11),
                command=lambda p=path: _open_folder_in_explorer(p.parent),
            ).grid(row=0, column=2, padx=(0, 8), pady=4)

    def _clear_history(self) -> None:
        self.config_mgr.clear_history()
        self._refresh_history_list()
        self._set_status("Verlauf geleert.", TEXT_SECONDARY)

    def _on_close(self) -> None:
        try:
            self.player.shutdown()
            self._persist_current_settings()
        except Exception:
            pass
        self.destroy()


def get_audio_duration_safe(path: Path, ffmpeg_path: str | None) -> float:
    from tts_engine import get_audio_duration

    return get_audio_duration(path, ffmpeg_path=ffmpeg_path)
