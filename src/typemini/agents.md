# TypeMini package

TypeMini is a Windows desktop dictation shell built on Tkinter, with a Python
core under `src/typemini` and a Node.js sidecar in `engine/engine.cjs`.

## Conventions

- Keep docstrings and comments in English (Google style).
- Put UI mixins in `ui/mixins`, storage helpers in `storage`, ASR and model code
  in `speech`, Win32 bindings in `platform_win`, and local data in `%APPDATA%\TypeMini`.
- Use type hints for function parameters and return values.
- Do not commit models, binaries, audio files, or API keys.
- Run `pytest` and `node --test tests/engine.test.cjs` before committing.
