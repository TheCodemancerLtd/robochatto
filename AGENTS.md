# AGENTS.md

Instructions for AI coding agents working in this repository. Follows the
[AGENTS.md](https://agents.md) convention: any agent (Claude, Codex, Cursor,
Aider, etc.) should read this file first.

## Project

**RoboChatto** — a command bot for [Chatto](https://chatto.chat) webchat,
powered by the sibling library [chattolib](https://git.f3l1x.it/TheCodemancer/chattolib).
Single-file async Python bot (`bot.py`) plus a SQLite state DB.

- Language: Python ≥ 3.11 (local dev on 3.14, container on 3.13 — see Gotchas)
- Entry point: `bot.py`
- Package metadata: `pyproject.toml` (`version`, `dependencies`)
- Runtime deps: `chattolib[realtime]`, `httpx`
- Datastore: SQLite at `robochatto.db` (local) — container uses its own DB
- Config: `robochatto.env` (secrets; gitignored)

## Layout

| Path | Purpose |
|------|---------|
| `bot.py` | The entire bot: command dispatch, realtime loop, admin ops, DB |
| `pyproject.toml` | Package metadata + dep pin for chattolib |
| `requirements.txt` | Duplicate dep pin for Docker install |
| `Dockerfile`, `docker-compose.yaml` | Container build + deploy |
| `robochatto.env` | Local env vars (BOT credentials, Ollama URL, etc.) |
| `robochatto.service` | systemd unit for host deploy |
| `agents/` | Agent-facing workflow docs and cross-session memory (see [Skills](#skills), [Memory](#memory)) |

Sibling repo (read-only from here): `/home/f3l1x/source/repos/chattolib`.

## Commands

Local smoke run (foregrounded logs):
```bash
set -a && source ./robochatto.env && set +a && .venv/bin/python bot.py 2>&1
```

Install / update deps into local venv:
```bash
.venv/bin/pip install -e '.[dev]'
.venv/bin/pip install -e '/home/f3l1x/source/repos/chattolib[realtime]'
```

Tests / lint (when present):
```bash
.venv/bin/pytest
.venv/bin/ruff check .
```

Container build (run on the deploy host with sudo — local rootless docker
is unreliable here):
```bash
sudo docker build --no-cache -t git.f3l1x.it/thecodemancer/robochatto:<VERSION> .
sudo docker push git.f3l1x.it/thecodemancer/robochatto:<VERSION>
```

## Git remotes

Two remotes; both must receive every push:

- `origin` → GitHub (TheCodemancerLtd)
- `f3l1x`  → Forgejo at `git.f3l1x.it/TheCodemancer`

```bash
git push origin main && git push f3l1x main
```

## Task tracking

This project uses **[beans](https://github.com/hmans/beans)** (CLI at
`/home/f3l1x/go/bin/beans`) for issue tracking. **Do not** use an agent's
built-in TODO/task tooling — use beans instead so tracking is portable
across agents and sessions.

- Config: `.beans.yml` (gitignored); bean files under `.beans/` (gitignored)
- Full agent usage guide: `beans prime`
- Common commands:
  ```bash
  beans list --json --ready
  beans create "Title" -t task -s in-progress
  beans update <id> -s completed
  ```
- When committing code changes, include the matching bean file(s) in the
  same commit.

## Skills

Longer, procedure-heavy workflows live under `agents/`:

- [`agents/upgrade-chattolib.md`](agents/upgrade-chattolib.md) — bump the
  chattolib dep, audit the API surface, smoke-test, and (optionally) rebuild
  the image. Invoke this whenever the user says chattolib has been
  updated/bumped/upgraded.

## Memory

Cross-session context (feedback rules, project decisions, external-system
references) lives under [`agents/memory/`](agents/memory/README.md) as
plain markdown, one entry per file. Read the index there before starting
non-trivial work; add new entries when you learn something durable that
isn't already derivable from the code or git history.

## Gotchas

- **Python 3.13 vs 3.14 annotation semantics.** Local venv is 3.14 (PEP 649
  lazy annotations); container is 3.13 (eager). `bot.py` uses forward
  references (e.g. `init_db() -> ThreadSafeDB` where the class is defined
  later), so `from __future__ import annotations` at the top of `bot.py` is
  **required**. Removing it passes locally but crashes the container on
  import with `NameError: name 'ThreadSafeDB' is not defined`.

- **Realtime events: the Bot framework hands you a hydrated `BotMessageEvent`.**
  Since chattolib 0.5, `bot.on("message", ...)` gets a `BotMessageEvent` whose
  `.message` is a full `Message` (body, id, room_id, actor_id, ...), so read
  those straight off the event. The event does *not* carry the actor's
  **login** — only the actor's `id` — so resolve it with
  `client.get_room_member(room_id, user_id)` (the old
  `client.get_user(user_id=...)` was removed in 0.5). Cache the id→login
  mapping; don't re-fetch on every event.

- **Presence has no explicit OFFLINE.** chattolib's `update_presence`
  rejects `OFFLINE`; the bot just stops refreshing and the server times
  out. Expect the bot to linger in the online list briefly after shutdown.

- **Local DB ≠ production DB.** `robochatto.db` in this directory is
  local-only. The deployed bot uses a DB inside its container; local
  mutations never propagate. Use in-band admin commands (`/rc:grant`,
  `/rc:revoke`, `/rc:tiers` in DM) to touch production state.

- **Only one bot can hold the RoboChatto session cleanly.** Before running
  the local bot for a smoke test, confirm the standalone deploy is
  stopped.
