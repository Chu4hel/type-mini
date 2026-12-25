# TypeMini

**TypeMini** is a lightweight, unofficial desktop shell for local dictation and meeting notes built around the GigaType/GigaAM engine installed with the original **Type** application.

It is a separate project and is **not affiliated with, endorsed by, or distributed by** the authors of Type, GigaType, GigaAM, Sber, or OpenWhispr.

> **No original binaries or model weights are included in this repository.**  
> You must install the original Type application separately (or otherwise obtain a licensed copy of its `gigatype_runtime.node` and models) and point TypeMini at it. Model weights and the native runtime remain subject to their own licenses and terms.

## Features

- Local speech recognition with the GigaType/GigaAM native runtime
- Local GigaEdit LLM post-processing, with a choice between:
  - **Light** — `giga600m` (`llm_small`), faster
  - **Accurate** — `giga3b`, more accurate but requires a ~1.9 GB download
- Optional OpenAI-compatible cloud transcription API
- Audio source selection:
  - microphone (selectable input device)
  - system audio (WASAPI loopback from selectable output device)
  - microphone + system audio mixed
- Global hotkey, toggle and hold modes, automatic paste into the active window
- System tray support; closing the window hides it to the tray
- Configurable idle timeout that unloads the engine and frees model memory
- Model manager with automatic download, resume, size and SHA-256 checks
- Dictation history, search, semantic search, export, notes as text files
- Custom dictionary and automatic replacements for misrecognized words
- Local `.ics` calendar support with upcoming events and “Start meeting”
- Audio saving and cleanup, start-with-Windows, sound cues
- Update notification only (no automatic download or installation)
- English and Russian interface languages
- Main window opens on the secondary monitor when one is connected

## Design philosophy

TypeMini deliberately uses a minimal, utilitarian Tkinter interface instead of a
heavyweight web-based shell. The goal is predictable low overhead: when the
local engine is unloaded, the shell itself stays small (roughly 15–20 MB of
private memory), leaving the memory budget to the speech and language models.
The look is intentionally simple and functional rather than flashy: keyboard-first
dictation, clear settings, and no Electron runtime required for the UI.

## Requirements

- Windows 10/11 x64
- Python 3.10+ (tested with Python 3.13)
- Node.js 22+ (tested with Node 22.17)
- Installed original Type application providing `resources/bin/gigatype_runtime.node` and the bundled `resources/gigatype-model` layout
- Python packages:
  - `numpy` — required for WASAPI/system audio capture and semantic search
  - `onnxruntime` and `tokenizers` — required only for local semantic search

Install Python dependencies:

```powershell
pip install -r requirements.txt
```

## Configuration

Set the path to the native runtime if Type is not installed in a standard location:

```powershell
$env:GIGATYPE_ADDON = "C:\Program Files\Type\resources\bin\gigatype_runtime.node"
```

Optional environment variables:

| Variable | Purpose |
|---|---|
| `GIGATYPE_ADDON` | Path to `gigatype_runtime.node` |
| `GIGATYPE_MODEL_ROOT` | Model cache folder (`%APPDATA%\Type\model-cache\gigatype` by default) |
| `GIGATYPE_BUNDLED_MODEL_ROOT` | Folder containing bundled `core.tar`, `asr`, `llm_passthrough` |
| `TYPE_IDLE_UNLOAD_SEC` | Default idle unload timeout in seconds (default 120) |
| `TYPE_HOTKEY` | Default hotkey (default `Ctrl+Alt+Space`) |
| `TYPE_UPDATE_URL` | URL used by the update checker (defaults to the GigaType releases API) |
| `TYPE_LLM_ENABLED` | `1` to start engine with local LLM enabled |
| `TYPE_LLM_MODEL` | `giga600m` or `giga3b` |
| `TYPE_EMBEDDING_DIR` | Folder with local MiniLM `model.onnx` and `tokenizer.json` for semantic search |
| `NODE_EXE` | Path to the Node.js executable |

All other settings are stored locally in `%APPDATA%\TypeMini\settings.json`.

## Running

```powershell
python mini_ui.py
```

On first launch, the default dictation hotkey is `Ctrl+Alt+Space`. A single press starts recording; a second press stops it and transcribes the audio. The recognized text is shown in the window and, if enabled, pasted into the active window.

## Privacy and local data

- Local recognition and local LLM processing do not send audio or text to the network.
- Cloud transcription is opt-in and sends audio only to the endpoint configured by the user.
- API keys, settings, history, custom words, notes, and audio are stored locally under `%APPDATA%\TypeMini`.
- No user data, API keys, models, or binaries are committed to this repository.

## Development and commits

- Commit messages use Conventional Commits in English, for example:
  - `feat: add English localization`
  - `fix: handle missing model archive`
  - `docs: add English project documentation`
- Keep user data, downloaded models, and original binaries out of commits.
- UI strings for both Russian and English live in `i18n.py`; tooltips live in `ui_tooltip.py`.

## Contributing

Contributions are welcome. Please read [CONTRIBUTING.md](CONTRIBUTING.md), follow the [Code of Conduct](CODE_OF_CONDUCT.md), and use the issue and pull request templates.

- Security reports: follow [SECURITY.md](SECURITY.md) — do not open a public issue.
- Support and troubleshooting: see [SUPPORT.md](SUPPORT.md).
- Release history: see [CHANGELOG.md](CHANGELOG.md).

## License

TypeMini source code is released under the MIT License. See [LICENSE](LICENSE) and [NOTICE.md](NOTICE.md) for attribution and third-party component notes.

## Disclaimer

This is an independent, unofficial project. Names such as Type, GigaType, GigaAM, Sber, and OpenWhispr belong to their respective owners. No warranty is provided; use at your own risk.
