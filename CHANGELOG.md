# Changelog

Alle wesentlichen Änderungen an **Gemini 3.8 TTS Studio** werden in dieser Datei dokumentiert.

## [v1.0.0] - 2026-12-04

### Hinzugefügt (Initial Release)
- **Moderne Dark-Mode Desktop-GUI** auf Basis von `customtkinter` mit High-DPI-Unterstützung für Windows 10/11 und eigenem App-Icon (`assets/icon.ico`).
- **Google Gemini 3.8 TTS Integration (`v1beta` Interactions API)** über das offizielle `google-genai`-SDK (`gemini-3.8-flash-tts` & `gemini-3.8-flash-lite-tts`).
- **Voice Replication & Stimmen-Verwaltung**: Eigene `voice_...`- / `voicekey_...`-IDs lokal speichern, aus Google AI Studio abrufen, auswählen oder entfernen – plus alle 30 Standard-Gemini-Stimmen als Fallback.
- **Temperament- & Emotions-Steuerung (`speech_metadata.style`)**: 5 Schnell-Presets (*Ruhig & Erzählend*, *Hype & Energie*, *Skeptisch & Nachdenklich*, *Direkt & Tacheles*, *Locker & Humorvoll*) und Freitextfeld, strikt vom Verbatim-Sprechtext getrennt.
- **Skript-Editor mit Non-Verbal-Tags**: Quick-Insert-Buttons für `<laugh>`, `<chuckle>`, `<sigh>`, `<short pause>`, `<long pause>`, `<breath>`, `<throat-clearing>`, `<gasp>`, `<cough>` und `<whispers>` sowie Live-Anzeige für Zeichen, Wörter, Chunks, geschätzte Dauer und Kosten.
- **Saubere Langtext-Verarbeitung**: Verarbeitung standardmäßig an einem Stück (bis 7.500 Zeichen); bei Überlänge sauberes Splitting an Satzenden (`.`, `!`, `?`) ohne Überlappung und nahtlose FFmpeg-Verkettung.
- **Optionale Studio-Nachbearbeitung**: 2-Pass EBU R128 Loudness-Normalisierung (`-16 LUFS, 48 kHz Mono`) sowie WAV- und MP3-Export über FFmpeg.
- **Integrierter Audio-Player & Verlauf**: Direktes Abspielen/Stoppen generierter Dateien in der App inkl. Verlaufsliste und Ordner-Schnellzugriff.
- **Windows-Release-Packaging**: Standalone `GeminiTTS.exe` (PyInstaller) sowie Windows-Installer `GeminiTTS_Setup_v1.0.0.exe` (Inno Setup 6).
