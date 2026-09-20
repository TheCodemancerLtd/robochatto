# Upgrade RoboChatto to the latest chattolib

**When to use:** the user says chattolib has been updated / bumped / upgraded,
or asks to check whether RoboChatto still works with the latest chattolib.

**What this covers:** the API-audit → dep-pin bump → live smoke test →
commit → optional version bump + image rebuild pipeline.

chattolib is a sibling repo maintained in lockstep with the Chatto server.
Its versioning tracks Chatto (`0.4.x` chattolib ↔ Chatto `0.4.x`).
RoboChatto depends on it via `chattolib[realtime]>=…` in `pyproject.toml`
and `requirements.txt`, and via a git install in the `Dockerfile`.

## Context

- **chattolib repo**: `/home/f3l1x/source/repos/chattolib` (sibling to
  robochatto). Read-only from RoboChatto's perspective.
- **robochatto repo**: current working directory.
- **Local venv**: `.venv/` — Python 3.14 install, used for smoke testing.
- **Bot DB**: `robochatto.db` — the *local* copy. The **deployed** bot uses
  a separate DB inside its container; local mutations never propagate. Use
  in-band admin commands (`/rc:grant`, `/rc:revoke`, `/rc:tiers` in DM) if
  you need to touch production state.
- **Env file**: `robochatto.env` — sourced before running the local bot.
- **Remotes**: `origin` (GitHub, TheCodemancerLtd) and `f3l1x` (Forgejo,
  `git.f3l1x.it/TheCodemancer`). Both should receive every push.

## Steps

1. **Survey the delta.** In the chattolib repo:
   ```bash
   cd /home/f3l1x/source/repos/chattolib
   git log --oneline -10
   grep -E "^version" pyproject.toml
   ```
   Read the commit messages between the last chattolib version we pinned
   and the current tip. Classify each delta as **additive** (new API, no
   breaks), **behavioural** (semantics shift, same signatures), or
   **breaking** (signatures/imports removed or renamed).

2. **Confirm the API surface RoboChatto uses is intact.** Install the new
   chattolib in the local venv and introspect signatures:
   ```bash
   .venv/bin/pip install -e '/home/f3l1x/source/repos/chattolib[realtime]'
   .venv/bin/python -c "
   import bot, inspect
   from chattolib import ChattoClient
   for name in ('login', 'me', 'update_presence', 'get_message', 'get_user',
               'post_message', 'add_reaction', 'remove_reaction', 'get_room'):
       print(f'{name}{inspect.signature(getattr(ChattoClient, name))}')
   from chattolib.realtime import stream_events, RealtimeEvent, ChattoRealtimeCloseError, ChattoRealtimeError
   print('realtime imports OK')
   "
   ```
   If any signature changed shape, port `bot.py` accordingly and re-verify.
   Common shift patterns we've seen:
   - Module rename (e.g. `chattolib.subscriptions` → `chattolib.realtime`).
   - Event model change (invalidation vs. inline; the current model
     hydrates via `client.get_message(...)` and
     `client.get_user(user_id=...)`).
   - Transport rewrite with matching public surface — usually a no-op for
     us but worth confirming.

3. **Update the dep pin.** Bump `chattolib[realtime]>=<new_version>` in
   both `pyproject.toml` and `requirements.txt`. Keep the `[realtime]`
   extra — it pulls the WebSocket dep.

4. **Live smoke test.** Ask the user to confirm the standalone deploy is
   stopped (only one bot can hold the RoboChatto session cleanly). Then:
   ```bash
   set -a && source ./robochatto.env && set +a && .venv/bin/python bot.py 2>&1
   ```
   Run in background. Monitor the log for:
   - `Logged in as RoboChatto (id=…)` and `Presence set to ONLINE`.
   - `[…][felix] /rc:xxx → replying in …` lines when the user drives a command.
   - No `Reconnecting`, `Realtime error`, or `Traceback` lines.

   Ask the user to trigger at least: `/rc:help` (top-level → new thread),
   `/rc:prompt what is 2+2` in-thread, and — if the release matters — an
   admin command in DM (`/rc:tiers`). Always ask before restarting or
   stopping the bot.

5. **Commit + push.** Files that typically change: `pyproject.toml`,
   `requirements.txt`, `bot.py` (only if the API shifted), sometimes
   `Dockerfile`. Commit message convention (mirror the chattolib author's
   style): first line `Track chattolib <version>` or `Upgrade to chattolib
   <version>`; body describes the API-surface audit and any code deltas.

   Push to both remotes:
   ```bash
   git push origin main
   git push f3l1x main
   ```
   If a classifier blocks direct-to-main pushes, ask the user to run the
   pushes via a `!`-prefixed shell command.

6. **Optional: bump robochatto version.** Only if the upgrade also ships a
   behaviour change (rare; a pure dep-pin bump doesn't warrant one). If
   bumping, update both `pyproject.toml`'s `version = "…"` and
   `docker-compose.yaml`'s `image: robochatto:…` in a separate commit
   titled `Bump to <new_version>`.

7. **Optional: rebuild the image.** Only when the user asks. The bot runs
   in Docker on a different host and the local DB has nothing to do with
   that deployment. Rebuild commands:
   ```bash
   sudo docker build --no-cache -t git.f3l1x.it/thecodemancer/robochatto:<VERSION> .
   sudo docker push git.f3l1x.it/thecodemancer/robochatto:<VERSION>
   ```
   Local rootless docker on this host has been unreliable
   (`start-limit-hit`); the system daemon works but needs sudo, which
   can't be taken non-interactively. Give the commands to the user to run
   with `!`.

## Gotchas

- **Python 3.13 vs 3.14 annotation semantics.** The local venv is 3.14
  (PEP 649 lazy annotations). The Docker image is 3.13 (eager). `bot.py`
  uses forward references in annotations (`init_db() -> ThreadSafeDB`
  where the class is defined later), so `from __future__ import
  annotations` is required at the top of the file. If you remove it, the
  local smoke test will still pass but the container will crash on import
  with `NameError: name 'ThreadSafeDB' is not defined`.

- **Bot login artefact from prior tests.** The DB usually has a couple of
  test rows (`__smoke_expired__`, `__sm_user__`, etc.). If you notice
  them, clean them up before finishing.

- **Chatto's presence has a server-side timeout.** The bot doesn't send an
  explicit OFFLINE on shutdown (chattolib's `update_presence` rejects
  `OFFLINE`); it just stops refreshing and the server times it out. So
  the bot will linger in the online list for a bit after you stop it.

- **Realtime events are invalidation-first (pre-0.5 only).** As of
  chattolib 0.5 the `Bot` framework delivers hydrated
  `BotMessageEvent`s (full `Message` plus optional actor `User`); the
  old `stream_events` + `get_message` round-trip is gone. If you ever
  drop back to the raw `stream_events` API, events carry only IDs and
  the handler must round-trip through `client.get_message(...)` and
  `client.get_user(user_id=...)`.

- **chattolib 0.5 is bot-only: there is no password login.**
  `ChattoClient.login(login, password)` was removed in 0.5.0a4. Bots
  authenticate with a **key** (`cht_BK_...`) used directly as a bearer
  token (`Bot.login(key, base_url=...)` or `ChattoClient(token=key)`).
  RoboChatto's config therefore uses `CHATTO_BOT_KEY` / `"key"` in
  `ROBOCHATTO_SERVERS` entries — the old `CHATTO_LOGIN`/
  `CHATTO_PASSWORD` env vars no longer work.

- **The 0.5.0a5 PyPI release had broken cross-file RPC stubs — now fixed on
  main (0.5.0b4).** `Bot.set_presence` (and ~35 other RPCs whose request
  message lives in a different proto file than the service) raised
  `AttributeError` on the 0.5.0a5 stubs. The original fix (commit `adf83ba`,
  version 0.5.0a5.post1) was on a side branch, so the Dockerfile once pinned
  `CHATTOLIB_REF=adf83ba` rather than `main`. As of 0.5.0b4 the cross-file
  regression test is in main and passes, so `main` is safe to pin again — the
  Dockerfile now pins the b4 tip commit (`CHATTOLIB_REF=f26e375`) for
  reproducible builds.

- **The RoboChatto bot key is not in this repo.** For the live smoke
  test ask the user for the key, and make sure the local
  `robochatto.env` uses `CHATTO_BOT_KEY` (not the old
  `CHATTO_LOGIN`/`CHATTO_PASSWORD`) before a foreground run.
