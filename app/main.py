"""A small chat server.

Browsers connect over WebSocket. Every message is published to Redis, and every copy of
this server listens to Redis and passes messages on to its own connected browsers.
That is what lets two people chat even when they are connected to different containers.
"""

import asyncio
import json
import os
import pathlib
import socket
from contextlib import asynccontextmanager

import redis.asyncio as redis
from fastapi import FastAPI, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, Response
from prometheus_client import CONTENT_TYPE_LATEST, Counter, Gauge, generate_latest

from .messages import build_message, valid_room

REDIS_URL = os.environ.get("REDIS_URL", "redis://localhost:6379/0")
SERVER = socket.gethostname()
HISTORY = 50
STATIC = pathlib.Path(__file__).parent / "static"

CONNECTED = Gauge("chat_connected_clients", "Browsers connected to this server")
MESSAGES = Counter("chat_messages_total", "Messages accepted by this server")
REJECTED = Counter("chat_messages_rejected_total", "Messages rejected by validation")

rooms: dict[str, set[WebSocket]] = {}


async def relay(r: redis.Redis) -> None:
    """Listen to Redis forever and forward each message to the browsers in that room."""
    while True:
        try:
            pubsub = r.pubsub()
            await pubsub.psubscribe("chat:*")
            async for event in pubsub.listen():
                if event["type"] != "pmessage":
                    continue
                room = event["channel"].split(":", 1)[1]
                for ws in list(rooms.get(room, ())):
                    try:
                        await ws.send_text(event["data"])
                    except Exception:
                        rooms[room].discard(ws)
        except asyncio.CancelledError:
            raise
        except Exception:
            await asyncio.sleep(1)   # Redis went away; try again


@asynccontextmanager
async def lifespan(app: FastAPI):
    app.state.redis = redis.from_url(REDIS_URL, decode_responses=True)
    task = asyncio.create_task(relay(app.state.redis))
    yield
    task.cancel()
    await app.state.redis.aclose()


app = FastAPI(title="chat", lifespan=lifespan)


@app.get("/")
def index():
    return FileResponse(STATIC / "index.html")


@app.get("/healthz")
async def healthz():
    try:
        await app.state.redis.ping()
    except Exception:
        raise HTTPException(503, "redis unreachable") from None
    return {"status": "ok", "server": SERVER}


@app.get("/api/rooms/{room}/messages")
async def history(room: str):
    if not valid_room(room):
        raise HTTPException(400, "invalid room name")
    return [json.loads(m) for m in await app.state.redis.lrange(f"history:{room}", 0, -1)]


@app.get("/metrics")
def metrics():
    return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)


@app.websocket("/ws/{room}")
async def chat(ws: WebSocket, room: str, name: str = "guest"):
    if not valid_room(room):
        await ws.close(code=1008)
        return
    await ws.accept()
    r: redis.Redis = app.state.redis
    rooms.setdefault(room, set()).add(ws)
    CONNECTED.inc()
    try:
        past = [json.loads(m) for m in await r.lrange(f"history:{room}", 0, -1)]
        await ws.send_text(json.dumps({"type": "welcome", "server": SERVER, "history": past}))
        while True:
            text = await ws.receive_text()
            try:
                message = json.dumps(build_message(name, text, room, SERVER))
            except ValueError as e:
                REJECTED.inc()
                await ws.send_text(json.dumps({"type": "error", "error": str(e)}))
                continue
            await r.rpush(f"history:{room}", message)
            await r.ltrim(f"history:{room}", -HISTORY, -1)
            await r.publish(f"chat:{room}", message)
            MESSAGES.inc()
    except WebSocketDisconnect:
        pass
    finally:
        rooms[room].discard(ws)
        CONNECTED.dec()
