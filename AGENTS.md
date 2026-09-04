# AGENTS.md

## Cursor Cloud specific instructions

Story Atom v1.5 is a single Python product (package `storyatom/`): a CLI-first LLM
orchestration pipeline plus a small optional FastAPI web service. There is no database
server, cache, or broker — state lives in per-project SQLite at `sandboxes/<project>/store.db`,
created on demand.

### Environment / dependencies
- Python 3.12. Dependencies are installed into a `.venv` from `requirements.txt` by the
  update script, so always run commands via the venv: `source .venv/bin/activate` (or prefix
  with `.venv/bin/`).
- System dependency: `python3.12-venv` is required for `python3 -m venv` and is installed at
  the OS level (via `apt`). It is not part of the update script; it lives in the base
  image/snapshot. If `python3 -m venv .venv` ever fails with an `ensurepip` error, run
  `sudo apt-get install -y python3.12-venv`.
- `.env` is git-ignored. `storyatom/config.py` reads configuration from `os.environ` (and also
  loads `.env`), so injected Cloud secrets are picked up automatically — no `.env` edit needed.

### Secrets (only needed for the LLM pipeline, not for tests or the web service)
- `OPENAI_API` (or `OPENAI_API_KEY`) — optional wave 0.5 `expand_prompt_agent`
  (`OPENAI_MODEL=gpt-5.6-sol`, reasoning effort high). The tier gets one continuous
  attempt (`OPENAI_REQUEST_TIMEOUT_SECONDS`, default 540) and then falls back to a
  recorded `grok-4.6` call at the same effort; see `storyatom/llm/client.py::chat_json_sol_tier`.
- `XAI_API_KEY` — xAI/Grok waves (1, 2, 2.5, 3, 3.5, 4, 7).
- `DEEPSEEK_API` — DeepSeek waves (3.2, 5, 6).
- A missing key stops `run` before the first call, naming the variable. Optional overrides:
  `XAI_MODEL`, `DEEPSEEK_MODEL`, `XAI_BASE_URL`, `DEEPSEEK_BASE_URL`.

### Lint / test / build / run
- Lint: there is no configured linter (no `pyproject.toml`/`setup.cfg`; `ruff`/`mypy` are not
  installed). Do not assume a lint step exists.
- Test: `python -m unittest discover -s tests`. Hermetic — no network or API keys (providers
  are mocked). NOTE: a large number of tests currently fail on both `main` and feature branches
  (~80 failures + ~12 errors of ~1490); these are pre-existing assertions on drifted prompt
  text/content, not environment problems. Treat the suite as a WIP baseline, not green.
- Build: none — pure Python, no build/compile step.
- Run (CLI): `python -m storyatom intake samples/short_story.txt --name blue-door` (wave 0,
  mechanical, no keys) then `python -m storyatom run --project <id>` (needs keys). Other
  verbs: `status`, `usage`, `map`, `package`, `gate`, `ask`, `apply`.
- Run (web): `python -m storyatom serve` → http://localhost:8787 (host/port via
  `STORYATOM_HOST`/`STORYATOM_PORT`). Endpoints include `GET /health`, `GET /v1/projects`,
  `POST /v1/projects` (multipart). The web UI runs the same pipeline function as the CLI.

### Non-obvious gotchas
- CLI commands can block waiting on stdin/TTY in some shells. When running non-interactively,
  redirect stdin: append `</dev/null` to `python -m storyatom ...` invocations.
- Creating a project via the web UI / `POST /v1/projects` runs intake synchronously (succeeds
  without keys) and then runs the LLM waves as a background task; without keys that background
  job fails and the project `status` becomes `failed` even though intake itself succeeded.
