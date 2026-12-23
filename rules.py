"""Pure roll parsing, filtering and safety checks."""
from dataclasses import dataclass
import re
from typing import Any

MUDAE_ID = "432610292342587392"
KAKERA = re.compile(r"(?i)(?:\*{0,2})([0-9][0-9, ]{0,12})(?:\*{0,2})\s*(?:<a?:kakera(?:[a-z0-9_]*)?:\d+>|kakera\b|💎)")
KAKERA_REVERSE = re.compile(r"(?i)\bkakera\s*[:=]\s*\*{0,2}([0-9][0-9, ]{0,12})")
WISH = re.compile(r"(?i)\b(?:wished\s+by|wish(?:es)?\s+(?:from|by|of|granted\s+to)|wish\s+granted|wishlist\s+(?:of|for)|(?:star|first)wish(?:es)?\s+(?:from|by))\b")
OWNED = re.compile(r"(?i)\b(?:belongs to|claimed by|married to|already claimed|already married|owned by)\b")
HEARTS = {"❤️", "❤", "💖", "💗", "💓", "💕", "💞", "💘", "💝", "♥️", "♥", "🤍", "🩷", "🩵", "🖤", "💜", "💚", "💙", "💛", "🧡", "🤎"}
HEART_NAME = re.compile(r"(?i)^(?:heart|hearts|love|heart[_a-z0-9]+|[a-z0-9_]+heart)$")

def heart_emoji(value: dict[str, Any]) -> str | None:
    name = str(value.get("name") or "")
    if value.get("id") and HEART_NAME.fullmatch(name):
        return name + ":" + str(value["id"])
    return name if name in HEARTS else None

def strip_markdown(text: str) -> str:
    return re.sub(r"[*_`]", "", text or "").strip()

def normal_name(text: str) -> str:
    return " ".join(strip_markdown(text).casefold().split())

def number(match):
    return int(re.sub(r"[^0-9]", "", match.group(1)))

@dataclass(frozen=True)
class Roll:
    name: str
    kakera: int | None
    wished: bool
    owned: bool
    emoji: str | None
    button: bool

def parse_roll(message: dict[str, Any]) -> Roll | None:
    if str(message.get("author", {}).get("id")) != MUDAE_ID:
        return None
    embeds = message.get("embeds") or []
    if not embeds:
        return None
    for embed in embeds:
        name = strip_markdown(str((embed.get("author") or {}).get("name") or embed.get("title") or ""))
        if not name or not (embed.get("image") or embed.get("thumbnail")):
            continue
        fields = embed.get("fields") or []
        desc = "\n".join([
            str(embed.get("description") or ""),
            *[f"{f.get('name','')}: {f.get('value','')}" for f in fields],
        ])
        full = "\n".join([str(message.get("content") or ""), desc,
                         str((embed.get("footer") or {}).get("text") or "")])
        match = KAKERA.search(desc) or KAKERA_REVERSE.search(desc)
        value = number(match) if match else None
        wished = bool(WISH.search(full))
        owned = bool(OWNED.search(full))
        emojis = [heart_emoji(r.get("emoji") or {}) for r in message.get("reactions") or []]
        emoji = next((e for e in emojis if e), None)
        buttons = [c for row in message.get("components") or [] for c in row.get("components") or []]
        button = any(c.get("type") == 2 and (heart_emoji(c.get("emoji") or {}) or re.search(r"(?i)\bclaim\b", str(c.get("label") or ""))) for c in buttons)
        # Character information messages can look like rolls. Require at least a value,
        # wish marker, or visible claim control, and never auto-act without a heart.
        if value is not None or wished or emoji or button:
            return Roll(name, value, wished, owned, emoji, button)
    return None

def match_reason(roll: Roll, threshold: int, wishes: set[str], public_wishes: bool=True) -> str | None:
    if roll.owned:
        return None
    reasons = []
    if roll.kakera is not None and roll.kakera > threshold:
        reasons.append(f"{roll.kakera:,} kakera > {threshold:,}")
    if public_wishes and roll.wished:
        reasons.append("public wish")
    if normal_name(roll.name) in wishes:
        reasons.append("local wishlist")
    return " + ".join(reasons) or None
