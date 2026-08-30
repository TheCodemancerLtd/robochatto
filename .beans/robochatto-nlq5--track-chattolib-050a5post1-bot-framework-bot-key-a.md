---
# robochatto-nlq5
title: Track chattolib 0.5.0a5.post1 (bot framework + bot-key auth)
status: in-progress
type: task
created_at: 2026-08-30T23:50:31Z
updated_at: 2026-08-30T23:50:31Z
---

Port robochatto from ChattoClient.login(login, password) to the chattolib 0.5 Bot framework (key-based auth, Bot.login/Bot.run). Bump dep pin to >=0.5.0a5.post1 in pyproject.toml and requirements.txt; pin Dockerfile CHATTOLIB_REF to the fixed commit (bb71ccb + adf83ba cross-file stub fix, not yet on main). Smoke test needs the RoboChatto bot key, which is not in the repo.
