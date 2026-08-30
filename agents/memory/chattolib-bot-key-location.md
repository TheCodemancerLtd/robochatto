---
name: chattolib-bot-key-location
type: reference
description: Where the RoboChatto bot key lives (and where it does not) — needed for live smoke tests
---

The RoboChatto bot key (`cht_BK_...`) is **not stored in the robochatto
repo**. chattolib 0.5 is bot-only (no password login), so any live smoke
test of `bot.py` needs the key, and the local `robochatto.env` must be
updated from the old `CHATTO_LOGIN`/`CHATTO_PASSWORD` pair to
`CHATTO_BOT_KEY` first.

**Why:** the old credentials were committed to the chattolib repo's
`robochatto.env` before that file was untracked on 2026-07-09
(commit 9787fae, "treat as leaked"). The key itself was only ever seen in
the chattolib repo's chat history / local (untracked) files, so there is
no in-repo copy to read.

**How to apply:** when a live smoke test is required, ask the user for the
bot key (and confirmation that the standalone deploy is stopped — only one
bot can hold the RoboChatto session cleanly). Do not search the chattolib
git history for it; it was never committed there.
