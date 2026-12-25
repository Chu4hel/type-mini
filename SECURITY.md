# Security Policy

## Supported versions

Security fixes are provided for the latest release on the `main` branch.

| Version | Supported |
|---|---|
| 0.1.x | Yes |

## Reporting a vulnerability

Please **do not** open a public issue for security problems.

Report a vulnerability privately using GitHub Security Advisories:

https://github.com/Chu4hel/type-mini/security/advisories/new

Include:

- TypeMini version / commit hash
- Windows and Python versions
- Steps to reproduce
- Impact and possible attack scenario
- Any proof-of-concept details, logs, or screenshots (without real secrets)

Please remove API keys, tokens, personal audio, transcripts, and model files from logs before attaching them.

## Scope

In scope:

- Vulnerability in TypeMini source code (for example command or argument injection)
- Local data exposure caused by TypeMini (history, audio, API keys in settings)
- Unsafe handling of model download links, checksums, or files
- Security issues in the update checker that could mislead users into downloading untrusted content

Out of scope:

- Vulnerabilities in the original Type / GigaType / GigaAM runtime, models, or third-party packages; report those to their respective maintainers
- Issues requiring an already compromised local machine
- Missing hardening that does not create a realistic security impact

## Response

This is a community-maintained project. The maintainer will review reports on a best-effort basis and coordinate a fix and disclosure when appropriate.
