"""Tests for RoboChatto's thread follow-up awareness.

The bot should, when a user follows up in a thread it has answered in, read
that thread and let the LLM decide whether to reply; a direct ``@bot`` tag
forces a reply.

These are written RED-first: against the current ``bot.py`` they fail because
none of this behaviour exists yet (non-command / non-threaded messages are
simply ignored, and there is no ``llm_complete`` seam to stub).
"""

import asyncio
import sys
from pathlib import Path

# Make the repo root importable so `import bot` resolves from tests/.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from chattolib import RoomKind

import bot as bot_mod

BOT_ID = "me"
BOT_LOGIN = "Felix_bot"
USER_ID = "u1"
ROOM_ID = "r1"


# --- fakes ---------------------------------------------------------------


class FakeMessage:
    def __init__(self, id, room_id, actor_id, body, thread_root_event_id=""):
        self.id = id
        self.room_id = room_id
        self.actor_id = actor_id
        self.body = body
        self.thread_root_event_id = thread_root_event_id


class FakeUser:
    def __init__(self, id, login):
        self.id = id
        self.login = login
        self.display_name = login
        self.is_bot = False


class FakeTimelineEvent:
    def __init__(self, id, actor_id, message, room_id=ROOM_ID):
        self.id = id
        self.actor_id = actor_id
        self.kind = "message_posted"
        self.message = message
        self.room_id = room_id
        self.created_at = None


class FakeTimelinePage:
    def __init__(self, events, users_by_id=None):
        self.events = events
        self.users_by_id = users_by_id or {}
        self.start_cursor = ""
        self.end_cursor = ""
        self.has_older = False
        self.has_newer = False


class _FakeRoom:
    def __init__(self, room_id, kind):
        self.id = room_id
        self.kind = kind
        self.name = room_id


class _FakeViewerState:
    def __init__(self, is_member):
        self.is_member = is_member


class FakeRoomWithViewerState:
    def __init__(self, room_id, kind):
        self.room = _FakeRoom(room_id, kind)
        self.viewer_state = _FakeViewerState(is_member=True)
        self.member_user_ids = []
        self.has_message_history = True


class FakeBotMessageEvent:
    def __init__(self, message):
        self.message = message


class _FakeDirectoryMember:
    def __init__(self, user):
        self.user = user


class FakeClient:
    def __init__(self, thread_page, room_kind=RoomKind.CHANNEL):
        self.thread_page = thread_page
        self.room_kind = room_kind
        self.posted = []
        self.react_calls = []
        self.unreact_calls = []

    async def get_room(self, room_id):
        return FakeRoomWithViewerState(room_id, self.room_kind)

    async def get_thread_events(self, room_id, thread_root_event_id, *, limit=None, before=None, after=None):
        return self.thread_page

    async def get_room_member(self, room_id, user_id):
        user = getattr(self, "users_by_id", {}).get(user_id)
        return _FakeDirectoryMember(user)

    async def post_message(self, room_id, body="", *, thread_root_event_id="", in_reply_to="", **kw):
        self.posted.append((room_id, body, {
            "thread_root_event_id": thread_root_event_id,
            "in_reply_to": in_reply_to,
        }))
        return FakeMessage(f"new-{len(self.posted)}", room_id, BOT_ID, body, thread_root_event_id)


class FakeBot:
    def __init__(self, client, user):
        self.client = client
        self.user = user

    async def react(self, room_id, message_event_id, emoji):
        self.client.react_calls.append(("react", room_id, message_event_id, emoji))
        return True

    async def unreact(self, room_id, message_event_id, emoji):
        self.client.unreact_calls.append(("unreact", room_id, message_event_id, emoji))
        return True


class _FakeDB:
    def fetchone(self, sql, params=()):
        return None

    def fetchall(self, sql, params=()):
        return []

    def execute(self, sql, params=()):
        return None

    def execute_commit(self, sql, params=()):
        return 0

    def close(self):
        pass


def make_thread(root_body, bot_reply_body, thread_root="root1"):
    """A thread with one user root message and one bot reply (the bot's last reply)."""
    root = FakeMessage(thread_root, ROOM_ID, USER_ID, root_body, thread_root)
    bot_reply = FakeMessage("botreply1", ROOM_ID, BOT_ID, bot_reply_body, thread_root)
    events = [
        FakeTimelineEvent(thread_root, USER_ID, root),
        FakeTimelineEvent("botreply1", BOT_ID, bot_reply),
    ]
    users = {USER_ID: FakeUser(USER_ID, "user"), BOT_ID: FakeUser(BOT_ID, BOT_LOGIN)}
    return FakeTimelinePage(events, users)


def run_handle(event, me, thread_page, llm_text, monkeypatch):
    client = FakeClient(thread_page=thread_page)
    bot = FakeBot(client, me)
    calls = []

    async def fake_llm_complete(messages, *a, **k):
        calls.append(list(messages))
        return llm_text

    monkeypatch.setattr(bot_mod, "llm_complete", fake_llm_complete, raising=False)
    asyncio.run(bot_mod.handle_event(bot, _FakeDB(), "test", me, {}, {}, set(), event))
    return client, calls


# --- tests ----------------------------------------------------------------


def test_followup_noreply_stays_silent(monkeypatch):
    """A non-tagged thread follow-up: the model is consulted but a NO_REPLY
    verdict means the bot posts nothing."""
    me = FakeUser(BOT_ID, BOT_LOGIN)
    thread = make_thread("what is 2+2", "The answer is 4.")
    new_msg = FakeMessage("new1", ROOM_ID, USER_ID, "wait I meant 22 + 2", "root1")

    client, calls = run_handle(FakeBotMessageEvent(new_msg), me, thread, "NO_REPLY", monkeypatch)

    assert len(calls) == 1, "the model should be consulted for a thread follow-up"
    assert client.posted == [], "a NO_REPLY verdict must not post anything"


def test_followup_reply_is_posted_in_thread(monkeypatch):
    """A non-tagged thread follow-up the model wants to answer gets a reply
    in the same thread, replying to the user's message."""
    me = FakeUser(BOT_ID, BOT_LOGIN)
    thread = make_thread("what is 2+2", "The answer is 4.")
    new_msg = FakeMessage("new1", ROOM_ID, USER_ID, "wait I meant 22 + 2", "root1")

    client, calls = run_handle(FakeBotMessageEvent(new_msg), me, thread, "Got it — 22 + 2 = 24.", monkeypatch)

    assert len(calls) == 1
    assert len(client.posted) == 1
    _, body, kw = client.posted[0]
    assert body == "Got it — 22 + 2 = 24."
    assert kw["thread_root_event_id"] == "root1"
    assert kw["in_reply_to"] == "new1"


def test_direct_tag_forces_reply(monkeypatch):
    """A direct @bot tag is an explicit request: the bot must reply, and the
    model is not given a chance to decline."""
    me = FakeUser(BOT_ID, BOT_LOGIN)
    thread = make_thread("what is 2+2", "The answer is 4.")
    new_msg = FakeMessage("new1", ROOM_ID, USER_ID, f"@{BOT_LOGIN} sorry, I meant 22 + 2", "root1")

    client, calls = run_handle(FakeBotMessageEvent(new_msg), me, thread, "Got it — 22 + 2 = 24.", monkeypatch)

    assert len(calls) == 1
    assert len(client.posted) == 1
    assert client.posted[0][1] == "Got it — 22 + 2 = 24."
