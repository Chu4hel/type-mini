# Contributing to TypeMini

Thank you for your interest in contributing to TypeMini.

TypeMini is an unofficial, lightweight shell for the local GigaType/GigaAM runtime installed with the original Type application. It does **not** include original Type binaries or model weights.

## Code of Conduct

By participating, you agree to follow our [Code of Conduct](CODE_OF_CONDUCT.md).

## Security

Please do **not** report security vulnerabilities in public issues. Follow [SECURITY.md](SECURITY.md) instead.

## Ways to contribute

- Report bugs and reproduction steps
- Suggest features and usability improvements
- Improve English or Russian localization
- Fix bugs or improve Windows audio/model handling
- Improve documentation, examples, and issue templates

## Development setup

Requirements:

- Windows 10/11 x64
- Python 3.10+ (tested with Python 3.13)
- Node.js 22+
- Installed original Type application (for `gigatype_runtime.node` and bundled model files), or a path to a compatible runtime

```powershell
git clone https://github.com/Chu4hel/type-mini.git
cd type-mini
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
pip install --no-deps -e .
```

If Type is not installed in a standard location, set `GIGATYPE_ADDON` before running the shell:

```powershell
$env:GIGATYPE_ADDON = "C:\Program Files\Type\resources\bin\gigatype_runtime.node"
python -m typemini
```

Run from source for development (editable install from the previous step):

```powershell
python -m typemini
```

Without installation, run the module from the source tree:

```powershell
$env:PYTHONPATH = "src"
python -m typemini
```

## Project layout

| Path | Purpose |
|---|---|
| `src/typemini/__main__.py` | Entry point for `python -m typemini` |
| `src/typemini/mini_ui.py` | Composition root: `MiniTypeUI` (feature mixins) and `main()` |
| `src/typemini/app_config.py` | Paths, environment defaults and application constants |
| `src/typemini/core/i18n.py` | Russian/English UI string translations |
| `src/typemini/core/settings_store.py` | `settings.json` load/save helpers |
| `src/typemini/core/dialogs.py` | Localized Tk dialog wrappers |
| `src/typemini/core/system_info.py` | Process private-memory helper |
| `src/typemini/storage/history_store.py` | History, notes, audio file helpers |
| `src/typemini/storage/calendar_store.py` | Local `.ics` calendar parser |
| `src/typemini/storage/vocab_store.py` | Custom words and replacements |
| `src/typemini/speech/open_asr.py` | Open GigaAM v4 ONNX provider: Hugging Face download, features, decoding |
| `src/typemini/speech/model_manager.py` | Model layout, auto-download, checksum verification, transfer to another folder |
| `src/typemini/speech/semantic_search.py` | Local semantic search on MiniLM embeddings |
| `src/typemini/audio/wasapi_audio.py` | System audio (WASAPI loopback) capture and mixing |
| `src/typemini/platform_win/win_utils.py` | Win32 helpers: microphone, hotkey hook, tray, autostart |
| `src/typemini/platform_win/hotkeys.py` | Hotkey string parser |
| `src/typemini/engine/engine.cjs` | Node sidecar around `gigatype_runtime.node` |
| `src/typemini/ui/app_state.py` | Initial application state loaded from settings |
| `src/typemini/ui/main_window.py` | Main window widget construction and startup |
| `src/typemini/ui/ui_tooltip.py` | Tooltip texts and tooltip widget |
| `src/typemini/ui/updates.py` | Update check and seen-version tracking |
| `src/typemini/ui/mixins/settings.py` | Settings actions, devices, hotkey, autostart, engine selection |
| `src/typemini/ui/mixins/models.py` | Models dialog, downloads, model folder change and transfer |
| `src/typemini/ui/mixins/engine_worker.py` | Background worker and engine process lifecycle |
| `src/typemini/ui/mixins/engine_events.py` | Worker event handlers (transcription, LLM, engine, downloads) |
| `src/typemini/ui/mixins/transcription.py` | Recognition dispatch, cloud API, OpenAI-compatible LLM post-processing |
| `src/typemini/ui/mixins/recording.py` | Audio capture, recording and meeting modes, paste queue |
| `src/typemini/ui/mixins/text_actions.py` | WAV selection, clipboard copy, text export, audio cleanup |
| `src/typemini/ui/mixins/history.py` | History window and history operations |
| `src/typemini/ui/mixins/calendar.py` | Local `.ics` calendar window and meeting start |
| `src/typemini/ui/mixins/vocab.py` | Custom dictionary and replacements window |
| `src/typemini/ui/mixins/lifecycle.py` | Event loop dispatch, tray, exit, memory indicator |
| `src/typemini/ui/mixins/language.py` | UI language switching, widget translation, tooltips |
| `tests/` | Automated tests (`pytest` + `.coveragerc`, Node `engine.test.cjs`) |
| `pyproject.toml` | Package metadata, `typemini` console script and `src` layout discovery |

Modules that previously lived at the package root keep thin compatibility shims
(`sys.modules` aliases) at their old paths, so existing imports such as
`from typemini import i18n` or `from typemini import win_utils` still resolve to
the relocated modules.

## Checks before submitting a pull request

Run these locally:

```powershell
python -m compileall -q src tests
pytest --cov=src/typemini --cov-report=term-missing --cov-fail-under=80 --timeout=120
node --check src/typemini/engine/engine.cjs
node --test tests/engine.test.cjs
```

Install test dependencies first with `pip install -r requirements-dev.txt` and install the package itself with `pip install --no-deps -e .`.
If Node.js is not installed, skip the Node checks and mention it in the PR.

Also verify:

- [ ] UI strings changed in both Russian and English in `src/typemini/core/i18n.py` where applicable
- [ ] New tooltips are added in `src/typemini/ui/ui_tooltip.py`
- [ ] No original Type binaries, model weights, API keys, user history, settings, or audio are committed
- [ ] Existing functionality still works on the secondary monitor if available
- [ ] Tests/checks above pass

## Commit messages

Use Conventional Commits in English:

- `feat: add English localization`
- `fix: handle missing model archive`
- `docs: add issue templates`
- `refactor: split audio capture helpers`
- `ci: add syntax check workflow`

Keep commits atomic and explain non-obvious behavior in the commit body.

## Pull requests

- Describe the problem and the proposed change.
- Link related issues if any.
- Include steps to test.
- Keep pull requests focused; split unrelated changes into separate PRs.
- Update `README.md` and `CHANGELOG.md` when behavior or user-facing features change.

## Licensing and third-party components

By contributing, you agree that your contributions are licensed under the MIT License (see `LICENSE`).

Do not add:

- `Type.exe`, `app.asar`, `gigatype_runtime.node`
- `giga600m` / `giga3b` model archives or `gigatype-model` contents
- API keys, personal history, `%APPDATA%\TypeMini` data

Those components remain under their own licenses and must be obtained separately by users.
