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
```

If Type is not installed in a standard location, set `GIGATYPE_ADDON` before running the shell:

```powershell
$env:GIGATYPE_ADDON = "C:\Program Files\Type\resources\bin\gigatype_runtime.node"
python mini_ui.py
```

Run from source for development:

```powershell
python D:\Projects\type-mini\mini_ui.py
```

## Project layout

| File | Purpose |
|---|---|
| `mini_ui.py` | Main Tkinter UI and application logic |
| `engine.cjs` | Node sidecar around `gigatype_runtime.node` |
| `i18n.py` | Russian/English UI string translations |
| `ui_tooltip.py` | Tooltip texts and tooltip widget |
| `win_utils.py` | Win32 helpers: microphone, hotkey hook, tray, autostart |
| `wasapi_audio.py` | System audio (WASAPI loopback) capture and mixing |
| `model_manager.py` | Model layout, auto-download, checksum verification |
| `open_asr.py` | Open GigaAM v4 ONNX provider: Hugging Face download, features, decoding |
| `history_store.py` | History, notes, audio file helpers |
| `semantic_search.py` | Local semantic search on MiniLM embeddings |
| `calendar_store.py` | Local `.ics` calendar parser |
| `vocab_store.py` | Custom words and replacements |
| `tests/` | Automated tests (`pytest` + `.coveragerc`, Node `engine.test.cjs`) |

## Checks before submitting a pull request

Run these locally:

```powershell
python -m compileall -q .
pytest --cov=. --cov-report=term-missing --cov-fail-under=80 --timeout=120
node --check engine.cjs
node --test tests/engine.test.cjs
```

Install test dependencies first with `pip install -r requirements-dev.txt`.
If Node.js is not installed, skip the Node checks and mention it in the PR.

Also verify:

- [ ] UI strings changed in both Russian and English in `i18n.py` where applicable
- [ ] New tooltips are added in `ui_tooltip.py`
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
