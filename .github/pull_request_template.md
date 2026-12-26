## Summary

<!-- What changed and why? -->

## Related issue

<!-- Fixes #... / Relates to #... -->

## Type of change

- [ ] Bug fix
- [ ] New feature
- [ ] Refactor / maintenance
- [ ] Documentation
- [ ] Localization
- [ ] CI / repository tooling

## How has this been tested?

<!-- Commands run and manual checks performed. Mention if a check was skipped and why. -->

## Checklist

- [ ] I ran `python -m compileall -q src tests`
- [ ] I ran `pytest --cov=src/typemini --cov-report=term-missing --cov-fail-under=80 --timeout=120`
- [ ] I ran `node --check src/typemini/engine/engine.cjs` (or documented why it was skipped)
- [ ] UI strings are updated in both Russian and English in `src/typemini/core/i18n.py` where applicable
- [ ] New tooltips are added in `src/typemini/ui/ui_tooltip.py` where applicable
- [ ] I did not commit original Type binaries, model weights, API keys, user history, audio, or settings
- [ ] Behavior changes are reflected in `README.md` / `CHANGELOG.md` where appropriate
- [ ] Commits use Conventional Commits in English and are focused on one logical change

## Additional context

<!-- Screenshots, logs with secrets removed, design notes, or follow-up work. -->
