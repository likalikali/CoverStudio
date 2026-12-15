<div align="center">

# CoverStudio

**Local AI Piano Cover Generation, Transcription, Auditioning & Sheet Music Workstation**

[![Python Tests](https://github.com/likalikali/CoverStudio/actions/workflows/python.yml/badge.svg)](https://github.com/likalikali/CoverStudio/actions/workflows/python.yml)
[![Web Build](https://github.com/likalikali/CoverStudio/actions/workflows/web.yml/badge.svg)](https://github.com/likalikali/CoverStudio/actions/workflows/web.yml)
[![Python 3.12](https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![CUDA 12.6](https://img.shields.io/badge/PyTorch-CUDA%2012.6-EE4C2C?logo=pytorch&logoColor=white)](https://pytorch.org/)
[![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)](tsumugi-piano-cover/LICENSE)

**English** | [简体中文](README_zh.md) | [日本語](README_ja.md)

</div>

---

## Overview

**CoverStudio** is a self-hosted, GPU-accelerated **AI Piano Cover Workstation** engineered for local Windows desktops and laptops (including 6 GB VRAM GPUs such as RTX 3060 Laptop). Built on top of [anime-song/tsumugi-piano-cover](https://github.com/anime-song/tsumugi-piano-cover) and [anime-song/tsumugi](https://github.com/anime-song/tsumugi), it turns any song audio (`mp3`, `wav`, `flac`, `m4a`, `ogg`, etc.) or multi-track MIDI into expressive solo piano arrangements—complete with real-time piano-roll inspection, local SoundFont rendering, lossless `WAV` / 320 kbps `MP3` / `MIDI` export, and MusicXML sheet music engraving.

### Highlights

- **Single-Command Local Launcher (`start.bat`)**: One unified Windows entry point handles environment installation, CUDA 12.6 setup, verified FFmpeg Shared provisioning, diagnostics, and automatic transcription profile selection.
- **6 GB VRAM-Safe Pipeline**: Automatically offloads the cover Transformer to CPU during SheetSage / MERT analysis and manages GPU memory cleanly across transcription, generation, and score engraving.
- **Local SoundFont Engine & Direct `MIDI` / `WAV` / `MP3` Export**: Keeps your chosen `.sf2` / `.sf3` piano SoundFont resident in memory via `libfluidsynth` (`ctypes`) for instant take auditioning, alongside one-click `MIDI`, `WAV` (16-bit PCM), and `MP3` (320 kbps via FFmpeg `libmp3lame`) export in both SoundFont and built-in WebAudio modes.
- **Isolated Enhanced Transcription (`vocals` / `vocals+defrag`)**: Optional isolated Tsumugi runtime adding SheetSage2 vocal-melody fusion and offline Render & Compare sustained-note defragmentation (using a local General MIDI SoundFont without touching your auditioning piano SoundFont).
- **Musical Reliability Guardrails**:
  - **Sustain-Pedal Dropout Protection**: Combines CUDA-Graph-safe generation-time `pedal_guard` with a one-click **Fill Missing Pedal** post-processor (inserts musical CC64 re-pedaling only in dry dropout stretches while preserving every note and existing pedal segment; one-level undo).
  - **Conservative Trailing-Note Auto-Trim**: Automatically removes stray hallucinated notes generated past the end of the source song while preserving the natural ring-out of the final chord (transparently logged with one-click undo).
  - **Interactive Editing Toolkit**: Regenerate from any playhead position, truncate at playhead, fill missing intros from source MIDI, learn a custom performer taste vector from favorites, and engrave printable MusicXML scores with Verovio.
- **Trilingual UI**: Built-in **English / 简体中文 / 日本語** web interface.

---

## Architecture

```mermaid
flowchart LR
    A["Input Audio / MIDI"] --> B["Tsumugi Transcription\nBS-RoFormer 6-Stem + Neural Semi-CRF\n(Optional: Vocal Fusion + Defrag)"]
    A --> G["Dettato · Multi-track transcription"]
    G --> C
    B --> C["SheetSage2-Refined\nMERT Beats, Downbeats & Melody"]
    C --> D["Piano Cover Generator\nNotaGen-style Global-Patch + Local-Decoder\n+ Arrangement Planner + pedal_guard"]
    D --> E["Post-Processing Guardrails\nTimeline Validation, Auto Tail-Trim,\nManual Trim / Head-Splice / Pedal Repair"]
    E --> F["Audition & Export\nLocal FluidSynth (.sf2/.sf3) / WebAudio\nMIDI / WAV / MP3 / MusicXML (Verovio)"]
```

---

## Quick Start (Windows)

### Prerequisites

| Requirement | Specification |
| --- | --- |
| **OS** | Windows 10 / 11 (64-bit) |
| **GPU** | NVIDIA GPU with ≥ 6 GB VRAM (Driver ≥ 560.76 recommended for CUDA 12.6 wheels; no separate CUDA Toolkit needed) |
| **Python** | Python 3.12 (64-bit) with the Windows `py` launcher (`py -3.12`) |
| **Git** | [Git for Windows](https://git-scm.com/downloads/win) |
| **FluidSynth** *(optional)* | Required for local `.sf2`/`.sf3` rendering and `vocals+defrag` transcription (place `fluidsynth/bin` on `PATH` or in `../fluidsynth/bin`) |

### Installation & Launch

All setup, diagnostics, and startup flows are unified under a single root script: **[start.bat](start.bat)**.

```powershell
# 1. First-time setup (creates .venv, installs CUDA 12.6 PyTorch & verified FFmpeg Shared)
.\start.bat install

# 2. (Optional) Install isolated enhanced transcription runtime (vocal fusion + defrag)
.\start.bat install-enhanced

# 3. Launch CoverStudio (double-clicking start.bat works identically!)
.\start.bat
```

Open **`http://127.0.0.1:8100`** in your browser once the server prints the startup banner.

### CLI Reference

| Command | Description |
| --- | --- |
| `start.bat` | Start CoverStudio on GPU with **`auto`** transcription profile (`vocals+defrag` → `vocals` → `stable`, based on installed components) |
| `start.bat install` | Initialize local virtual environments, PyTorch CUDA 12.6, and FFmpeg Shared DLLs |
| `start.bat install-dettato` | Install Dettato 2.0.1 and its four models, or verify an existing external setup |
| `start.bat install-enhanced` | Install the pinned, isolated enhanced Tsumugi runtime (reuses local checkpoints offline) |
| `start.bat check` | Run system diagnostics (GPU, CUDA 12.6 tensor check, FFmpeg Shared, FluidSynth, GM SoundFont, active profile) |
| `start.bat --profile stable` | Force the baseline Tsumugi transcription pipeline |
| `start.bat --profile vocals` | Force Stage 1 enhanced transcription (SheetSage2 vocal-melody fusion) |
| `start.bat --profile vocals+defrag` | Force Stage 2 enhanced transcription (vocal fusion + offline Render & Compare defragmentation) |
| `start.bat --mode transcribe-cpu` | Run audio transcription on CPU while keeping piano cover generation on GPU |
| `start.bat --batch 2` | Set and persist the transcription window batch size (`1`–`4`; default `1` for 6 GB VRAM safety) |

---

## Dettato transcription

After the base install, run `start.bat install-dettato` and restart CoverStudio. The installer pins [Dettato](https://github.com/kobimusic/dettato) and four model revisions, verifies the downloads and keeps them in the ignored `.dettato` directory. To reuse an existing installation, set `DETTATO_DIR` to the folder containing `.venv` and `weights`, or place that folder next to CoverStudio as `Dettato`. External installations are checked without modifying them.

Select **Dettato** when adding audio or retranscribing a song. The browser remembers your selection. Uploading MIDI skips transcription. Dettato supplies the notes and drums. SheetSage guides beat mapping and estimates vocal roles. The shared MIDI model in the Tsumugi environment predicts chords and keys. If that environment is absent, the UI indicates missing harmony information. The next generation after restoring it upgrades the source. Legacy Dettato projects back up `source.mid` to `source.before_dettato_upgrade.mid` before upgrading. Existing takes are preserved.

## Enhanced Transcription Profiles

When `start.bat` runs in default `auto` mode, it selects the highest-capability profile whose local prerequisites are available:

| Profile | Description | Requirements |
| --- | --- | --- |
| **`vocals+defrag`** | Vocal-melody fusion + FluidSynth Render & Compare sustained-note defragmentation | Enhanced runtime + `fluidsynth` + local General MIDI `.sf2` (e.g., *MuseScore General* or *Timbres of Heaven*; piano-only `.sf2` files are automatically skipped) |
| **`vocals`** | SheetSage2 vocal-melody fusion with `low_vram_mode=True` | Enhanced runtime (`start.bat install-enhanced`) |
| **`stable`** | Original baseline Tsumugi stem-separated transcription | Base install (`start.bat install`) |

> Note: Your auditioning SoundFont in the Web UI (e.g., a dedicated grand piano `.sf2`) is managed independently from the General MIDI SoundFont used for `vocals+defrag` transcription.

---

## Project Structure

```text
CoverStudio/
├── start.bat                       # Single unified Windows entry point
├── windows_cover_studio.py         # Environment manager, diagnostics & launcher
├── enhanced_transcription.py       # Isolated enhanced Tsumugi runtime installer & asset discovery
├── README.md                       # English documentation
├── README_zh.md                    # Simplified Chinese documentation
├── README_ja.md                    # Japanese documentation
├── .github/workflows/              # CI pipelines (Python regression tests & Web UI build)
└── tsumugi-piano-cover/            # Core application source
    ├── cover_studio/               # FastAPI API, Engine, FluidSynth/MP3 renderer, MIDI post-processors
    ├── piano_ar/                   # Two-stage Global-Patch + Local-Decoder AR Transformer & BeatTokenizer
    ├── piano_cover/                # Piano cover generation, Arrangement Planner, style adaptation
    ├── piano_perf2score/           # Performance-to-MusicXML transcription model
    ├── piano_score/                # Symbolic score processing & engraving helpers
    ├── web/                        # React + TypeScript + Vite web interface (EN / ZH / JA)
    └── tests/                      # Pytest regression test suite
```

---

## Research Foundations & Upstream Credits

CoverStudio builds upon the following open-source projects and peer-reviewed research:

| Component | Upstream Project / Weights | Underlying Papers & Methods |
| --- | --- | --- |
| **Piano Cover Generation & Score Engraving** | [anime-song/tsumugi-piano-cover](https://github.com/anime-song/tsumugi-piano-cover) ([V2](https://huggingface.co/anime-song/tsumugi-piano-cover-v2) / [V1](https://huggingface.co/anime-song/tsumugi-piano-cover-v1)) | Two-stage Global-Patch + Local-Decoder autoregressive Transformer inspired by **NotaGen** (*Wang et al., 2025*), paired with an Arrangement Planner, Beat-Grid `OnsetHead`, and `piano_perf2score` (MusicXML via Verovio); trained/evaluated with PERiScoPe, PiJAMA, Pop2Piano, PIAST, and MAESTRO. |
| **Multi-Instrument Automatic Music Transcription** | [anime-song/tsumugi](https://github.com/anime-song/tsumugi) | Extends **Transkun**'s Neural Semi-CRF event-based transcription (*Yan, Cwitkowitz & Duan, NeurIPS 2021*) to all pitched instruments, combined with **BS-RoFormer** 6-stem source separation (*Lu et al., ICASSP 2024*), instrument refinement, velocity estimation, and FluidSynth Render & Compare post-processing. |
| **Beat, Meter & Lead Melody Analysis** | [anime-song/SheetSage2-Refined](https://github.com/anime-song/SheetSage2-Refined) ([HF](https://huggingface.co/anime-song/SheetSage2-Refined)) | Decoder-free `HeadBeats` and `HeadMelody` built on **MERT** self-supervised music representations (*Li et al., ICLR 2024*), extending **Sheet Sage** (*Donahue, Thickstun & Liang, ISMIR 2022*). |

---

## Development & Testing

```powershell
# Run the full Python regression suite
Push-Location tsumugi-piano-cover
.\.venv\Scripts\python.exe -m compileall -q cover_studio piano_ar piano_cover piano_perf2score piano_score
.\.venv\Scripts\python.exe -m pytest -q tests
Pop-Location

# Rebuild the React/TypeScript web frontend (outputs to tsumugi-piano-cover/cover_studio/static)
Push-Location tsumugi-piano-cover\web
npm ci
npm run build
Pop-Location
```

---

## License

- **Code**: Released under the **MIT License** (see [tsumugi-piano-cover/LICENSE](tsumugi-piano-cover/LICENSE)).
- **Pretrained Model Weights**: Upstream checkpoints (`tsumugi-piano-cover-v1/v2`, `SheetSage2-Refined`, etc.) are distributed by their respective authors under **CC BY-NC 4.0** (Non-Commercial). Please comply with the upstream weight licenses when using or redistributing outputs.
