<div align="center">

<img src="assets/logo.png" alt="Gemini 3.8 TTS Studio Logo" width="128" height="128">

# Gemini 3.8 TTS Studio

**Schlanke Windows-Desktop-App im Dark Mode für Google Gemini 3.8 Text-to-Speech (`gemini-3.8-flash-tts` & `gemini-3.8-flash-lite-tts`)**

[![Python](https://img.shields.io/badge/Python-3.11%2B-3776AB?style=for-the-badge&logo=python&logoColor=white)](https://www.python.org/downloads/)
[![Platform](https://img.shields.io/badge/Windows-10%20%2F%2011%20(x64)-0078D6?style=for-the-badge&logo=windows11&logoColor=white)](https://github.com/ademtasdemir-dev/gemini-3.8-tts-studio/releases)
[![Gemini API](https://img.shields.io/badge/Gemini%20TTS-v1beta%20API-4285F4?style=for-the-badge&logo=google&logoColor=white)](https://aistudio.google.com/docs/models/gemini-3.8-flash-tts)
[![License: MIT](https://img.shields.io/badge/License-MIT-10B981?style=for-the-badge)](LICENSE)
[![Release](https://img.shields.io/badge/Release-v1.0.0-6366F1?style=for-the-badge)](https://github.com/ademtasdemir-dev/gemini-3.8-tts-studio/releases/tag/v1.0.0)

</div>

---

## Features

- **Aktuelle Gemini 3.8 TTS API (`v1beta`):** Nutzt das offizielle `google-genai`-SDK (`Interactions API` mit `speech_metadata` und `speech_config`) für `gemini-3.8-flash-tts` (maximale Qualität & Schauspiel-Nuancen) sowie `gemini-3.8-flash-lite-tts` (schnell & kostengünstig).
- **Voice Replication & Standard-Stimmen:** Verwalte eigene geklonte `voice_...`- oder `voicekey_...`-IDs (inkl. direktem Import aus deinem Google-AI-Studio-Konto) oder nutze alle 30 Studio-Standardstimmen (`Kore`, `Puck`, `Fenrir`, `Aoede` u. v. m.).
- **Regieanweisungen strikt vom Text getrennt (`speech_metadata.style`):** 5 Schnell-Presets (*Ruhig & Erzählend*, *Hype & Energie*, *Skeptisch & Nachdenklich*, *Direkt & Tacheles*, *Locker & Humorvoll*) plus eigenes Freitextfeld.
- **Skript-Editor mit Non-Verbal-Tags:** Quick-Insert-Leiste fügt `<laugh>`, `<chuckle>`, `<sigh>`, `<short pause>`, `<long pause>`, `<breath>`, `<throat-clearing>`, `<gasp>`, `<cough>` und `<whispers>` direkt an der Cursor-Position ein – inklusive Live-Zeichenzähler, Dauer- und Kostenschätzung.
- **Saubere Verarbeitung langer Texte:** Normale Skripte werden **an einem Stück** generiert. Erst oberhalb des API-Limits teilt die App sauber an Satzenden (`.`, `!`, `?`) und fügt die Segmente ohne Überschneidung über FFmpeg zusammen.
- **FFmpeg Studio-Loudnorm & Export:** Optionale 2-Pass-Normalisierung auf `-16 LUFS, 48 kHz Mono` sowie Export als `WAV` oder `MP3`.
- **Integrierter Player & Verlauf:** Direktes Abspielen/Stoppen generierter Audios in der App, Verlaufsliste zum schnellen Wiederanhören und automatische Persistenz (`config.json` + `.env`).

---

## Installation

### Option 1: Fertiger Windows-Installer oder Portable `.exe` (Empfohlen)

Lade dir unter [**GitHub Releases (v1.0.0)**](https://github.com/ademtasdemir-dev/gemini-3.8-tts-studio/releases/tag/v1.0.0) die gewünschte Datei herunter:

1. **Windows-Installer (`GeminiTTS_Setup_v1.0.0.exe`):**
   - Doppelklick auf `GeminiTTS_Setup_v1.0.0.exe`.
   - Installationspfad wählen (kein Python erforderlich!), optional Desktop-Verknüpfung aktivieren.
   - Deinstallation jederzeit sauber über Windows *Apps & Features*.
2. **Portable Einzeldatei (`GeminiTTS.exe`):**
   - Direkt per Doppelklick startbar – keine Installation nötig.
   - Konfiguration (`config.json`) wird automatisch unter `%APPDATA%\GeminiTTSStudio` gespeichert; optional wird auch eine `.env` direkt neben `GeminiTTS.exe` erkannt.

### Option 2: Für Entwickler (aus dem Source-Code)

**Voraussetzungen:** Python 3.11+ (Windows 10/11).

```bash
git clone https://github.com/ademtasdemir-dev/gemini-3.8-tts-studio.git
cd gemini-3.8-tts-studio
```

Danach einfach **`start.bat`** per Doppelklick starten – das Skript legt automatisch eine `.venv` an, installiert alle Pakete aus `requirements.txt` und startet die App.

Optional kannst du vorab deine Konfigurationsvorlage kopieren:
- `.env.example` → `.env` (für `GEMINI_API_KEY`)
- `config.example.json` → `config.json`

*(Alternativ kannst du deinen Gemini API-Key nach dem Start bequem direkt in der App eingeben und speichern.)*

---

## Wichtige Hinweise

### FFmpeg (für Studio-Loudnorm & MP3-Export)
Für reines `WAV` funktioniert die App auch ohne FFmpeg. Für die Nachbearbeitung **`FFmpeg Studio-Loudnorm (-16 LUFS, 48kHz Mono)`** sowie den **`MP3`-Export** wird FFmpeg benötigt:

```powershell
winget install Gyan.FFmpeg
```

Alternativ kannst du eine `ffmpeg.exe` einfach direkt in denselben Ordner neben `GeminiTTS.exe` legen.

### Windows-SmartScreen-Hinweis (unsignierter Open-Source-Build)
Da dieses Open-Source-Release nicht mit einem kostenpflichtigen Commercial-Code-Signing-Zertifikat signiert ist, kann Windows Defender SmartScreen beim ersten Start von `GeminiTTS_Setup_v1.0.0.exe` oder `GeminiTTS.exe` den Hinweis *„Der PC wurde geschützt“* anzeigen:

1. Klicke auf **„Weitere Informationen“**.
2. Klicke anschließend auf **„Trotzdem ausführen“**.

Der vollständige Quellcode ist in diesem Repository öffentlich einsehbar und lässt sich jederzeit selbst kompilieren.

---

## Selbst bauen (PyInstaller & Inno Setup)

```powershell
# 1. Virtuelle Umgebung & Build-Abhängigkeiten installieren
py -3 -m venv .venv
.venv\Scripts\pip install -r requirements.txt pyinstaller pillow

# 2. Standalone GeminiTTS.exe erzeugen
.venv\Scripts\python build_exe.py

# 3. Optional: Windows-Installer (Setup.exe) mit Inno Setup 6 kompilieren
winget install JRSoftware.InnoSetup
ISCC.exe installer.iss
```

Die fertigen Artefakte liegen danach im Ordner `dist/`.

---

## Lizenz

Veröffentlicht unter der [MIT-Lizenz](LICENSE).
