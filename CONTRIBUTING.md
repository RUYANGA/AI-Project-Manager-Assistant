# Contributing

Thanks for helping improve the AI Project Manager Assistant. This guide covers the workflow every change follows.

## Setup

1. Python 3.12 and PostgreSQL 16 are required.
2. Create a virtual environment and install dependencies:

   ```bash
   python3 -m venv .venv
   make install
   make install-hooks
   ```

3. Copy `.env.example` to `.env` and fill in your values. `TEST_DATABASE_URL` must point to a separate database whose name ends in `_test`, because the tests wipe it.

## Workflow

1. Branch from `main` with a descriptive name: `feat/...`, `fix/...`, `docs/...`, `ci/...`, `chore/...`, `refactor/...`.
2. Keep each pull request focused on one change.
3. Write commit messages in the [Conventional Commits](https://www.conventionalcommits.org/) style, for example `feat(project): filter projects by owner`.
4. Run `make check` and `make test` before pushing. The git hooks run them for you; do not skip them with `--no-verify`.
5. Open a pull request and fill in the template. CI must be green before merging.

Branches are protected: they cannot be deleted or force-pushed.

## Project rules

- **Structure.** Code lives in feature modules (`src/user`, `src/project`, `src/ai`), each with `models/`, `schemas/`, `interfaces/`, `exceptions/`, `repositories/`, `services/`, `routers/` and `dependencies/` folders.
- **Errors.** Raise a subclass of `AppError` from `src/common/exceptions`; never return ad-hoc error dictionaries.
- **Database.** The app never alters tables at runtime. Schema changes need an explicit, reviewed migration.
- **AI safety.** The assistant's tools must never create, update or delete users, and must never delete projects. The tool registry enforces this; do not weaken it.
- **Secrets.** Never commit `.env`, API keys, tokens or database dumps. Gitleaks blocks most of them.
- **Authorship.** Commit messages must not contain AI co-author or "generated with" lines; a hook rejects them.
