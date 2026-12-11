# Element Zero multiplayer server

A small WebSocket relay for online 1v1 matches. Render deployment is configured in `render.yaml`; create a Render Blueprint from this repository to provision the web service. Render supplies the `PORT` environment variable, and the server binds to it. The `/health` endpoint is used for Render health checks.

## Connect from Godot

After deploying, set the game’s WebSocket URL to `wss://<your-render-service>.onrender.com` (replace the hostname with the one shown by Render). Use `wss://` for a game or Godot web editor running in a browser; browser pages served over HTTPS cannot connect to an insecure `ws://` endpoint. Render terminates TLS and supports the WebSocket upgrade on the service URL. For local development, use `ws://localhost:8765`.

Godot 4’s `WebSocketPeer` can connect and poll the socket like this:

```gdscript
var socket := WebSocketPeer.new()

func connect_to_server(url: String) -> Error:
    return socket.connect_to_url(url)

func _process(_delta: float) -> void:
    socket.poll()
    while socket.get_available_packet_count() > 0:
        var message = JSON.parse_string(socket.get_packet().get_string_from_utf8())
        if message != null:
            handle_server_message(message)

func send_message(message: Dictionary) -> Error:
    return socket.send_text(JSON.stringify(message))
```

Send JSON objects with a `type` field. The room flow is:

- Create a room: `{ "type": "create_room", "name": "Player 1" }`
- Join a room: `{ "type": "join_room", "room": "ABC123", "name": "Player 2" }`
- Mark ready: `{ "type": "ready", "ready": true }`

The server responds with `slot`, `room_update`, and `match_ready` messages. Once both players are ready, gameplay messages are relayed between them: slot 2 may send `{ "type": "gameplay", "kind": "input", ... }`, and slot 1 may send `{ "type": "gameplay", "kind": "snapshot", ... }`. The relay adds the sender’s `slot` to forwarded messages. `leave_room` leaves the current room, and server-side errors use the `error` message type.
