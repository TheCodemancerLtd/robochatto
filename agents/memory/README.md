# Agent memory

Persistent, cross-session context for any AI agent working in this repo.
Kept in-tree (rather than in a provider-specific store like Claude Code's
`~/.claude/projects/…/memory/`) so every agent — Claude, Codex, Cursor,
Aider, etc. — reads from the same source of truth.

## How to use

Before starting non-trivial work, skim the entries below and load any that
look relevant.

## When to write a new memory

Save an entry here when you learn something that will still matter in a
future session and that **isn't already derivable** from the code, git
history, or `AGENTS.md`. Good candidates:

- **feedback** — the user corrected your approach ("don't mock the DB
  because …") or validated a non-obvious choice ("yes, one bundled PR was
  right").
- **project** — an ongoing initiative, decision, or deadline with its
  motivation (who wants it, why, by when).
- **reference** — a pointer to an external system (a specific Linear
  project, a Grafana board, a shared doc) and what it's for.
- **user** — durable facts about the maintainer's role, expertise, or
  working preferences.

**Don't save:** code patterns, file paths, or anything a fresh `grep` /
`git log` would reveal. Don't save ephemeral task state — that's what
`beans` is for.

## Format

One memory per file, kebab-case filename, with YAML frontmatter:

```markdown
---
name: short-slug
type: feedback | project | reference | user
description: one-line summary — enough to decide relevance without opening the file
---

Lead with the rule or fact. Then, for feedback/project entries:

**Why:** the reason (past incident, constraint, stakeholder ask).
**How to apply:** when this guidance should kick in.
```

Add a one-line pointer to the new file in the [Index](#index) below.

## Maintenance

- Update or delete entries that turn out to be wrong or stale — memories
  are point-in-time observations, not live state.
- If a memory names a specific file, function, or flag, verify it still
  exists before acting on it.
- Convert relative dates ("Thursday") to absolute (`2026-08-06`) when
  saving, so entries stay interpretable later.

## Index

- [beans-tracker](beans-tracker.md) — this project uses the `beans` CLI
  for issue tracking; prefer it over any agent's built-in TODO tooling.
- [chattolib-bot-key-location](chattolib-bot-key-location.md) — the
  RoboChatto bot key is not in the repo; ask the user for it before a
  live smoke test.
- [bot-run-requires-retained-rooms](bot-run-requires-retained-rooms.md) —
  how `Bot.run()` puts a room's timeline events on the stream; version-dependent
  (a5 needed `retained_room_ids`, b4+ is membership-based).
