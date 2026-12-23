"""Local, experimental user-account transport. Never logs or saves the credential."""
import json
import threading
import urllib.request
import urllib.error
import urllib.parse
import socket
import ssl
import http.client
from roller import COMMANDS
from poller import SnapshotTracker

API = "https://discord.com/api/v10"
GATEWAY = "wss://gateway.discord.gg/?v=10&encoding=json"
# Keep the original v0.1 read-only request identity stable between app updates.
HTTP_USER_AGENT = "MudaeWatch/0.1"

class APIError(Exception):
    def __init__(self, code):
        self.code = code
        hints = {
            401: "credential rejected; confirm the locally entered credential is current",
            403: "access refused",
            429: "rate limited; wait before retrying",
        }
        hint = hints.get(code, "service unavailable" if 500 <= code < 600 else
                         "unexpected redirect refused" if 300 <= code < 400 else "")
        super().__init__(f"Discord returned HTTP {code}" + (f" — {hint}" if hint else ""))

class ConnectionIssue(Exception):
    """A deliberately sanitized explanation, safe for the UI."""

def safe_connection_message(error):
    if isinstance(error, (APIError, ConnectionIssue)):
        return str(error)
    # Never show raw exception strings or response bodies: they may include credentials.
    return "Unexpected local error (" + type(error).__name__ + "). No credential or response body was logged."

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
        self._polling = False
        self._poll_readable = set()
        self._opener = urllib.request.build_opener(NoRedirect())

    def request(self, path, method="GET", payload=None):
        # Same GET request path and headers as the original server loader.
        token = self._token
        if not token or any(ord(c) <= 32 or ord(c) >= 127 for c in token):
            raise ConnectionIssue("Credential contains whitespace or unsupported characters. Check the local field.")
        headers = {"Authorization": token, "User-Agent": HTTP_USER_AGENT, "Accept": "application/json"}
        if payload is None:
            req = urllib.request.Request(API + path, method=method, headers=headers)
        else:
            headers["Content-Type"] = "application/json"
            req = urllib.request.Request(API + path, data=json.dumps(payload).encode("utf-8"),
                                         method=method, headers=headers)
        try:
            with self._opener.open(req, timeout=12) as response:
                data = response.read()
        except urllib.error.HTTPError as e:
            raise APIError(e.code) from None
        except urllib.error.URLError as e:
            reason = e.reason
            if isinstance(reason, ssl.SSLCertVerificationError):
                msg = "Windows/Python could not verify Discord's TLS certificate. Check the date, certificate store or network."
            elif isinstance(reason, socket.gaierror):
                msg = "DNS lookup for Discord failed. Check your connection and DNS."
            elif isinstance(reason, (TimeoutError, socket.timeout)):
                msg = "Connection to Discord timed out (12 seconds)."
            elif isinstance(reason, ssl.SSLError):
                msg = "TLS connection to Discord failed."
            elif isinstance(reason, ConnectionRefusedError):
                msg = "The connection to Discord was refused."
            else:
                msg = "Network connection to Discord failed (" + type(reason).__name__ + ")."
            raise ConnectionIssue(msg) from None
        except (TimeoutError, socket.timeout):
            raise ConnectionIssue("Discord did not respond within 12 seconds.") from None
        except ssl.SSLError:
            raise ConnectionIssue("TLS connection to Discord failed.") from None
        except (http.client.HTTPException, OSError) as e:
            raise ConnectionIssue("Network/HTTP connection failed (" + type(e).__name__ + ").") from None
        if not data:
            return None
        try:
            return json.loads(data)
        except (ValueError, UnicodeError):
            raise ConnectionIssue("Discord returned a non-JSON response. The request may have been blocked or interrupted.") from None

    def guilds(self):
        result = self.request("/users/@me/guilds")
        if not isinstance(result, list):
            raise ConnectionIssue("Discord returned an unexpected server-list format.")
        valid = []
        for item in result:
            if isinstance(item, dict) and str(item.get("id", "")).isdigit():
                valid.append(dict(item, name=str(item.get("name") or "Unnamed server")))
        if result and not valid:
            raise ConnectionIssue("Discord returned server data without readable server identifiers.")
        return sorted(valid, key=lambda x: x["name"].casefold())

    def guild_channels(self, guild_id):
        if not str(guild_id).isdigit():
            raise ValueError("Invalid server identifier")
        result = self.request(f"/guilds/{guild_id}/channels")
        # Text or announcement channels, not DMs, voice, categories or forums.
        return sorted([c for c in (result or []) if c.get("type") in (0, 5)],
                      key=lambda c: (c.get("position", 0), c.get("name", "").casefold()))

    def is_ready(self):
        return self._ready.is_set() and not self._stop.is_set()

    def can_monitor(self, channel_id):
        return self.is_ready() and (not self._polling or str(channel_id) in self._poll_readable)

    def get_recent(self, channel_id):
        if not str(channel_id).isdigit():
            raise ValueError("Invalid channel identifier")
        result = self.request(f"/channels/{channel_id}/messages?limit=25")
        if not isinstance(result, list):
            raise ConnectionError("Invalid Discord response")
        return result

    def start_poll(self, guild_id, target_channel, event, status):
        """REST monitor: one request each second for a selected channel;
        two seconds per channel in all-channel mode. Requests never overlap.
        A rejected request is never retried automatically; inaccessible channels
        are skipped. Explicitly chosen channels must belong to the selected guild.
        """
        self._polling = True
        self._poll_readable.clear()
        self._ready.clear()
        tracker = SnapshotTracker()
        try:
            available = self.guild_channels(guild_id)
            channels = [str(c["id"]) for c in available if str(c.get("id", "")).isdigit()]
            if target_channel is not None:
                target_channel = str(target_channel)
                if target_channel not in channels:
                    status("Polling stopped: selected channel is not in this server.")
                    return
                channels = [target_channel]
            if not channels:
                status("Polling stopped: no text channels in this server.")
                return
            active = list(channels)
            interval = 1.0 if target_channel is not None else 2.0
            index = 0
            announced = False
            while active and not self._stop.is_set():
                cid = active[index % len(active)]
                try:
                    messages = self.get_recent(cid)
                except APIError as err:
                    if err.code in (403, 404):
                        active.remove(cid)
                        self._poll_readable.discard(cid)
                        if target_channel is not None:
                            status("Polling stopped: selected channel is not readable.")
                            return
                        if not self._poll_readable:
                            self._ready.clear()
                        if not active:
                            status("Polling stopped: no readable text channels.")
                            return
                        if self._stop.wait(interval):
                            return
                        continue
                    status(f"Polling stopped: Discord returned HTTP {err.code}; no automatic retry.")
                    return
                if self._stop.is_set():
                    return
                self._poll_readable.add(cid)
                self._ready.set()
                if not announced:
                    status(f"REST polling active • {len(active)} scheduled channel(s) • {interval:g}s per request")
                    announced = True
                for kind, data in tracker.events(messages, guild_id, cid):
                    if self._stop.is_set():
                        return
                    event(kind, data)
                index += 1
                if self._stop.wait(interval):
                    return
        except APIError as err:
            status(f"Polling stopped: Discord returned HTTP {err.code}.")
        except Exception:
            status("Polling stopped: connection or response failed.")
        finally:
            self._ready.clear()
            self._stop.set()
            status("Polling disconnected")

    def send_roll(self, channel_id, command):
        if not self.can_monitor(channel_id):
            return False
        if not str(channel_id).isdigit() or command not in COMMANDS:
            raise ValueError("Invalid channel or roll command")
        try:
            result = self.request(f"/channels/{channel_id}/messages", "POST",
                                  {"content": command, "allowed_mentions": {"parse": []}})
        except APIError as err:
            if err.code in (401, 403, 429):
                self.stop()
            raise
        # Some servers may accept the message but Mudae can still reject the roll.
        return bool(isinstance(result, dict) and result.get("id"))

    def react(self, channel_id, message_id, emoji):
        if not self.can_monitor(channel_id):
            return False
        if not (str(channel_id).isdigit() and str(message_id).isdigit()):
            raise ValueError("Invalid channel or message identifier")
        url_emoji = urllib.parse.quote(emoji, safe="")
        try:
            self.request(f"/channels/{channel_id}/messages/{message_id}/reactions/{url_emoji}/@me", "PUT")
        except APIError as err:
            if err.code in (401,403,429):
                self.stop()
            raise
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
        self._polling = False
        # Dependency installed on the user's machine; no credential is passed to pip.
        try:
            import websocket
        except ImportError:
            status("Disconnected — missing websocket-client. Run Start_Windows.bat.")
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
