"""REST snapshots of recent Mudae messages (no account credential handling)."""
import time
import json
from rules import MUDAE_ID

DISCORD_EPOCH = 1420070400000
RECENT_SECONDS = 30

def timestamp_ms(snowflake):
    try:
        return (int(snowflake) >> 22) + DISCORD_EPOCH
    except (TypeError, ValueError, OverflowError):
        return None

class SnapshotTracker:
    def __init__(self, started_ms=None):
        self.started_ms = int(time.time() * 1000) if started_ms is None else int(started_ms)
        self.observed = {}

    def events(self, messages, guild_id, channel_id, now_ms=None):
        now_ms = int(time.time() * 1000) if now_ms is None else int(now_ms)
        cutoff = max(self.started_ms, now_ms - RECENT_SECONDS * 1000)
        self.observed = {mid: (stamp, fp) for mid, (stamp, fp) in self.observed.items() if stamp >= cutoff}
        incoming = []
        for message in messages:
            if str((message.get("author") or {}).get("id")) != MUDAE_ID:
                continue
            mid = str(message.get("id") or "")
            stamp = timestamp_ms(mid)
            if stamp is None or not cutoff <= stamp <= now_ms + 5000:
                continue
            # Retain only Mudae's necessary message data, never unrelated messages.
            clean = {"id": mid, "author": message["author"], "content": message.get("content") or "",
                     "embeds": message.get("embeds") or [], "components": message.get("components") or [],
                     "reactions": message.get("reactions") or [], "mentions": message.get("mentions") or [], "timestamp": message.get("timestamp")}
            clean["id"] = mid
            clean["guild_id"] = str(guild_id)
            clean["channel_id"] = str(channel_id)
            incoming.append((stamp, mid, clean))
        out = []
        for stamp, mid, clean in sorted(incoming, key=lambda x: (x[0], x[1])):
            fp = json.dumps(clean, sort_keys=True, ensure_ascii=False)
            previous = self.observed.get(mid)
            if previous is not None and previous[1] == fp:
                continue
            self.observed[mid] = (stamp, fp)
            out.append(("MESSAGE_UPDATE" if previous else "MESSAGE_CREATE", clean))
        return out
