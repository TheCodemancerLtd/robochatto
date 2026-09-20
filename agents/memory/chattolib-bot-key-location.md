---
name: chattolib-bot-key-location
type: reference
description: Where the RoboChatto bot key lives (and where it does not) — needed for live smoke tests
---

The RoboChatto bot key (`cht_BK_...`) is **not stored in the robochatto
repo** (chattolib 0.5 is bot-only, no password login). The key is copied into
the local, gitignored `robochatto.env` as `CHATTO_BOT_KEY` before a live
smoke test; it is sourced from the sibling chattolib repo's **untracked**
`~/source/repos/chattolib/.env.bot`.

**Why:** the old credentials were committed to the chattolib repo's
`robochatto.env` before that file was untracked on 2026-07-09 (commit 9787fae,
"treat as leaked"). A live bot key later landed in chattolib's untracked
`.env.bot` file (not in any git tree), which is the source of truth.

**How to apply:** when a live smoke test is required, read the key from
`~/source/repos/chattolib/.env.bot`, put it in `robochatto.env` as
`CHATTO_BOT_KEY` (plus `CHATTO_BASE_URL`), and confirm with the user that the
standalone deploy is stopped — only one bot can hold the RoboChatto session
cleanly. Do not search chattolib's git history for it; it was never
committed there.
