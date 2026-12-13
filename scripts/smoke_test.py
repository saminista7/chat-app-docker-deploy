#!/usr/bin/env python3
"""Check the running stack the way a user would, through nginx.

1. Two people join the same room and must land on two different app containers.
2. A message sent by one must reach the other (this only works if Redis is relaying).
3. The message must be in the room history.
4. Prometheus must be scraping both containers, and Grafana must have the dashboard.
"""

import asyncio
import json
import sys
import time
import urllib.request
import uuid

import websockets

BASE = "localhost:8080"
ROOM = "smoke-" + uuid.uuid4().hex[:8]


def get(url, auth=None):
    req = urllib.request.Request(url)
    if auth:
        import base64
        req.add_header("Authorization", "Basic " + base64.b64encode(auth.encode()).decode())
    with urllib.request.urlopen(req, timeout=5) as r:
        return json.loads(r.read())


async def join(name):
    ws = await websockets.connect(f"ws://{BASE}/ws/{ROOM}?name={name}")
    welcome = json.loads(await ws.recv())
    return ws, welcome["server"]


async def chat_across_servers():
    alice, server_a = await join("alice")
    bob = server_b = None
    for _ in range(10):   # nginx round robins, so a second server shows up quickly
        bob, server_b = await join("bob")
        if server_b != server_a:
            break
        await bob.close()
    assert server_a != server_b, "both users landed on the same container; is the app scaled to 2?"

    text = "hello from the smoke test"
    await alice.send(text)
    received = json.loads(await asyncio.wait_for(bob.recv(), timeout=5))
    assert received["text"] == text and received["name"] == "alice", received

    await alice.send("   ")   # invalid: must be rejected, not broadcast
    error = json.loads(await asyncio.wait_for(alice.recv(), timeout=5))
    while error["type"] == "message":
        error = json.loads(await asyncio.wait_for(alice.recv(), timeout=5))
    assert error["type"] == "error", error

    await alice.close()
    await bob.close()
    print(f"ok: alice on {server_a} and bob on {server_b} exchanged a message through Redis")


def main():
    asyncio.run(chat_across_servers())

    history = get(f"http://{BASE}/api/rooms/{ROOM}/messages")
    assert len(history) == 1 and history[0]["text"] == "hello from the smoke test", history
    print("ok: message is stored in the room history")

    try:
        urllib.request.urlopen(f"http://{BASE}/metrics", timeout=5)
        sys.exit("metrics are exposed publicly through nginx; they should not be")
    except urllib.error.HTTPError as e:
        assert e.code == 404
    print("ok: /metrics is not reachable from outside")

    if "--skip-monitoring" not in sys.argv:
        up = []
        for _ in range(30):   # Prometheus needs a moment to discover and scrape the containers
            targets = get("http://localhost:9090/api/v1/targets")["data"]["activeTargets"]
            up = [t for t in targets if t["labels"]["job"] == "chat" and t["health"] == "up"]
            if len(up) == 2:
                break
            time.sleep(2)
        assert len(up) == 2, f"expected 2 healthy scrape targets, got {len(up)}"
        print("ok: Prometheus is scraping both app containers")

        found = get("http://localhost:3000/api/search?query=Chat", auth="admin:admin")
        assert any(d["uid"] == "chat-overview" for d in found), found
        print("ok: Grafana has the dashboard")


if __name__ == "__main__":
    main()
