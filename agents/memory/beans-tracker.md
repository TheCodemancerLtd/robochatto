---
name: beans-tracker
type: reference
description: This project uses the `beans` CLI (github.com/hmans/beans) for task tracking instead of any agent's built-in TODO/task tools.
---

The robochatto project uses **beans** as its issue tracker. Config lives
in `.beans.yml`, bean files in `.beans/` (both gitignored).

**How to apply:**

- Use the `beans` CLI (in $PATH at `/home/f3l1x/go/bin/beans`) for tracking
  work — not Claude Code's TaskCreate, Cursor's todos, or any other
  agent-native task system.
- Run `beans prime` for the full agent usage guide.
- Common commands:
  ```bash
  beans list --json --ready
  beans create "Title" -t task -s in-progress
  beans update <id> -s completed
  ```
- When committing code changes, include the matching bean file(s) in the
  same commit.
