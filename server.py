"""Element Zero v0.13 WebSocket multiplayer relay for Render."""

import asyncio
import json
import os
import secrets

from aiohttp import WSMsgType, web

rooms = {}
clients = {}


async def send(ws, payload):
    await ws.send_str(json.dumps(payload))


async def broadcast(code, payload):
    for ws in list(rooms.get(code, {}).get("players", [])):
        try:
            await send(ws, payload)
        except Exception:
            pass


async def announce(code, message=""):
    room = rooms.get(code)
    if room:
        await broadcast(code, {
            "type": "room_update",
            "room": code,
            "members": [
                {
                    "name": clients[w]["name"],
                    "ready": clients[w]["ready"]
                }
                for w in room["players"]
            ],
            "message": message
        })


async def leave(ws):
    data = clients.get(ws)
    if not data:
        return

    code = data["room"]

    if code in rooms:
        players = rooms[code]["players"]

        if ws in players:
            players.remove(ws)

        if not players:
            del rooms[code]
        else:
            for w in players:
                clients[w]["ready"] = False
            await announce(code, "A player left the room.")

    data["room"] = ""
    data["ready"] = False


def health_response():
    return web.Response(
        text="Element Zero lobby server OK",
        content_type="text/plain"
    )


async def handler(request):
    ws = web.WebSocketResponse(max_msg_size=16384, heartbeat=20)
    upgrade = request.headers.get("Upgrade", "").lower() == "websocket"
    if not ws.can_prepare(request).ok:
        if upgrade:
            print(
                f"Rejected WebSocket upgrade: method={request.method} "
                f"path={request.path}",
                flush=True
            )
            return web.Response(status=400, text="Invalid WebSocket handshake")
        return health_response()

    await ws.prepare(request)
    print("WebSocket connection accepted", flush=True)
    clients[ws] = {
        "room": "",
        "name": "Player",
        "ready": False
    }

    try:
        async for message in ws:
            if message.type == WSMsgType.ERROR:
                break
            if message.type not in (WSMsgType.TEXT, WSMsgType.BINARY):
                continue

            try:
                packet = json.loads(message.data)
                if not isinstance(packet, dict):
                    continue
            except (ValueError, TypeError):
                await send(ws, {
                    "type": "error",
                    "message": "Invalid JSON"
                })
                continue

            kind = packet.get("type")

            if kind == "leave_room":
                await leave(ws)
                await send(ws, {
                    "type": "room_update",
                    "room": "",
                    "members": [],
                    "message": "Left room."
                })

            elif kind == "create_room":
                await leave(ws)

                code = secrets.token_hex(3).upper()
                while code in rooms:
                    code = secrets.token_hex(3).upper()

                clients[ws].update(
                    name=str(packet.get("name", "Player"))[:24],
                    room=code
                )

                rooms[code] = {"players": [ws]}

                await send(ws, {"type": "slot", "slot": 1})
                await announce(
                    code,
                    "Room created. Share the code with a friend."
                )

            elif kind == "join_room":
                code = str(packet.get("room", "")).strip().upper()

                if code not in rooms or len(rooms[code]["players"]) >= 2:
                    await send(ws, {
                        "type": "error",
                        "message": "Room not found or full."
                    })
                    continue

                await leave(ws)

                clients[ws].update(
                    name=str(packet.get("name", "Player"))[:24],
                    room=code
                )

                rooms[code]["players"].append(ws)

                await send(ws, {"type": "slot", "slot": 2})
                await announce(
                    code,
                    "Two players connected. Mark ready."
                )

            elif kind == "ready":
                code = clients[ws]["room"]

                if not code or code not in rooms:
                    await send(ws, {
                        "type": "error",
                        "message": "Join a room first."
                    })
                    continue

                clients[ws]["ready"] = bool(
                    packet.get("ready", False)
                )

                await announce(code)

                players = rooms[code]["players"]

                if (
                    len(players) == 2
                    and all(clients[p]["ready"] for p in players)
                ):
                    for idx, player in enumerate(players):
                        await send(player, {
                            "type": "match_ready",
                            "slot": idx + 1,
                            "message": "Match starting!"
                        })

            elif kind == "gameplay":
                code = clients[ws]["room"]

                if code in rooms and len(rooms[code]["players"]) == 2:
                    players = rooms[code]["players"]
                    slot = players.index(ws) + 1

                    if (
                        (packet.get("kind") == "input" and slot == 2)
                        or
                        (packet.get("kind") == "snapshot" and slot == 1)
                    ):
                        payload = dict(packet)
                        payload["slot"] = slot

                        for other in players:
                            if other != ws:
                                await send(other, payload)

            else:
                await send(ws, {
                    "type": "error",
                    "message": "Unknown command."
                })

    finally:
        print(
            f"WebSocket connection closed: code={ws.close_code} "
            f"exception={ws.exception()!r}",
            flush=True
        )
        await leave(ws)
        clients.pop(ws, None)

    return ws


async def health_check(_request):
    return health_response()


async def main():
    port = int(os.environ.get("PORT", "8765"))

    app = web.Application()
    app.router.add_get("/", handler)
    app.router.add_get("/health", health_check)
    runner = web.AppRunner(app)
    await runner.setup()
    site = web.TCPSite(runner, "0.0.0.0", port)
    await site.start()
    try:
        print(
            f"Element Zero lobby relay listening on port {port}",
            flush=True
        )
        await asyncio.Future()
    finally:
        await runner.cleanup()


if __name__ == "__main__":
    asyncio.run(main())
