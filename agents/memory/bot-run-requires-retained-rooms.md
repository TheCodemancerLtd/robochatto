---
name: bot-run-requires-retained-rooms
type: project
description: chattolib 0.5 Bot.run() needs retained_room_ids or the bot never receives message events
---

`Bot.run()` in chattolib 0.5 requires `retained_room_ids` to be passed,
or the server never projects room timeline events onto the realtime stream.
Joining a room (becoming a member) is necessary but not sufficient — the
bot must also *retain* the room.

**Why:** During the 0.5 upgrade (2026-08-31), the bot joined all rooms but
passed no `retained_room_ids` to `bot.run()`. The bot logged in, set
presence, and sat idle — no `message_posted` events ever arrived. A raw
`RealtimeConnection` with `retained_room_ids=[room]` did receive
`room_timeline_event_upsert` frames, proving the server was willing to
send them. The fix was to collect joined room IDs and pass them to
`bot.run(retained_room_ids=...)`.

**How to apply:** Any code that calls `Bot.run()` must pass
`retained_room_ids`. The echo bot in the chattolib repo does this
correctly. If the bot joins rooms but never receives events, check that
`retained_room_ids` is populated and matches the rooms of interest.

Also note: `join_room_group()` returns only the rooms it *newly* joined.
If the bot is already a member of all rooms in a group, it returns `[]`.
To get the full member list, call `list_rooms()` and filter on
`viewer_state.is_member`.
