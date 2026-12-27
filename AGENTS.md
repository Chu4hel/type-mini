# AGENTS.md

Project-local rules for agents working in this repository (TypeMini).

## Language of project rules

- Write every project rule in English: `AGENTS.md` and any other agent instruction file in this repository, now and in the future.
- The language of the rules is fixed to English regardless of the language the user writes in. It does not set the language of the conversation or of user-facing output.

## Docstrings and comments

- Write every docstring and code comment in English, even when the conversation with the user is in Russian or another language.
- Write docstrings in Google style: a one-line summary first, then `Args:`, `Returns:`, and `Raises:` sections as applicable. Omit a section when there is nothing to document. Do not use reStructuredText or NumPy style.

## Commit messages

- Write the entire commit message — subject and body — in English, even when the conversation with the user is in Russian or another language.
- Use Conventional Commits with English type tags: `feat:`, `fix:`, `docs:`, `refactor:`, `test:`, `chore:`, `ci:`.
- Write the subject line in the imperative mood, without a trailing period.
- For non-trivial changes, add a body explaining what changed and why.
- Split work into logical, atomic commits.
- Examples:
  - `feat: add English localization`
  - `fix: handle missing model archive`
  - `refactor: split audio capture helpers`
