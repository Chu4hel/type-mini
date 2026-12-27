# TypeMini

**TypeMini** is a lightweight, unofficial desktop shell for local dictation and meeting notes built around the open **GigaAM v4** speech recognition models and the GigaType/GigaEdit engine installed with the original **Type** application.

It is a separate project and is **not affiliated with, endorsed by, or distributed by** the authors of Type, GigaType, GigaAM, Sber, or OpenWhispr.

> **No original binaries or model weights are included in this repository.**  
> TypeMini can use either the original Type application's `gigatype_runtime.node` (if installed) or the open, MIT-licensed GigaAM v4 ONNX model downloaded from Hugging Face into the user's model folder. Model weights remain subject to their own licenses and terms.

## Features

- Local speech recognition with a choice of providers:
  - **Open GigaAM-v4** — MIT-licensed ONNX build of GigaAM v4 e2e RNN-T published by the GigaAM authors in `ai-sage/GigaEdge-Models` on Hugging Face (~237 MB, runs with `onnxruntime`, no Type installation required)
  - **Installed Type** — the native `gigatype_runtime.node` and bundled GigaAM model from the original Type application
- First-run dialog to pick the recognition engine; can be changed later in settings
- Local GigaEdit LLM post-processing (Type engine), with a choice between:
  - **Light** — `giga600m` (`llm_small`), faster
  - **Accurate** — `giga3b`, more accurate but requires a ~1.9 GB download
- Optional text post-processing through any OpenAI-compatible server (for example Ollama or `llama.cpp` with GigaChat 3 Lightning)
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
- Node.js 22+ (tested with Node 22.17) — needed only for the installed-Type engine and GigaEdit LLM
- One of:
  - the open GigaAM-v4 ONNX model downloaded from Hugging Face (~237 MB, MIT), or
  - the installed original Type application providing `resources/bin/gigatype_runtime.node` and the bundled `resources/gigatype-model` layout
- Python packages:
  - `numpy` — required for WASAPI/system audio capture, open GigaAM-v4 features and semantic search
  - `onnxruntime` — required for the open GigaAM-v4 provider and local semantic search
  - `tokenizers` — required only for local semantic search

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
| `TYPEMINI_UPDATE_URL` | URL used by the update checker (defaults to the TypeMini releases API, `Chu4hel/type-mini`); `TYPE_UPDATE_URL` is kept as a fallback alias |
| `TYPE_LLM_ENABLED` | `1` to start engine with local LLM enabled |
| `TYPE_LLM_MODEL` | `giga600m` or `giga3b` |
| `TYPE_EMBEDDING_DIR` | Folder with local MiniLM `model.onnx` and `tokenizer.json` for semantic search |
| `NODE_EXE` | Path to the Node.js executable |

All other settings are stored locally in `%APPDATA%\TypeMini\settings.json`. Relevant recognition keys:

| Setting | Purpose |
|---|---|
| `asr_provider` | `open` — open GigaAM-v4 ONNX model; `type` — installed Type engine |
| `open_model_dir` | Folder for the open GigaAM-v4 model (`%APPDATA%\TypeMini\models\gigaam-v4` by default) |
| `open_llm_url` | OpenAI-compatible server base URL for open-mode LLM post-processing |
| `open_llm_model` | Model name on that server (empty = LLM post-processing disabled) |

### Open GigaAM-v4 model

The open provider downloads the MIT-licensed ONNX model files (`model.onnx`,
`model.weights`, `vocab.txt`, `config.yaml`) from
[`ai-sage/GigaEdge-Models`](https://huggingface.co/ai-sage/GigaEdge-Models)
(Hugging Face) with resume and SHA-256 verification. Recognition runs on
`onnxruntime` only; no Type binary is required. Long recordings are split into
15–20 s chunks at pauses before recognition.

The optional open-mode LLM post-processing expects an OpenAI-compatible
`/chat/completions` endpoint, for example Ollama or `llama.cpp` serving
[`ai-sage/GigaChat3-10B-A1.8B-GGUF`](https://huggingface.co/ai-sage/GigaChat3-10B-A1.8B-GGUF)
(MIT).

## Running

Install the package once in editable mode (this also adds the `typemini` console command), then start it:

```powershell
pip install -e .
typemini
```

Alternatively run the package as a module without the console script:

```powershell
python -m typemini
```

Or run directly from the source tree without installation:

```powershell
$env:PYTHONPATH = "src"
python -m typemini
```

On first launch, choose the recognition engine: the installed Type engine (if
Type is present) or the open GigaAM-v4 model. With auto-download enabled, the
open model is downloaded in the background when selected.

The default dictation hotkey is `Ctrl+Alt+Space`. A single press starts recording; a second press stops it and transcribes the audio. The recognized text is shown in the window and, if enabled, pasted into the active window.

## Privacy and local data

- Local recognition (open GigaAM-v4 or installed Type) and local LLM processing do not send audio or text to the network.
- Downloading the open GigaAM-v4 model is a one-time request to Hugging Face; recognition itself stays offline.
- Cloud transcription and the optional OpenAI-compatible LLM server are opt-in and send data only to the endpoint configured by the user.
- API keys, settings, history, custom words, notes, and audio are stored locally under `%APPDATA%\TypeMini`.
- No user data, API keys, models, or binaries are committed to this repository.

## Third-party models

- [GigaAM v4](https://huggingface.co/ai-sage/GigaAM-v4) — speech recognition model by Salute Developers, MIT License ([source](https://github.com/salute-developers/GigaAM)).
- [GigaEdge-Models](https://huggingface.co/ai-sage/GigaEdge-Models) — official ONNX build of GigaAM v4 e2e RNN-T, MIT License. Downloaded separately, not bundled.
- [GigaChat 3 Lightning GGUF](https://huggingface.co/ai-sage/GigaChat3-10B-A1.8B-GGUF) — optional LLM for post-processing via an OpenAI-compatible server, MIT License.

## Development and commits

- Commit messages use Conventional Commits in English, for example:
  - `feat: add English localization`
  - `fix: handle missing model archive`
  - `docs: add English project documentation`
- Keep user data, downloaded models, and original binaries out of commits.
- UI strings for both Russian and English live in `src/typemini/core/i18n.py`; tooltips live in `src/typemini/ui/ui_tooltip.py`.
- `src/typemini/mini_ui.py` is a thin composition root: `MiniTypeUI` combines small mixin modules under `src/typemini/ui/mixins/` by responsibility (settings, models, engine worker/events, transcription, recording, history, calendar, vocabulary, lifecycle, UI language), while helpers live in `core/` (i18n, settings, dialogs, system info), `storage/` (history, vocabulary, calendar), `speech/` (ASR, models, semantic search), `audio/`, `platform_win/` and `ui/`. See the project layout table in [CONTRIBUTING.md](CONTRIBUTING.md).

## Testing

Automated tests cover the helper modules, the open GigaAM-v4 provider (with a
mocked ONNX session and a local HTTP server), the Tkinter shell (with an
isolated `APPDATA` and mocked tray/hotkeys/dialogs), and the Node sidecar
helpers:

```powershell
pip install -r requirements-dev.txt
pytest --cov=src/typemini --cov-report=term-missing --cov-fail-under=80 --timeout=120
node --check src/typemini/engine/engine.cjs
node --test tests/engine.test.cjs
```

- Tests use an isolated temporary `APPDATA`; real settings, history, audio and
  downloaded models are not touched.
- No network access is required: downloads are verified against local HTTP
  test servers.
- CI runs the same checks on `windows-latest` and enforces a minimum of **80%**
  Python line coverage (`.coveragerc`).

## Contributing

Contributions are welcome. Please read [CONTRIBUTING.md](CONTRIBUTING.md), follow the [Code of Conduct](CODE_OF_CONDUCT.md), and use the issue and pull request templates.

- Security reports: follow [SECURITY.md](SECURITY.md) — do not open a public issue.
- Support and troubleshooting: see [SUPPORT.md](SUPPORT.md).
- Release history: see [CHANGELOG.md](CHANGELOG.md).

## License

TypeMini source code is released under the MIT License. See [LICENSE](LICENSE) and [NOTICE.md](NOTICE.md) for attribution and third-party component notes.

## Disclaimer

This is an independent, unofficial project. Names such as Type, GigaType, GigaAM, Sber, and OpenWhispr belong to their respective owners. No warranty is provided; use at your own risk.
