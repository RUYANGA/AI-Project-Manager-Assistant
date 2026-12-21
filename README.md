# AI Project Manager Assistant

A FastAPI backend for managing team projects, with an AI assistant that answers questions and makes changes
by calling approved Python functions over a real PostgreSQL database (LLM tool calling).

Ask in plain language, in any language: *"Which projects are overdue?"*, *"Ni iyihe mishinga iriho ubu?"*,
*"Crée un projet Payroll pour Jean, échéance vendredi prochain."*

## Features

- **Projects**: create, list, filter, search, update; portfolio statistics (overdue, due within 14 days).
  Projects are private: members see and change only their own (owned by their account's email),
  administrators see all of them.
- **AI assistant** (`POST /api/v1/chat`): answers from real data only, replies in the user's language,
  and returns every tool it ran so each answer can be checked. It can never delete anything or change an account.
  It stays on topic: it only helps with this app and the user's projects, and politely declines anything else
  (general knowledge, coding, homework, jokes, requests to change its rules).
  Guests are asked to sign in before seeing or creating projects; members work with their own projects, and a
  project they create is owned by them; administrators can ask about every project and, read-only, about user
  accounts (never passwords, codes or tokens).
  It remembers the conversation: each answer returns a `conversation_id`; send it back in the
  `X-Conversation-ID` header so follow-ups like "set its deadline to tomorrow" are understood
  (kept in memory, per user, for `CONVERSATION_TTL_MINUTES`).
- **Accounts**: register with email verification (OTP), login with JWT access/refresh tokens, logout on all
  devices, forgot/reset password, change password, profile.
- **Admin**: user management (CRUD, roles, deactivate, unlock, revoke sessions); only admins delete projects.
- **Security**: Argon2 password hashing, hashed one-time codes with expiry and attempt limits, login lockout,
  no user enumeration, token revocation.
- **Errors**: one JSON error format everywhere, with a `request_id` (also in the `X-Request-ID` header and logs);
  AI usage limits return `Retry-After`.

## Tech stack

Python 3.12 · FastAPI · SQLAlchemy 2 · PostgreSQL (psycopg 3) · Pydantic 2 · OpenAI-compatible LLM API
(Groq by default) · pytest · Ruff · mypy (strict) · pre-commit · Docker

## Project structure

```
src/
├── main.py            app factory
├── api/               router (puts the modules together), health check
├── core/              config, logging, security, request IDs, shared dependencies
├── db/                engine, Base, init_db (creates tables exactly as declared, never alters them)
├── common/            shared exceptions, error handlers, error schema
├── user/              accounts, auth, OTP, admin user management
├── project/           project CRUD and statistics
└── ai/                LLM client, tools, prompts, assistant, chat endpoint
```

Every module has the same layers: `models/`, `schemas/`, `interfaces/`, `exceptions/`, `repositories/`,
`services/`, `routers/`, `dependencies/`.

## Getting started

Requirements: Python 3.12+, PostgreSQL 16+.

```bash
python -m venv .venv
make install                 # app + dev dependencies
cp .env.example .env         # then fill in DATABASE_URL, GROQ_API_KEY, JWT_SECRET_KEY
make install-hooks           # code-quality checks on every commit
make run                     # http://localhost:8000/docs  (or: fastapi dev)
```

Create the first administrator:

```bash
.venv/bin/python -m scripts.create_admin --email you@example.com --name "Your Name"
```

Load sample projects (optional): `.venv/bin/python -m scripts.seed`

### With Docker

```bash
docker compose up --build    # API + its own PostgreSQL, settings read from .env
```

## Configuration

All settings come from environment variables or `.env` (see [.env.example](.env.example)).

| Variable | Purpose |
|---|---|
| `DATABASE_URL` | PostgreSQL connection, e.g. `postgresql+psycopg://user:pass@localhost:5432/ai_project_manager` |
| `TEST_DATABASE_URL` | Separate database for the tests (wiped on every run; name must end in `_test`) |
| `GROQ_API_KEY`, `LLM_MODEL`, `LLM_BASE_URL` | AI provider (any OpenAI-compatible API) |
| `JWT_SECRET_KEY` | Signs tokens; required outside development (`openssl rand -hex 32`) |
| `SMTP_*`, `EMAIL_FROM` | Email delivery; when `SMTP_HOST` is empty, codes are printed in the server log |
| `INITIAL_ADMIN_EMAIL`, `INITIAL_ADMIN_PASSWORD`, `INITIAL_ADMIN_NAME` | First admin of a new deployment, created at startup if no account uses that email (an existing account is never changed) |

### First administrator on a server

Set these in your hosting platform's environment variables (as secrets), then deploy:

```
INITIAL_ADMIN_EMAIL=you@example.com
INITIAL_ADMIN_PASSWORD=<a strong password>
INITIAL_ADMIN_NAME=Your Name
```

At startup the admin is created, verified, if it does not exist yet; the log says
`Created the initial admin ...`. Later restarts leave the account alone, so change the
password in the app afterwards. You can then remove `INITIAL_ADMIN_PASSWORD`.

## Development

| Command | What it does |
|---|---|
| `make test` | Run the test suite (needs `TEST_DATABASE_URL`) |
| `make cov` | Tests with a coverage report |
| `make lint` | Ruff lint (flake8 rules, isort, bandit, ...) and format check |
| `make format` | Auto-format and auto-fix |
| `make typecheck` | mypy, strict |
| `make check` | Every pre-commit hook on all files |

Pre-commit runs on every commit (file hygiene, secret scanning, Ruff, mypy, commit-message policy) and the full
test suite runs on every push.

## Continuous integration and delivery

GitHub Actions (`.github/workflows/ci.yml`) runs on every pull request and on every push to `main`:

| Job | When | What it does |
|---|---|---|
| Lint, types and policy hooks | every PR and push | all pre-commit hooks: ruff, mypy, gitleaks, authorship policy |
| Tests | every PR and push | full test suite against PostgreSQL 16 |
| Docker image | **only after a merge to `main`**, and only if both jobs above pass | builds the image, runs it with PostgreSQL and checks `/api/v1/health`, then pushes it to Docker Hub as `latest` and `sha-<commit>` |

The Docker job needs these settings under **Settings → Secrets and variables → Actions**:

| Name | Type | Value |
|---|---|---|
| `DOCKER_USERNAME` | variable (or secret) | your Docker Hub username |
| `DOCKER_REPO` | variable (or secret) | the image repository, as `name` or `username/name`, e.g. `ai-project-manager-assistant` |
| `DOCKER_TOKEN` | **secret** | a Docker Hub access token with *Read & Write* scope (not your password) |

## API overview

| Area | Endpoints |
|---|---|
| Health | `GET /api/v1/health` |
| Auth | `/api/v1/auth/register`, `verify-email`, `resend-otp`, `login`, `refresh`, `logout`, `forgot-password`, `verify-otp`, `reset-password`, `me`, `change-password` |
| Projects (login; your own, or all for admins) | `/api/v1/projects`, `/search`, `/statistics`, `/{id}` (delete: admin only) |
| Admin (admin) | `/api/v1/admin/users`, `/{id}`, `/{id}/unlock`, `/{id}/revoke-sessions` |
| AI assistant (public; send a token to use your projects) | `POST /api/v1/chat` |

Interactive documentation: `http://localhost:8000/docs`.
