"""Message rules, kept apart from the web code so they are easy to test."""

import re
import time

ROOM_RE = re.compile(r"^[a-z0-9-]{1,30}$")
MAX_NAME = 20
MAX_TEXT = 500


def valid_room(room: str) -> bool:
    return bool(ROOM_RE.match(room))


def build_message(name: str, text: str, room: str, server: str) -> dict:
    name = " ".join(name.split())[:MAX_NAME]
    text = text.strip()
    if not name:
        raise ValueError("name is required")
    if not text:
        raise ValueError("message is empty")
    if len(text) > MAX_TEXT:
        raise ValueError(f"message is longer than {MAX_TEXT} characters")
    return {"type": "message", "room": room, "name": name, "text": text,
            "sent_at": round(time.time(), 3), "server": server}
