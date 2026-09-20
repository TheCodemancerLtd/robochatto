---
name: bot-run-requires-retained-rooms
type: project
description: How chattolib 0.5 Bot.run() gets a room's timeline events onto the realtime stream — version-dependent (a5 needed retained_room_ids, b4+ is membership-based)
---

Whether `Bot.run()` needs an explicit room list to make the server project a
room's timeline events onto the realtime stream **depends on the chattolib
version**:

- **0.5.0a5:** `Bot.run()` required `retained_room_ids`, or the server never
  projected room timeline events. Joining a room was necessary but not
  sufficient — the bot also had to *retain* the rooms. (Found during the 0.5
  upgrade on 2026-08-31: the bot joined all rooms but passed no
  `retained_room_ids`, logged in, set presence, and sat idle with no
  `message_posted` events. A raw `RealtimeConnection` with
  `retained_room_ids=[room]` did receive `room_timeline_event_upsert` frames,
  so passing the joined room IDs to `bot.run(retained_room_ids=...)` fixed it.)
- **0.5.0b4 (current):** `Bot.run()` no longer takes `retained_room_ids`
  (signature is now `run(*, resume_cursor, until)`), and the realtime
  subscribe frame carries no room list. Projection is **membership-based**:
  once the bot has `join_room()`'d a room, the server projects that room's
  timeline events on its own. Joining is all the bot needs.

**How to apply:** on chattolib 0.5.0b4 and later, join the rooms the bot
should see and call `bot.run(until=...)` — do not pass (or expect) a room
list to `run()`. If the bot joins rooms on b4+ but receives no
`message_posted` events, the problem is *not* retention; check the bot's
actual membership and the realtime connection.

Also note: `join_room_group()` returns only the rooms it *newly* joined. If
the bot is already a member of every room in a group, it returns `[]`. To get
the full member list, call `list_rooms()` and filter on
`viewer_state.is_member`.
