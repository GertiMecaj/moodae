"""Local, experimental user-account transport. Never logs or saves the credential."""
import json
import threading
import urllib.request
import urllib.error
import urllib.parse
from roller import COMMANDS

API = "https://discord.com/api/v10"
GATEWAY = "wss://gateway.discord.gg/?v=10&encoding=json"

class APIError(Exception):
    def __init__(self, code):
        self.code = code
        super().__init__(f"Discord returned HTTP {code}")

class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise urllib.error.HTTPError(req.full_url, code, "Redirect refused", headers, fp)

class DiscordLink:
    def __init__(self, token):
        self._token = token
        self._stop = threading.Event()
        self._ready = threading.Event()
        self._socket = None
        self._seq = None
        self._send_lock = threading.Lock()
        self._opener = urllib.request.build_opener(NoRedirect())

    def request(self, path, method="GET", payload=None):
        body = json.dumps(payload).encode("utf-8") if payload is not None else None
        headers = {"Authorization": self._token, "User-Agent": "MudaeWatch/0.2",
                   "Accept": "application/json"}
        if body is not None:
            headers["Content-Type"] = "application/json"
        req = urllib.request.Request(API + path, data=body, method=method, headers=headers)
        try:
            with self._opener.open(req, timeout=12) as response:
                data = response.read()
                return json.loads(data) if data else None
        except urllib.error.HTTPError as e:
            raise APIError(e.code) from None
        except (urllib.error.URLError, TimeoutError):
            raise ConnectionError("Could not reach Discord") from None

    def guilds(self):
        result = self.request("/users/@me/guilds")
        return sorted(result or [], key=lambda x: x.get("name", "").casefold())

    def guild_channels(self, guild_id):
        if not str(guild_id).isdigit():
            raise ValueError("Invalid server identifier")
        result = self.request(f"/guilds/{guild_id}/channels")
        # Text or announcement channels, not DMs, voice, categories or forums.
        return sorted([c for c in (result or []) if c.get("type") in (0, 5)],
                      key=lambda c: (c.get("position", 0), c.get("name", "").casefold()))

    def is_ready(self):
        return self._ready.is_set() and not self._stop.is_set()

    def send_roll(self, channel_id, command):
        if not self.is_ready():
            return False
        if not str(channel_id).isdigit() or command not in COMMANDS:
            raise ValueError("Invalid channel or roll command")
        result = self.request(f"/channels/{channel_id}/messages", "POST",
                              {"content": command, "allowed_mentions": {"parse": []}})
        # Some servers may accept the message but Mudae can still reject the roll.
        return bool(isinstance(result, dict) and result.get("id"))

    def react(self, channel_id, message_id, emoji):
        if self._stop.is_set():
            return False
        if not (str(channel_id).isdigit() and str(message_id).isdigit()):
            raise ValueError("Invalid channel or message identifier")
        url_emoji = urllib.parse.quote(emoji, safe="")
        self.request(f"/channels/{channel_id}/messages/{message_id}/reactions/{url_emoji}/@me", "PUT")
        return True

    def stop(self):
        self._ready.clear()
        self._stop.set()
        if self._socket:
            try:
                self._socket.close()
            except Exception:
                pass

    def start(self, event, status):
        # Dependency installed on the user's machine; no credential is passed to pip.
        try:
            import websocket
        except ImportError:
            status("Missing websocket-client. Run Start_Windows.bat or install requirements.txt.")
            return
        self._ready.clear()

        def send(payload):
            with self._send_lock:
                if not self._stop.is_set() and self._socket:
                    self._socket.send(json.dumps(payload))

        def heartbeat(interval):
            # Stop on unexpected errors; do not loop reconnect or evade restrictions.
            while not self._stop.wait(interval):
                try:
                    send({"op": 1, "d": self._seq})
                except Exception:
                    return

        def on_message(ws, raw):
            try:
                packet = json.loads(raw)
                op = packet.get("op")
                if packet.get("s") is not None:
                    self._seq = packet["s"]
                if op == 10:
                    interval = packet["d"]["heartbeat_interval"] / 1000
                    send({"op": 2, "d": {"token": self._token, "intents": 34305,
                        "properties": {"os": "desktop", "browser": "MudaeWatch", "device": "MudaeWatch"}}})
                    threading.Thread(target=heartbeat, args=(interval,), daemon=True).start()
                elif op == 1:
                    send({"op": 1, "d": self._seq})
                elif op in (7, 9):
                    status("Discord requested reconnect or rejected session; stopped. Reconnect manually if appropriate.")
                    self.stop()
                elif op == 0:
                    kind = packet.get("t")
                    if kind == "READY":
                        self._ready.set()
                        status("Gateway connected")
                    elif kind in ("MESSAGE_CREATE", "MESSAGE_UPDATE", "MESSAGE_REACTION_ADD", "MESSAGE_DELETE"):
                        event(kind, packet.get("d") or {})
            except Exception:
                status("Gateway message could not be processed")

        def on_error(ws, error):
            self._ready.clear()
            status("Gateway error (details withheld to protect credentials)")

        def on_close(ws, code, reason):
            self._ready.clear()
            self._stop.set()
            message = "Disconnected" + (f" (code {code})" if code else "")
            if code == 4003:
                message += " — session not authenticated"
            elif code == 4004:
                message += " — authentication failed"
            status(message)

        self._socket = websocket.WebSocketApp(GATEWAY, on_message=on_message,
                          on_error=on_error, on_close=on_close)
        try:
            self._socket.run_forever()
        except Exception:
            status("Connection failed")
        finally:
            self._ready.clear()
            self._stop.set()
            self._socket = None
            # The UI releases this object when disconnecting; token never written to disk.
