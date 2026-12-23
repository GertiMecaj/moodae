"""Minimal command provenance for distinguishing character lookups from rolls.
Only command category, message ID and channel ID are retained; not chat text.
"""
import re
from collections import defaultdict, deque

ROLL_COMMANDS={"w","h","m","wa","ha","ma","wg","hg","mg","waifu","husbando","marry"}
INFO_COMMANDS={"top","mm","mymarry","wishlist","wl","profile","pr","firstmarry",
               "firstwish","wish","wishseries","left","topserv","ts","fn","fnall"}

def command_kind(text, *, bare=False):
    text=str(text or "").strip()
    if not bare:
        if not text.startswith(("$","/")):
            return None
        text=text[1:]
    parts=text.lower().split()
    if not parts:
        return None
    command=parts[0]
    if command in ROLL_COMMANDS and len(parts)==1:
        return "roll"
    if command.startswith("im") or command.startswith("infomarry") or command in INFO_COMMANDS:
        return "lookup"
    return None

def snowflake(value):
    try:
        return int(str(value))
    except (TypeError,ValueError,OverflowError):
        return None

class CommandContext:
    def __init__(self):
        self.by_channel=defaultdict(lambda:deque(maxlen=40))

    def remember(self,message,channel_id):
        kind=command_kind(message.get("content"))
        mid=snowflake(message.get("id"))
        if not kind or mid is None:
            return
        records=self.by_channel[str(channel_id)]
        if not any(item[0]==mid for item in records):
            records.append((mid,kind))

    def evidence(self,message,channel_id):
        # Direct references / named application-command metadata are authoritative.
        ref=message.get("referenced_message") or {}
        kind=command_kind(ref.get("content"))
        if kind:
            return kind,"Referenced command"
        for field in ("interaction","interaction_metadata"):
            item=message.get(field) or {}
            kind=command_kind(item.get("name") or item.get("command_name"),bare=True)
            if kind:
                return kind,"Application command"
        ref_id=snowflake((message.get("message_reference") or {}).get("message_id"))
        records=self.by_channel.get(str(channel_id),())
        if ref_id is not None:
            match=next((k for m,k in records if m==ref_id),None)
            if match:
                return match,"Referenced command ID"
        mid=snowflake(message.get("id"))
        if mid is None:
            return None,None
        # Only infer from preceding commands in a short interval. If a roll and
        # lookup are interleaved, do not guess which generated the response.
        window=8000 << 22
        candidates={k for prior,k in records if 0<mid-prior<=window}
        if len(candidates)==1:
            return next(iter(candidates)),"Recent unambiguous command"
        return None,None

def classify_character(message, roll):
    kind=message.get("_moodae_kind")
    if kind=="lookup":
        return "Lookup"
    if kind=="roll":
        return "Roll"
    if roll.emoji or roll.button:
        return "Roll"
    return "Unverified"

DEFAULT_CLAIM_HEART = "💖"

def claim_reaction(message, roll):
    """Use an existing heart, or add the standard heart to a confirmed text roll.
    Never infer eligibility from character information alone or a claim button.
    """
    if classify_character(message,roll)!="Roll" or roll.owned:
        return None
    if roll.emoji:
        return roll.emoji
    if not roll.button and message.get("_moodae_kind")=="roll":
        return DEFAULT_CLAIM_HEART
    return None

def claimable_character(message, roll):
    # Button-only rolls are recognized, but remain manual.
    return classify_character(message,roll)=="Roll" and not roll.owned and bool(claim_reaction(message,roll) or roll.button)
