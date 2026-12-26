# Changelog

All notable changes to TypeMini are documented in this file.

The format is based on Keep a Changelog, and this project adheres to Semantic Versioning where practical.

## [Unreleased]

### Changed

- Repository layout: application code moved into the `src/typemini` package (`engine.cjs` included), tests stay in `tests/`, and `pyproject.toml` adds the `typemini` console script and `python -m typemini` entry point
- `MiniTypeUI` god object split into cohesive mixin modules (settings, models, engine worker/events, transcription, recording, text actions, history, calendar, vocabulary, lifecycle, UI language) with a thin composition root in `mini_ui.py`; helper logic extracted into `app_config`, `app_state`, `main_window`, `settings_store`, `hotkeys`, `dialogs`, `system_info` and `updates` modules

### Added

- Open speech recognition provider: GigaAM v4 e2e RNN-T ONNX model (MIT) downloaded from Hugging Face (`ai-sage/GigaEdge-Models`) with resume and SHA-256 verification, running on `onnxruntime` without the Type application
- Recognition engine selector in settings and a first-run dialog (installed Type engine or open GigaAM-v4)
- Optional LLM post-processing through an OpenAI-compatible server (for example Ollama or llama.cpp with GigaChat 3 Lightning)
- Open model row in the models dialog, auto-download and idle unload for the open provider
- Automated test suite: `pytest` with an 80% coverage gate across Python modules (isolated `APPDATA`, local HTTP test servers, mocked ONNX/OS parts), UI tests for the Tkinter shell, and Node built-in tests for `engine.cjs` helpers
- English interface localization and language selector
- “Move models…” action: moves downloaded GigaEdit and open GigaAM-v4 models to a new folder (with progress, size verification, rollback on error and removal of the old files) and switches the model folder to it in one step
- Issue templates, pull request template, contributing guide, security policy, and code of conduct

### Fixed

- Recording hotkeys no longer block the interface while the engine starts or a previous recording is transcribed: recording starts and stops immediately, the next recording captures audio right away, and a finished transcript is applied as soon as it is ready
- Synthetic Ctrl+V is postponed until hotkey modifiers are released (hold mode), so the paste is not turned into Ctrl+Alt+V
- `WasapiLoopbackRecorder.stop()` before `start()` no longer raises `AttributeError`

## [0.1.0] - 2026-12-25

### Added

- Lightweight Tkinter shell around the local GigaType/GigaAM runtime
- Local speech recognition and GigaEdit LLM text processing with giga600m/giga3b model choice
- Optional OpenAI-compatible cloud transcription
- Microphone, system audio (WASAPI loopback), and combined audio capture
- Global hotkey toggle and hold modes, automatic paste, system tray, autostart
- Configurable engine idle unload and model folder selection
- Automatic model download with resume and SHA-256 verification
- History, semantic search, notes, export, audio saving and cleanup
- Local `.ics` calendar support and “Start meeting”
- Custom words and automatic replacement dictionary
- Update notification without automatic installation
- Russian and English UI, secondary-monitor placement
- English README, MIT license, attribution notice, requirements and gitignore
