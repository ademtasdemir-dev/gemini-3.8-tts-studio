"""Core TTS engine, FFmpeg audio pipeline, text splitter, and audio player."""

from __future__ import annotations

import base64
import ctypes
import datetime
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import wave
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

try:
    from google import genai
except ImportError:  # pragma: no cover - handled gracefully at runtime
    genai = None  # type: ignore[assignment]

try:
    import pygame
except ImportError:  # pragma: no cover - Windows MCI fallback handles playback
    pygame = None  # type: ignore[assignment]


MAX_CHUNK_CHARS = 7500
DEFAULT_SAMPLE_RATE = 24000
TARGET_LOUDNORM_SAMPLE_RATE = 48000
CHUNK_GAP_SECONDS = 0.20

MODELS: list[tuple[str, str]] = [
    ("gemini-3.8-flash-tts", "gemini-3.8-flash-tts — Beste Qualität & Schauspiel"),
    ("gemini-3.8-flash-lite-tts", "gemini-3.8-flash-lite-tts — Schnell & günstig"),
]

LANGUAGES: list[tuple[str, str]] = [
    ("Türkisch (tr)", "tr"),
    ("Deutsch (de)", "de"),
    ("Englisch (en)", "en"),
    ("Automatisch (auto)", "auto"),
]

PREBUILT_VOICES: list[tuple[str, str]] = [
    ("Kore", "Kore — Firm"),
    ("Puck", "Puck — Upbeat"),
    ("Zephyr", "Zephyr — Bright"),
    ("Charon", "Charon — Informative"),
    ("Fenrir", "Fenrir — Excitable"),
    ("Leda", "Leda — Youthful"),
    ("Orus", "Orus — Firm"),
    ("Aoede", "Aoede — Breezy"),
    ("Callirrhoe", "Callirrhoe — Easy-going"),
    ("Autonoe", "Autonoe — Bright"),
    ("Enceladus", "Enceladus — Breathy"),
    ("Iapetus", "Iapetus — Clear"),
    ("Umbriel", "Umbriel — Easy-going"),
    ("Algieba", "Algieba — Smooth"),
    ("Despina", "Despina — Smooth"),
    ("Erinome", "Erinome — Clear"),
    ("Algenib", "Algenib — Gravelly"),
    ("Rasalgethi", "Rasalgethi — Informative"),
    ("Laomedeia", "Laomedeia — Upbeat"),
    ("Achernar", "Achernar — Soft"),
    ("Alnilam", "Alnilam — Firm"),
    ("Schedar", "Schedar — Even"),
    ("Gacrux", "Gacrux — Mature"),
    ("Pulcherrima", "Pulcherrima — Forward"),
    ("Achird", "Achird — Friendly"),
    ("Zubenelgenubi", "Zubenelgenubi — Casual"),
    ("Vindemiatrix", "Vindemiatrix — Gentle"),
    ("Sadachbia", "Sadachbia — Lively"),
    ("Sadaltager", "Sadaltager — Knowledgeable"),
    ("Sulafat", "Sulafat — Warm"),
]

STYLE_PRESETS: dict[str, str] = {
    "Ruhig & Erzählend": "calm, warm, storytelling tone, natural pauses, relaxed pace",
    "Hype & Energie": "energetic, enthusiastic, motivating, dynamic intonation, upbeat",
    "Skeptisch & Nachdenklich": "thoughtful, skeptical, questioning tone, deliberate pauses",
    "Direkt & Tacheles": "serious, direct, assertive, clear articulation, confident",
    "Locker & Humorvoll": "casual, humorous, slight grin, conversational, natural rhythm",
}

# Verified angle-bracket inline tags supported by Gemini 3.8 TTS
NON_VERBAL_TAGS: list[tuple[str, str]] = [
    ("Lachen", "<laugh>"),
    ("Schmunzeln", "<chuckle>"),
    ("Seufzen", "<sigh>"),
    ("Kurze Pause", "<short pause>"),
    ("Lange Pause", "<long pause>"),
    ("Atmen", "<breath>"),
    ("Räuspern", "<throat-clearing>"),
    ("Keuchen", "<gasp>"),
    ("Husten", "<cough>"),
    ("Flüstern", "<whispers>"),
]


class TTSError(Exception):
    """Base error for TTS generation and processing."""


class InvalidAPIKeyError(TTSError):
    """Raised when the Gemini API key is missing or rejected."""


class InvalidVoiceError(TTSError):
    """Raised when the configured voice ID or prebuilt voice is invalid."""


class QuotaExceededError(TTSError):
    """Raised when the API rate limit or quota is exhausted."""


class FFmpegNotFoundError(TTSError):
    """Raised when FFmpeg is required but not installed."""


class FFmpegProcessingError(TTSError):
    """Raised when FFmpeg fails during concatenation, loudnorm, or export."""


@dataclass
class GenerationResult:
    """Result metadata returned after successful TTS generation."""

    output_path: Path
    duration_sec: float
    chars: int
    chunks: int
    model: str
    voice_label: str
    output_format: str
    loudnorm_applied: bool


def _subprocess_flags() -> int:
    if sys.platform == "win32":
        return getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)
    return 0


def find_ffmpeg(app_dir: Path | None = None) -> str | None:
    """Locate ffmpeg executable next to the executable, app_dir, or on PATH."""
    candidates: list[Path] = []
    if getattr(sys, "frozen", False):
        exe_dir = Path(sys.executable).resolve().parent
        candidates.extend([exe_dir / "ffmpeg.exe", exe_dir / "ffmpeg"])
        meipass = getattr(sys, "_MEIPASS", None)
        if meipass:
            mp = Path(meipass)
            candidates.extend([mp / "ffmpeg.exe", mp / "ffmpeg"])
    if app_dir:
        candidates.extend([app_dir / "ffmpeg.exe", app_dir / "ffmpeg"])
    for cand in candidates:
        if cand.is_file():
            return str(cand)
    return shutil.which("ffmpeg")


def _find_ffprobe(ffmpeg_path: str | None = None) -> str | None:
    if ffmpeg_path:
        ffp = Path(ffmpeg_path)
        probe_name = "ffprobe.exe" if ffp.name.lower().endswith(".exe") else "ffprobe"
        sibling = ffp.with_name(probe_name)
        if sibling.is_file():
            return str(sibling)
    return shutil.which("ffprobe")


def wrap_pcm_to_wav(
    pcm_bytes: bytes,
    sample_rate: int = DEFAULT_SAMPLE_RATE,
    channels: int = 1,
    sample_width: int = 2,
) -> bytes:
    """Wrap raw 16-bit PCM bytes in a standard RIFF WAV container."""
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(channels)
        wf.setsampwidth(sample_width)
        wf.setframerate(sample_rate)
        wf.writeframes(pcm_bytes)
    return buf.getvalue()


def get_audio_duration(file_path: Path, ffmpeg_path: str | None = None) -> float:
    """Return audio duration in seconds for WAV or MP3 files."""
    if not file_path.is_file():
        return 0.0

    if file_path.suffix.lower() == ".wav":
        try:
            with wave.open(str(file_path), "rb") as wf:
                frames = wf.getnframes()
                rate = wf.getframerate()
                return frames / float(rate) if rate > 0 else 0.0
        except (wave.Error, OSError):
            pass

    ffprobe = _find_ffprobe(ffmpeg_path)
    if ffprobe:
        try:
            proc = subprocess.run(
                [
                    ffprobe,
                    "-v",
                    "error",
                    "-show_entries",
                    "format=duration",
                    "-of",
                    "default=noprint_wrappers=1:nokey=1",
                    str(file_path),
                ],
                capture_output=True,
                text=True,
                timeout=10,
                creationflags=_subprocess_flags(),
            )
            if proc.returncode == 0 and proc.stdout.strip():
                return float(proc.stdout.strip())
        except (OSError, ValueError, subprocess.SubprocessError):
            pass

    if file_path.suffix.lower() == ".mp3":
        # Rough fallback estimate for 192 kbps MP3
        return file_path.stat().st_size / 24000.0
    return 0.0


def _split_oversized_segment(segment: str, max_chars: int) -> list[str]:
    """Split a single long segment at clause/space boundaries without breaking <tags>."""
    parts: list[str] = []
    remaining = segment.strip()
    while len(remaining) > max_chars:
        window = remaining[:max_chars]
        # Avoid cutting inside an inline tag <...>
        last_open = window.rfind("<")
        last_close = window.rfind(">")
        if last_open > last_close:
            cut_limit = last_open
        else:
            cut_limit = max_chars

        search_slice = remaining[:cut_limit]
        split_at = -1
        for sep in ("; ", ", ", " "):
            idx = search_slice.rfind(sep)
            if idx > 0:
                split_at = idx + len(sep)
                break

        if split_at <= 0:
            split_at = cut_limit if cut_limit > 0 else max_chars

        head = remaining[:split_at].strip()
        if head:
            parts.append(head)
        remaining = remaining[split_at:].strip()

    if remaining:
        parts.append(remaining)
    return parts


def split_text_cleanly(text: str, max_chars: int = MAX_CHUNK_CHARS) -> list[str]:
    """Split text into chunks up to max_chars at sentence boundaries with zero overlap.

    Normal scripts <= max_chars are always returned as a single piece.
    """
    cleaned = text.strip()
    if not cleaned:
        return []
    if len(cleaned) <= max_chars:
        return [cleaned]

    # Split cleanly into sentences ending with . ! ? (plus optional closing quotes/brackets)
    sentences = re.findall(r'[^.!?]+(?:[.!?]+["\'\)\]]*)?(?=\s+|$)', cleaned)
    if not sentences:
        sentences = [cleaned]
    chunks: list[str] = []
    current = ""

    for sentence in sentences:
        sentence = sentence.strip()
        if not sentence:
            continue

        if len(sentence) > max_chars:
            if current:
                chunks.append(current)
                current = ""
            chunks.extend(_split_oversized_segment(sentence, max_chars))
            continue

        candidate = f"{current} {sentence}".strip() if current else sentence
        if len(candidate) <= max_chars:
            current = candidate
        else:
            if current:
                chunks.append(current)
            current = sentence

    if current:
        chunks.append(current)

    return chunks


def estimate_usage(text: str, model: str) -> dict[str, Any]:
    """Estimate character count, chunks, duration, and USD cost for Gemini 3.8 TTS."""
    cleaned = text.strip()
    chars = len(cleaned)
    words = len(cleaned.split()) if cleaned else 0
    chunks = len(split_text_cleanly(cleaned)) if cleaned else 0

    spoken_text = re.sub(r"<[^>]+>", " ", cleaned)
    spoken_chars = len(re.sub(r"\s+", " ", spoken_text).strip())
    est_seconds = (spoken_chars / 14.5) if spoken_chars > 0 else 0.0

    # Gemini 3.8 TTS pricing schedule (25 audio tokens per second)
    is_2027_or_later = datetime.date.today() >= datetime.date(2027, 1, 1)
    if is_2027_or_later:
        input_per_1m = 1.00
        output_per_1m = 12.00 if "lite" in model else 18.00
    else:
        input_per_1m = 0.50
        output_per_1m = 6.00 if "lite" in model else 9.00

    est_input_tokens = chars / 4.0
    est_output_tokens = est_seconds * 25.0
    est_cost_usd = (
        (est_input_tokens / 1_000_000.0) * input_per_1m
        + (est_output_tokens / 1_000_000.0) * output_per_1m
    )

    return {
        "chars": chars,
        "words": words,
        "chunks": chunks,
        "est_seconds": est_seconds,
        "est_cost_usd": est_cost_usd,
    }


def _safe_filename_slug(value: str) -> str:
    slug = re.sub(r"[^A-Za-z0-9_-]+", "_", value.strip()).strip("_")
    return slug[:28] or "voice"


class TTSEngine:
    """Handles Gemini 3.8 TTS synthesis (v1beta) and FFmpeg audio post-processing."""

    def __init__(self, app_dir: Path | None = None) -> None:
        self.app_dir = Path(app_dir) if app_dir else Path(__file__).resolve().parent

    def get_ffmpeg_path(self) -> str | None:
        return find_ffmpeg(self.app_dir)

    def _build_client(self, api_key: str) -> Any:
        if genai is None:
            raise TTSError(
                "Das Paket 'google-genai' ist nicht installiert. "
                "Bitte installiere die Pakete aus requirements.txt."
            )
        clean_key = api_key.strip()
        if not clean_key:
            raise InvalidAPIKeyError(
                "Kein Gemini API-Key hinterlegt. Bitte API-Key eingeben und speichern."
            )
        return genai.Client(
            api_key=clean_key,
            http_options={"api_version": "v1beta"},
        )

    @staticmethod
    def _map_api_error(exc: Exception, voice_id: str) -> TTSError:
        status_code = getattr(exc, "status_code", None) or getattr(exc, "code", None)
        msg = str(exc)
        low = msg.lower()

        if (
            status_code in (401, 403)
            or "api_key_invalid" in low
            or "api key not valid" in low
            or "permission_denied" in low
            or "unauthenticated" in low
            or "invalid api key" in low
        ):
            return InvalidAPIKeyError(
                "Der Gemini API-Key wurde abgelehnt (ungültig oder fehlende Berechtigung).\n"
                f"Details: {msg}"
            )

        if status_code == 429 or "resource_exhausted" in low or "quota" in low or "rate limit" in low:
            return QuotaExceededError(
                "API-Limit oder Kontingent erreicht (429 / Quota). "
                "Bitte kurz warten oder Abrechnung in Google AI Studio prüfen.\n"
                f"Details: {msg}"
            )

        if (
            "voice" in low
            and (
                status_code in (400, 404)
                or "not found" in low
                or "invalid" in low
                or "expired" in low
                or "unknown" in low
            )
        ):
            return InvalidVoiceError(
                f"Die Stimme '{voice_id}' ist ungültig, nicht gefunden oder abgelaufen.\n"
                f"Details: {msg}"
            )

        return TTSError(f"Fehler bei der Gemini TTS API-Anfrage: {msg}")

    def list_account_voices(self, api_key: str) -> list[dict[str, str]]:
        """Load stored custom voices (replicated/prompted) from the Gemini Voices API."""
        client = self._build_client(api_key)
        try:
            response = client.voices.list(type_=["replicated", "prompted"], page_size=100)
        except Exception as exc:
            raise self._map_api_error(exc, "") from exc

        voices: list[dict[str, str]] = []
        for voice in getattr(response, "voices", None) or []:
            vid = getattr(voice, "id", None)
            if not vid:
                continue
            display_name = getattr(voice, "display_name", None) or vid
            vtype = str(getattr(voice, "type", "") or "")
            voices.append({"name": str(display_name), "id": str(vid), "type": vtype})
        return voices

    @staticmethod
    def _extract_audio_bytes(interaction: Any) -> bytes:
        """Extract decoded audio bytes from an Interaction response."""
        raw_data = None
        output_audio = getattr(interaction, "output_audio", None)
        if output_audio is not None:
            raw_data = getattr(output_audio, "data", None)

        if not raw_data:
            for step in getattr(interaction, "steps", None) or []:
                if getattr(step, "type", None) != "model_output":
                    continue
                for item in getattr(step, "content", None) or []:
                    if getattr(item, "type", None) == "audio" and getattr(item, "data", None):
                        raw_data = item.data
                        break
                if raw_data:
                    break

        if not raw_data:
            raise TTSError(
                "Die API hat keine Audiodaten zurückgeliefert. "
                "Bitte Eingabetext und Stimmen-Auswahl prüfen."
            )

        if isinstance(raw_data, (bytes, bytearray)):
            audio_bytes = bytes(raw_data)
        elif isinstance(raw_data, str):
            audio_bytes = base64.b64decode(raw_data)
        else:
            raise TTSError("Unerwartetes Audio-Datenformat von der API erhalten.")

        if not audio_bytes.startswith(b"RIFF"):
            audio_bytes = wrap_pcm_to_wav(audio_bytes, sample_rate=DEFAULT_SAMPLE_RATE)
        return audio_bytes

    def _synthesize_chunk(
        self,
        client: Any,
        model: str,
        text: str,
        voice_id: str,
        style: str,
        language_code: str,
    ) -> bytes:
        content_item: dict[str, Any] = {
            "type": "text",
            "text": text,
        }
        clean_style = style.strip()
        if clean_style:
            content_item["annotations"] = [
                {
                    "type": "speech_metadata",
                    "style": clean_style,
                }
            ]

        speech_entry: dict[str, Any] = {"voice": voice_id}
        clean_lang = language_code.strip()
        if clean_lang and clean_lang != "auto":
            speech_entry["language"] = clean_lang

        def _call(entry: dict[str, Any]) -> Any:
            return client.interactions.create(
                model=model,
                input=[{"type": "user_input", "content": [content_item]}],
                response_format={"type": "audio"},
                generation_config={"speech_config": [entry]},
            )

        try:
            interaction = _call(speech_entry)
        except Exception as exc:
            msg_low = str(exc).lower()
            status_code = getattr(exc, "status_code", None) or getattr(exc, "code", None)
            if "language" in speech_entry and status_code == 400 and "language" in msg_low:
                fallback_entry = {"voice": voice_id}
                try:
                    interaction = _call(fallback_entry)
                except Exception as retry_exc:
                    raise self._map_api_error(retry_exc, voice_id) from retry_exc
            else:
                raise self._map_api_error(exc, voice_id) from exc

        return self._extract_audio_bytes(interaction)

    @staticmethod
    def _concat_wav_chunks_ffmpeg(
        chunk_paths: list[Path],
        output_wav: Path,
        ffmpeg_path: str,
        gap_seconds: float = CHUNK_GAP_SECONDS,
    ) -> None:
        """Concatenate WAV chunks seamlessly with a short silence gap and zero overlap."""
        cmd: list[str] = [ffmpeg_path, "-y"]
        for path in chunk_paths:
            cmd.extend(["-i", str(path)])

        filter_parts: list[str] = []
        concat_inputs: list[str] = []
        n = len(chunk_paths)

        for idx in range(n):
            filter_parts.append(
                f"[{idx}:a]aformat=sample_fmts=s16:sample_rates={DEFAULT_SAMPLE_RATE}:"
                f"channel_layouts=mono[a{idx}]"
            )
            concat_inputs.append(f"[a{idx}]")
            if idx < n - 1 and gap_seconds > 0:
                filter_parts.append(
                    f"anullsrc=r={DEFAULT_SAMPLE_RATE}:cl=mono:d={gap_seconds:.3f}[g{idx}]"
                )
                concat_inputs.append(f"[g{idx}]")

        total_segments = len(concat_inputs)
        filter_complex = ";".join(filter_parts) + (
            f";{''.join(concat_inputs)}concat=n={total_segments}:v=0:a=1[outa]"
        )

        cmd.extend(
            [
                "-filter_complex",
                filter_complex,
                "-map",
                "[outa]",
                "-c:a",
                "pcm_s16le",
                str(output_wav),
            ]
        )

        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=180,
            creationflags=_subprocess_flags(),
        )
        if proc.returncode != 0:
            raise FFmpegProcessingError(
                f"FFmpeg-Verkettung fehlgeschlagen:\n{proc.stderr[-800:]}"
            )

    @staticmethod
    def _concat_wav_chunks_python(
        chunk_paths: list[Path],
        output_wav: Path,
        gap_seconds: float = CHUNK_GAP_SECONDS,
    ) -> None:
        """Pure-Python fallback concatenation for plain WAV when FFmpeg is absent."""
        with wave.open(str(chunk_paths[0]), "rb") as first:
            params = first.getparams()
        silence_frames = int(params.framerate * gap_seconds)
        silence_bytes = b"\x00" * (silence_frames * params.nchannels * params.sampwidth)

        with wave.open(str(output_wav), "wb") as out_wf:
            out_wf.setparams(params)
            for idx, path in enumerate(chunk_paths):
                with wave.open(str(path), "rb") as in_wf:
                    out_wf.writeframes(in_wf.readframes(in_wf.getnframes()))
                if idx < len(chunk_paths) - 1 and silence_bytes:
                    out_wf.writeframes(silence_bytes)

    @staticmethod
    def _extract_loudnorm_stats(stderr_text: str) -> dict[str, Any] | None:
        matches = re.findall(r"\{[^{}]*\"input_i\"[^{}]*\}", stderr_text, flags=re.DOTALL)
        if not matches:
            return None
        try:
            stats = json.loads(matches[-1])
        except json.JSONDecodeError:
            return None

        required = ("input_i", "input_tp", "input_lra", "input_thresh", "target_offset")
        for key in required:
            val = str(stats.get(key, "")).strip().lower()
            if not val or val in ("-inf", "inf", "nan"):
                return None
        return stats

    def _postprocess_ffmpeg(
        self,
        input_wav: Path,
        output_path: Path,
        output_format: str,
        loudnorm_enabled: bool,
        ffmpeg_path: str,
    ) -> None:
        """Apply optional 2-pass Studio-Loudnorm (-16 LUFS, 48kHz Mono) and export WAV/MP3."""
        audio_filter: str | None = None

        if loudnorm_enabled:
            null_sink = "NUL" if sys.platform == "win32" else "/dev/null"
            pass1_cmd = [
                ffmpeg_path,
                "-y",
                "-i",
                str(input_wav),
                "-af",
                "loudnorm=I=-16:TP=-1.5:LRA=11:print_format=json",
                "-f",
                "null",
                null_sink,
            ]
            pass1 = subprocess.run(
                pass1_cmd,
                capture_output=True,
                text=True,
                timeout=180,
                creationflags=_subprocess_flags(),
            )
            stats = self._extract_loudnorm_stats(pass1.stderr) if pass1.returncode == 0 else None
            if stats is not None:
                audio_filter = (
                    f"loudnorm=I=-16:TP=-1.5:LRA=11:linear=true:"
                    f"measured_I={stats['input_i']}:"
                    f"measured_TP={stats['input_tp']}:"
                    f"measured_LRA={stats['input_lra']}:"
                    f"measured_thresh={stats['input_thresh']}:"
                    f"offset={stats['target_offset']}"
                )
            else:
                audio_filter = "loudnorm=I=-16:TP=-1.5:LRA=11"

        cmd: list[str] = [ffmpeg_path, "-y", "-i", str(input_wav)]
        if audio_filter:
            cmd.extend(["-af", audio_filter])
        if loudnorm_enabled:
            cmd.extend(["-ar", str(TARGET_LOUDNORM_SAMPLE_RATE), "-ac", "1"])

        if output_format == "mp3":
            cmd.extend(["-c:a", "libmp3lame", "-b:a", "192k"])
        else:
            cmd.extend(["-c:a", "pcm_s16le"])

        cmd.append(str(output_path))

        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=180,
            creationflags=_subprocess_flags(),
        )
        if proc.returncode != 0:
            raise FFmpegProcessingError(
                f"FFmpeg-Nachbearbeitung fehlgeschlagen:\n{proc.stderr[-800:]}"
            )

    def generate_speech(
        self,
        *,
        api_key: str,
        text: str,
        model: str,
        voice_id: str,
        voice_label: str,
        style: str,
        language_code: str,
        output_dir: Path,
        output_format: str = "wav",
        loudnorm_enabled: bool = False,
        progress_callback: Callable[[str], None] | None = None,
    ) -> GenerationResult:
        """Synthesize text to audio file, optionally normalizing and converting via FFmpeg."""
        clean_text = text.strip()
        if not clean_text:
            raise TTSError("Bitte gib zuerst einen Sprechtext ein.")

        clean_voice = voice_id.strip()
        if not clean_voice:
            raise InvalidVoiceError("Keine gültige Stimme oder Voice-ID ausgewählt.")

        fmt = output_format.lower().strip()
        if fmt not in ("wav", "mp3"):
            fmt = "wav"

        ffmpeg_path = self.get_ffmpeg_path()
        if (loudnorm_enabled or fmt == "mp3") and not ffmpeg_path:
            raise FFmpegNotFoundError(
                "FFmpeg wurde nicht gefunden, wird aber für Studio-Loudnorm (-16 LUFS) "
                "oder MP3-Export benötigt.\n\n"
                "Bitte FFmpeg installieren (z. B. 'winget install Gyan.FFmpeg') "
                "oder ffmpeg.exe in den App-Ordner legen."
            )

        client = self._build_client(api_key)
        chunks = split_text_cleanly(clean_text, max_chars=MAX_CHUNK_CHARS)
        if not chunks:
            raise TTSError("Der eingegebene Text ist leer.")

        output_dir.mkdir(parents=True, exist_ok=True)
        timestamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
        slug = _safe_filename_slug(voice_label or clean_voice)
        final_path = output_dir / f"tts_{timestamp}_{slug}.{fmt}"

        with tempfile.TemporaryDirectory(prefix="gemini_tts_") as tmp_dir_str:
            tmp_dir = Path(tmp_dir_str)
            chunk_paths: list[Path] = []
            total = len(chunks)

            for idx, chunk in enumerate(chunks, start=1):
                if progress_callback:
                    if total == 1:
                        progress_callback("Generiere Audio über Gemini 3.8 TTS...")
                    else:
                        progress_callback(f"Generiere Teil {idx}/{total} über Gemini 3.8 TTS...")

                wav_bytes = self._synthesize_chunk(
                    client=client,
                    model=model,
                    text=chunk,
                    voice_id=clean_voice,
                    style=style,
                    language_code=language_code,
                )
                chunk_path = tmp_dir / f"chunk_{idx:03d}.wav"
                chunk_path.write_bytes(wav_bytes)
                chunk_paths.append(chunk_path)

            if total == 1:
                combined_wav = chunk_paths[0]
            else:
                if progress_callback:
                    progress_callback(f"Füge {total} Audio-Teile nahtlos zusammen...")
                combined_wav = tmp_dir / "combined.wav"
                if ffmpeg_path:
                    self._concat_wav_chunks_ffmpeg(chunk_paths, combined_wav, ffmpeg_path)
                else:
                    self._concat_wav_chunks_python(chunk_paths, combined_wav)

            if loudnorm_enabled or fmt == "mp3":
                if progress_callback:
                    action = (
                        "Wende Studio-Loudnorm (-16 LUFS, 48kHz) an..."
                        if loudnorm_enabled
                        else "Konvertiere nach MP3..."
                    )
                    progress_callback(action)
                assert ffmpeg_path is not None
                self._postprocess_ffmpeg(
                    input_wav=combined_wav,
                    output_path=final_path,
                    output_format=fmt,
                    loudnorm_enabled=loudnorm_enabled,
                    ffmpeg_path=ffmpeg_path,
                )
            else:
                shutil.copy2(combined_wav, final_path)

        duration_sec = get_audio_duration(final_path, ffmpeg_path=ffmpeg_path)
        return GenerationResult(
            output_path=final_path,
            duration_sec=duration_sec,
            chars=len(clean_text),
            chunks=total,
            model=model,
            voice_label=voice_label or clean_voice,
            output_format=fmt,
            loudnorm_applied=loudnorm_enabled,
        )


class AudioPlayer:
    """Integrated non-blocking WAV/MP3 player with pygame-ce and Windows MCI fallback."""

    def __init__(self) -> None:
        self._backend: str = "none"
        self._current_path: Path | None = None
        self._mci_alias = "gemini_tts_player"
        self._pygame_ready = False

    def _ensure_backend(self) -> str:
        if self._backend != "none":
            return self._backend

        if pygame is not None:
            try:
                if not pygame.mixer.get_init():
                    pygame.mixer.init()
                self._pygame_ready = True
                self._backend = "pygame"
                return self._backend
            except Exception:
                self._pygame_ready = False

        if sys.platform == "win32":
            self._backend = "mci"
            return self._backend

        raise TTSError(
            "Kein Audio-Wiedergabe-Backend verfügbar. "
            "Bitte 'pygame-ce' aus requirements.txt installieren."
        )

    @staticmethod
    def _mci_send(command: str) -> tuple[int, str]:
        if sys.platform != "win32":
            return 1, ""
        buf = ctypes.create_unicode_buffer(256)
        err = ctypes.windll.winmm.mciSendStringW(command, buf, 255, 0)
        return err, buf.value

    @property
    def current_path(self) -> Path | None:
        return self._current_path

    def play(self, file_path: Path | str) -> None:
        path = Path(file_path)
        if not path.is_file():
            raise TTSError(f"Audiodatei nicht gefunden: {path}")

        self.stop()
        backend = self._ensure_backend()

        if backend == "pygame":
            try:
                pygame.mixer.music.load(str(path))
                pygame.mixer.music.play()
                self._current_path = path
                return
            except Exception as exc:
                raise TTSError(f"Audio-Wiedergabe fehlgeschlagen: {exc}") from exc

        if backend == "mci":
            err, _ = self._mci_send(f'open "{path}" alias {self._mci_alias}')
            if err != 0:
                raise TTSError(f"Windows MCI konnte die Datei nicht öffnen (Code {err}).")
            err, _ = self._mci_send(f"play {self._mci_alias}")
            if err != 0:
                self._mci_send(f"close {self._mci_alias}")
                raise TTSError(f"Windows MCI Wiedergabefehler (Code {err}).")
            self._current_path = path

    def stop(self) -> None:
        if self._backend == "pygame" and self._pygame_ready:
            try:
                pygame.mixer.music.stop()
                if hasattr(pygame.mixer.music, "unload"):
                    pygame.mixer.music.unload()
            except Exception:
                pass
        elif self._backend == "mci":
            self._mci_send(f"stop {self._mci_alias}")
            self._mci_send(f"close {self._mci_alias}")
        self._current_path = None

    def is_playing(self) -> bool:
        if self._backend == "pygame" and self._pygame_ready:
            try:
                busy = bool(pygame.mixer.music.get_busy())
                if not busy:
                    self._current_path = None
                return busy
            except Exception:
                return False
        if self._backend == "mci" and self._current_path is not None:
            err, status = self._mci_send(f"status {self._mci_alias} mode")
            if err == 0 and status.strip().lower() == "playing":
                return True
            self.stop()
            return False
        return False

    def shutdown(self) -> None:
        self.stop()
        if self._backend == "pygame" and self._pygame_ready:
            try:
                pygame.mixer.quit()
            except Exception:
                pass
            self._pygame_ready = False
        self._backend = "none"
