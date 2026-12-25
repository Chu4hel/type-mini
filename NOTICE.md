# NOTICE

TypeMini is an independent, unofficial lightweight shell inspired by the local
dictation workflow of OpenWhispr / GigaType (Type).

## Attribution

- Original Type / GigaType application and its `package.json` identify the
  project as `open-whispr` / GigaType and declare the MIT license. Its source
  repository was previously referenced as `https://github.com/mishanaer/GigaType2`
  in the packaged metadata.
- TypeMini implements its own Python/Tkinter shell and Node sidecar. It uses the
  native `gigatype_runtime.node` interface and protocol concepts from the
  original application.

## Open models

- **GigaAM v4** (speech recognition, Russian and English) by Salute Developers —
  MIT License: https://github.com/salute-developers/GigaAM and
  https://huggingface.co/ai-sage/GigaAM-v4
- **GigaEdge-Models**, part `asr` — the official ONNX build of GigaAM v4 e2e
  RNN-T, MIT License: https://huggingface.co/ai-sage/GigaEdge-Models
- The feature extraction parameters (log-mel filterbank, framing) and greedy
  RNN-T decoding follow the reference GigaEdge SDK implementation
  (https://github.com/salute-developers/giga-edge-sdk, MIT License).

TypeMini downloads these model files from Hugging Face into the user's model
folder on demand; they are not included in this repository.

- **GigaChat 3 Lightning** (optional LLM for post-processing through an
  OpenAI-compatible server), MIT License: https://huggingface.co/ai-sage/GigaChat3-10B-A1.8B-GGUF

## Components not included in this repository

The following components are **not** part of this repository and remain under
their respective licenses or terms:

- GigaType/GigaEdit model archives (`giga600m`, `giga3b`, `model.tar`)
- `gigatype_runtime.node`, `core.tar`, `asr`, `llm_passthrough`, and other
  binaries from the installed Type application
- Third-party Python packages such as `numpy`, `onnxruntime`, and `tokenizers`
- Optional local MiniLM embedding model (`all-MiniLM-L6-v2`)

Users must obtain and use those components in compliance with their own
licenses. This project does not grant any rights to original Type/GigaType/
GigaAM/Sber/OpenWhispr names, logos, models, or binaries.

## Trademarks

Type, GigaType, GigaAM, Sber, OpenWhispr, and other names are trademarks or
service marks of their respective owners. TypeMini is not affiliated with or
endorsed by them.
