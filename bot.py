#!/usr/bin/env python3
"""RoboChatto — a simple command bot for Chatto, with multi-server support."""

from __future__ import annotations

import asyncio
import importlib.metadata
import json
import os
import signal
import sqlite3
import sys
import threading
import time
from datetime import datetime, timezone
from urllib.parse import urlparse

import httpx

from chattolib import ChattoClient, PresenceStatus, User
from chattolib.realtime import (
    ChattoRealtimeCloseError,
    ChattoRealtimeError,
    RealtimeEvent,
    stream_events,
)

START_TIME = time.monotonic()
DB_PATH = os.environ.get("ROBOCHATTO_DB", "robochatto.db")
OLLAMA_URL = os.environ.get("OLLAMA_URL", "https://ollama.f3l1x.it")
OLLAMA_MODEL = os.environ.get("OLLAMA_MODEL", "qwen3.5")

try:
    VERSION = importlib.metadata.version("robochatto")
except importlib.metadata.PackageNotFoundError:
    VERSION = "unknown"

DEFAULT_BASE_URL = ChattoClient.DEFAULT_BASE_URL

COMMANDS = {
    "/rc:help": "This is a bot created by Felix (and Claude). Use `/rc:commands` to see available commands.",
    "/rc:shrug": "¯\\_(ツ)_/¯",
}

# Commands that produce a reply (used to decide whether to react/reply at all).
DYNAMIC_COMMANDS = frozenset({"/rc:commands", "/rc:uptime", "/rc:version", "/rc:prompt"})
KNOWN_COMMANDS = DYNAMIC_COMMANDS | frozenset(COMMANDS)

PENDING_REACTION = "hourglass_flowing_sand"
FAILED_REACTION = "x"


def load_server_configs() -> list[dict]:
    """Load server configs from env.

    Priority:
    - ROBOCHATTO_SERVERS_FILE: path to a JSON file containing a list of configs
    - ROBOCHATTO_SERVERS: JSON-encoded list of configs
    - CHATTO_LOGIN / CHATTO_PASSWORD (+ optional CHATTO_BASE_URL): single-server fallback
    """
    path = os.environ.get("ROBOCHATTO_SERVERS_FILE")
    if path:
        with open(path) as f:
            servers = json.load(f)
    elif os.environ.get("ROBOCHATTO_SERVERS"):
        servers = json.loads(os.environ["ROBOCHATTO_SERVERS"])
    else:
        login = os.environ.get("CHATTO_LOGIN")
        password = os.environ.get("CHATTO_PASSWORD")
        if not login or not password:
            return []
        servers = [{
            "base_url": os.environ.get("CHATTO_BASE_URL", DEFAULT_BASE_URL),
            "login": login,
            "password": password,
        }]

    if not isinstance(servers, list):
        raise ValueError("Server config must be a JSON list")

    normalized: list[dict] = []
    for entry in servers:
        if not isinstance(entry, dict):
            raise ValueError(f"Server config entry must be an object, got: {entry!r}")
        base_url = entry.get("base_url", DEFAULT_BASE_URL)
        login = entry.get("login")
        password = entry.get("password")
        if not login or not password:
            raise ValueError(f"Server config missing login/password: {entry!r}")
        name = entry.get("name") or urlparse(base_url).hostname or base_url
        normalized.append({
            "name": name,
            "base_url": base_url,
            "login": login,
            "password": password,
        })
    return normalized


def init_db() -> ThreadSafeDB:
    db = sqlite3.connect(DB_PATH, check_same_thread=False)
    db.execute("""
        CREATE TABLE IF NOT EXISTS command_log (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            timestamp TEXT NOT NULL,
            server TEXT NOT NULL DEFAULT '',
            user_id TEXT NOT NULL,
            user_login TEXT NOT NULL,
            room_id TEXT NOT NULL,
            command TEXT NOT NULL,
            response TEXT NOT NULL
        )
    """)
    # Add server column to pre-existing databases.
    cols = {row[1] for row in db.execute("PRAGMA table_info(command_log)").fetchall()}
    if "server" not in cols:
        db.execute("ALTER TABLE command_log ADD COLUMN server TEXT NOT NULL DEFAULT ''")
    db.execute("""
        CREATE TABLE IF NOT EXISTS tiers (
            name TEXT PRIMARY KEY,
            level INTEGER NOT NULL UNIQUE
        )
    """)
    db.execute("""
        CREATE TABLE IF NOT EXISTS user_tiers (
            user_login TEXT PRIMARY KEY,
            tier TEXT NOT NULL REFERENCES tiers(name),
            expiration TEXT
        )
    """)
    # Add expiration column to pre-existing databases.
    cols = {row[1] for row in db.execute("PRAGMA table_info(user_tiers)").fetchall()}
    if "expiration" not in cols:
        db.execute("ALTER TABLE user_tiers ADD COLUMN expiration TEXT")
    db.execute("""
        CREATE TABLE IF NOT EXISTS command_tiers (
            command TEXT PRIMARY KEY,
            tier TEXT NOT NULL REFERENCES tiers(name)
        )
    """)
    if db.execute("SELECT COUNT(*) FROM tiers").fetchone()[0] == 0:
        db.executemany(
            "INSERT INTO tiers (name, level) VALUES (?, ?)",
            [("admin", 0), ("premium", 1), ("basic", 2), ("bot", 3)],
        )
    if db.execute("SELECT COUNT(*) FROM user_tiers").fetchone()[0] == 0:
        db.executemany(
            "INSERT OR IGNORE INTO user_tiers (user_login, tier) VALUES (?, ?)",
            [("felix", "admin"), ("hmans", "premium"), ("RoboChatto", "bot"), ("chattobot", "bot")],
        )
    # Idempotent: fills in defaults for any new commands added in later
    # releases while preserving tiers that admins may have adjusted manually.
    db.executemany(
        "INSERT OR IGNORE INTO command_tiers (command, tier) VALUES (?, ?)",
        [("/rc:commands", "basic"), ("/rc:help", "basic"), ("/rc:shrug", "basic"), ("/rc:uptime", "basic"), ("/rc:version", "basic"), ("/rc:prompt", "premium")],
    )
    db.commit()
    return ThreadSafeDB(db)


def check_permission(db: ThreadSafeDB, command: str, user_login: str) -> str | None:
    """Returns None if allowed, or the required tier name if denied.

    No command_tiers row = open to all. No user_tiers row (or an expired
    one) = treated as basic. Expiration is an ISO 8601 UTC timestamp;
    NULL means no expiry.
    """
    row = db.fetchone(
        "SELECT t.level, t.name FROM command_tiers ct JOIN tiers t ON t.name = ct.tier WHERE ct.command = ?",
        (command,),
    )
    if row is None:
        return None
    required_level, required_tier = row

    now = datetime.now(timezone.utc).isoformat()
    row = db.fetchone(
        "SELECT t.level FROM user_tiers ut JOIN tiers t ON t.name = ut.tier "
        "WHERE ut.user_login = ? AND (ut.expiration IS NULL OR ut.expiration > ?)",
        (user_login, now),
    )
    if row is None:
        user_level = db.fetchone("SELECT level FROM tiers WHERE name = 'basic'")[0]
    else:
        user_level = row[0]

    if user_level <= required_level:
        return None
    return required_tier


class ThreadSafeDB:
    """Wraps a sqlite3 connection with a lock so it can be shared across threads."""

    def __init__(self, conn: sqlite3.Connection) -> None:
        self._conn = conn
        self._lock = threading.Lock()

    def execute(self, sql: str, params: tuple = ()) -> sqlite3.Cursor:
        with self._lock:
            return self._conn.execute(sql, params)

    def fetchone(self, sql: str, params: tuple = ()) -> tuple | None:
        with self._lock:
            return self._conn.execute(sql, params).fetchone()

    def fetchall(self, sql: str, params: tuple = ()) -> list[tuple]:
        with self._lock:
            return self._conn.execute(sql, params).fetchall()

    def execute_commit(self, sql: str, params: tuple = ()) -> int:
        """Execute + commit under the lock. Returns the statement's rowcount."""
        with self._lock:
            cur = self._conn.execute(sql, params)
            self._conn.commit()
            return cur.rowcount

    def close(self) -> None:
        with self._lock:
            self._conn.close()


def log_command(
    db: ThreadSafeDB,
    *,
    server: str,
    user_id: str,
    user_login: str,
    room_id: str,
    command: str,
    response: str,
) -> None:
    db.execute_commit(
        "INSERT INTO command_log (timestamp, server, user_id, user_login, room_id, command, response) VALUES (?, ?, ?, ?, ?, ?, ?)",
        (datetime.now(timezone.utc).isoformat(), server, user_id, user_login, room_id, command, response),
    )


async def query_ollama(prompt: str) -> str:
    async with httpx.AsyncClient(timeout=120) as http:
        resp = await http.post(
            f"{OLLAMA_URL}/v1/chat/completions",
            json={
                "model": OLLAMA_MODEL,
                "messages": [
                    {"role": "system", "content": "Do not use markdown headlines (lines starting with #). Use **bold** for emphasis instead."},
                    {"role": "user", "content": prompt},
                ],
                "stream": False,
            },
        )
        resp.raise_for_status()
        return resp.json()["choices"][0]["message"]["content"]


async def handle_event(
    client: ChattoClient,
    db: ThreadSafeDB,
    server_name: str,
    me: User,
    login_cache: dict[str, str],
    event: RealtimeEvent,
) -> None:
    # Realtime events are invalidation signals: fetch the message body to see
    # if it's a command directed at us.
    if event.kind != "message_posted":
        return
    payload = event.payload
    if payload is None:
        return

    user_id = event.actor_id or ""
    if not user_id or user_id == me.id:
        # Skip system events and our own posts.
        return

    room_id = payload.room_id
    event_id = payload.message_event_id
    if not room_id or not event_id:
        return
    # Reply in the invocation's thread; if the invocation was top-level, root
    # a fresh thread at the invocation itself.
    thread_root = payload.thread_root_event_id or event_id

    message = await client.get_message(room_id, event_id)
    if message is None:
        return
    body = message.body or ""
    if not body:
        return
    cmd = body.strip()
    if not cmd:
        return
    cmd_name = cmd.split()[0]

    if cmd_name not in KNOWN_COMMANDS:
        return

    user_login = login_cache.get(user_id) or ""
    if not user_login:
        member = await client.get_user(user_id=user_id)
        if member and member.user:
            user_login = member.user.login
            login_cache[user_id] = user_login
        else:
            user_login = "?"

    # Acknowledge the command with an hourglass reaction so the user knows
    # we're working on it. Cleared on success, replaced with an X on failure.
    try:
        await client.add_reaction(room_id, event_id, PENDING_REACTION)
    except Exception as e:
        print(f"[{server_name}][{user_login}] {cmd_name} → could not add pending reaction: {e}", flush=True)

    async def clear_pending() -> None:
        try:
            await client.remove_reaction(room_id, event_id, PENDING_REACTION)
        except Exception:
            pass

    async def mark_failed() -> None:
        await clear_pending()
        try:
            await client.add_reaction(room_id, event_id, FAILED_REACTION)
        except Exception:
            pass

    async def reply(body: str) -> bool:
        try:
            await client.post_message(
                room_id,
                body,
                in_reply_to=event_id,
                thread_root_event_id=thread_root,
            )
        except Exception as e:
            print(f"[{server_name}][{user_login}] {cmd_name} → reply failed: {e}", flush=True)
            await mark_failed()
            return False
        await clear_pending()
        return True

    denied_tier = check_permission(db, cmd_name, user_login)
    if denied_tier is not None:
        print(f"[{server_name}][{user_login}] {cmd_name} → denied (requires {denied_tier} tier)", flush=True)
        await reply(f"Access denied. `{cmd_name}` requires **{denied_tier}** tier or above.")
        return

    if cmd_name == "/rc:commands":
        rows = db.fetchall(
            "SELECT ct.command, ct.tier FROM command_tiers ct ORDER BY ct.command"
        )
        lines = ["**Available commands:**"]
        for command, tier in rows:
            lines.append(f"- `{command}` — {tier}+")
        response = "\n".join(lines)
    elif cmd_name in ("/rc:uptime", "/rc:version"):
        elapsed = int(time.monotonic() - START_TIME)
        days, rem = divmod(elapsed, 86400)
        hours, rem = divmod(rem, 3600)
        minutes, seconds = divmod(rem, 60)
        parts = []
        if days:
            parts.append(f"{days}d")
        if hours:
            parts.append(f"{hours}h")
        if minutes:
            parts.append(f"{minutes}m")
        parts.append(f"{seconds}s")
        response = f"Uptime: {' '.join(parts)}"
        if cmd_name == "/rc:version":
            response += f"\nVersion: {VERSION}"
    elif cmd_name == "/rc:prompt":
        prompt_text = cmd[len("/rc:prompt"):].strip()
        if not prompt_text:
            response = "Usage: /rc:prompt <your question>"
        else:
            try:
                response = await query_ollama(prompt_text)
            except Exception as e:
                print(f"[{server_name}][{user_login}] {cmd_name} → error: {e}", flush=True)
                response = "Something went wrong."
    else:
        response = COMMANDS.get(cmd_name)

    if response is None:
        await clear_pending()
        return

    print(f"[{server_name}][{user_login}] {cmd} → replying in {room_id}", flush=True)
    if not await reply(response):
        return

    log_command(
        db,
        server=server_name,
        user_id=user_id,
        user_login=user_login,
        room_id=room_id,
        command=cmd,
        response=response,
    )


async def presence_keepalive(client: ChattoClient, server_name: str) -> None:
    """Re-send ONLINE presence every 60s to stay visible in the user list."""
    while True:
        try:
            await asyncio.sleep(60)
            await client.update_presence(PresenceStatus.ONLINE)
        except Exception as e:
            print(f"[{server_name}][presence] Error: {e}", flush=True)
            await asyncio.sleep(10)


async def listen_events(
    client: ChattoClient,
    db: ThreadSafeDB,
    server_name: str,
    me: User,
) -> None:
    login_cache: dict[str, str] = {}
    while True:
        try:
            async for event in stream_events(client):
                await handle_event(client, db, server_name, me, login_cache, event)
        except ChattoRealtimeCloseError as e:
            delay = max(e.retry_after_ms / 1000, 1.0) if e.reconnect else 5.0
            print(
                f"[{server_name}][events] Server closed connection ({e.code}: {e.message}). "
                f"Reconnecting in {delay:.1f}s...",
                flush=True,
            )
            await asyncio.sleep(delay)
        except ChattoRealtimeError as e:
            print(f"[{server_name}][events] Realtime error: {e}. Reconnecting in 5s...", flush=True)
            await asyncio.sleep(5)
        except Exception as e:
            print(f"[{server_name}][events] Connection lost: {e}. Reconnecting in 5s...", flush=True)
            await asyncio.sleep(5)


async def run_server(config: dict, db: ThreadSafeDB) -> None:
    """Connect, authenticate, and run the bot loop for a single Chatto server."""
    name = config["name"]
    while True:
        try:
            print(f"[{name}] Logging in as {config['login']} at {config['base_url']}...", flush=True)
            client = await ChattoClient.login(
                config["login"],
                config["password"],
                base_url=config["base_url"],
            )
            async with client:
                me = await client.me()
                print(f"[{name}] Logged in as {me.login} (id={me.id})", flush=True)

                await client.update_presence(PresenceStatus.ONLINE)
                print(f"[{name}] Presence set to ONLINE", flush=True)

                async with asyncio.TaskGroup() as tg:
                    tg.create_task(presence_keepalive(client, name))
                    tg.create_task(listen_events(client, db, name, me))
        except asyncio.CancelledError:
            raise
        except Exception as e:
            print(f"[{name}] Server task crashed: {e}. Restarting in 10s...", flush=True)
            await asyncio.sleep(10)


def user_tier_sweeper(db: ThreadSafeDB, stop_event: threading.Event, interval: float = 60.0) -> None:
    """Delete expired user_tiers rows on a fixed cadence until stop_event fires."""
    while not stop_event.is_set():
        now = datetime.now(timezone.utc).isoformat()
        try:
            removed = db.execute_commit(
                "DELETE FROM user_tiers WHERE expiration IS NOT NULL AND expiration <= ?",
                (now,),
            )
            if removed:
                print(f"[sweeper] Removed {removed} expired tier assignment(s)", flush=True)
        except Exception as e:
            print(f"[sweeper] Error: {e}", flush=True)
        stop_event.wait(interval)


def server_thread_main(config: dict, db: ThreadSafeDB, stop_event: threading.Event) -> None:
    """Entry point for a per-server OS thread: owns its own asyncio event loop."""
    name = config["name"]
    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)
    server_task = loop.create_task(run_server(config, db))

    # Watch for stop_event in a separate thread; cancel the task when triggered.
    def watcher() -> None:
        stop_event.wait()
        loop.call_soon_threadsafe(server_task.cancel)

    watch_thread = threading.Thread(target=watcher, name=f"{name}-stop-watch", daemon=True)
    watch_thread.start()

    try:
        loop.run_until_complete(server_task)
    except asyncio.CancelledError:
        pass
    except Exception as e:
        print(f"[{name}] Thread exiting on unhandled error: {e}", flush=True)
    finally:
        try:
            pending = [t for t in asyncio.all_tasks(loop) if not t.done()]
            for t in pending:
                t.cancel()
            if pending:
                loop.run_until_complete(asyncio.gather(*pending, return_exceptions=True))
        finally:
            loop.close()
        print(f"[{name}] Thread stopped", flush=True)


def main() -> None:
    servers = load_server_configs()
    if not servers:
        print(
            "No servers configured. Set ROBOCHATTO_SERVERS (JSON), ROBOCHATTO_SERVERS_FILE, "
            "or CHATTO_LOGIN/CHATTO_PASSWORD environment variables.",
            file=sys.stderr,
        )
        sys.exit(1)

    db = init_db()
    print(f"Database: {DB_PATH}", flush=True)
    print(f"Configured servers: {', '.join(s['name'] for s in servers)}", flush=True)

    stop_event = threading.Event()

    def request_stop(signum: int, _frame: object) -> None:
        print(f"Received signal {signum}, shutting down...", flush=True)
        stop_event.set()

    signal.signal(signal.SIGINT, request_stop)
    signal.signal(signal.SIGTERM, request_stop)

    threads: list[threading.Thread] = []
    sweeper = threading.Thread(
        target=user_tier_sweeper,
        args=(db, stop_event),
        name="user-tier-sweeper",
        daemon=True,
    )
    sweeper.start()
    for cfg in servers:
        t = threading.Thread(
            target=server_thread_main,
            args=(cfg, db, stop_event),
            name=f"chatto-{cfg['name']}",
            daemon=False,
        )
        t.start()
        threads.append(t)

    try:
        # Wait until all server threads exit (typically only on stop_event).
        while any(t.is_alive() for t in threads):
            for t in threads:
                t.join(timeout=0.5)
    finally:
        stop_event.set()
        for t in threads:
            t.join()
        print("Shutting down (disconnecting sets presence to offline)", flush=True)
        db.close()


if __name__ == "__main__":
    main()
