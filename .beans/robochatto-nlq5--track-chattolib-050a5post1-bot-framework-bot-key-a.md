---
# robochatto-nlq5
title: Track chattolib 0.5.0a5.post1 (bot framework + bot-key auth)
status: in-progress
type: task
priority: normal
created_at: 2026-08-30T23:50:31Z
updated_at: 2026-08-30T23:56:05Z
---

Ported robochatto to chattolib 0.5 (Bot framework + bot-key auth); dep pin bumped to >=0.5.0a5.post1; Dockerfile pinned to adf83ba (cross-file stub fix, not yet on chattolib main). Stub-verified all command paths + SIGINT shutdown.

Remaining (needs the user):
- [ ] Live smoke test: needs the RoboChatto bot key (not in repo — see agents/memory/chattolib-bot-key-location.md) + standalone deploy stopped
- [ ] Push to origin + f3l1x (or hand the user the commands)
- [ ] Optional: robochatto version bump + image rebuild
