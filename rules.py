"""Parse visible Mudae character data independently of auto-claim decisions."""
from dataclasses import dataclass
import re
from typing import Any

MUDAE_ID = "432610292342587392"
_NUM = r"([0-9][0-9,\u00a0\u202f ]{0,15})"
_GEM = r"(?:<a?:kakera[a-z0-9_]*:\d+>|:kakera[a-z0-9_]*:|💎|\bkakera\b)"
KAKERA = re.compile(rf"(?i)(?<!\d)\*{{0,2}}{_NUM}\*{{0,2}}[ \t]*{_GEM}")
KAKERA_REVERSE = re.compile(rf"(?i){_GEM}[ \t]*[:=]?[ \t]*\*{{0,2}}{_NUM}")
WISH = re.compile(r"(?i)\b(?:wished\s+by|wish(?:es)?\s+(?:from|by|of|granted\s+to)|wish\s+granted|wishlist\s+(?:of|for)|(?:star|first)wish(?:es)?\s+(?:from|by))\b")
OWNED = re.compile(r"(?i)\b(?:belongs to|claimed by|married to|already claimed|already married|owned by)\b")
OWNER_NAME = re.compile(r"(?i)\b(?:belongs to|claimed by|married to|owned by)\s*[:—-]?\s*([^\n]+)")
RANK_CLAIM = re.compile(r"(?i)\b(?:claims?|claim\s+rank)\s*[:#]?[ \t]*#?[ \t]*([0-9][0-9,]*)\b")
RANK_LIKE = re.compile(r"(?i)\b(?:likes?|like\s+rank)\s*[:#]?[ \t]*#?[ \t]*([0-9][0-9,]*)\b")
HEARTS = {"❤️", "❤", "💖", "💗", "💓", "💕", "💞", "💘", "💝", "♥️", "♥", "🤍", "🩷", "🩵", "🖤", "💜", "💚", "💙", "💛", "🧡", "🤎"}
HEART_NAME = re.compile(r"(?i)^(?:heart|hearts|love|heart[_a-z0-9]+|[a-z0-9_]+heart)$")

def heart_emoji(value: dict[str, Any]) -> str | None:
    name = str(value.get("name") or "")
    if value.get("id") and HEART_NAME.fullmatch(name):
        return name + ":" + str(value["id"])
    return name if name in HEARTS else None

def strip_markdown(text: str) -> str:
    text = re.sub(r"\[([^\]]+)\]\([^\)]+\)", r"\1", text or "")
    return re.sub(r"\*|__|~~|`", "", text).strip()

def normal_name(text: str) -> str:
    return " ".join(strip_markdown(text).casefold().split())

def number(match):
    digits = re.sub(r"[^0-9]", "", match.group(1))
    return int(digits) if digits else None

def visible_mentions(text, mentions):
    names = {str(x.get("id")): str((x.get("member") or {}).get("nick") or x.get("global_name") or x.get("username") or "")
             for x in mentions if isinstance(x, dict)}
    return re.sub(r"<@!?(\d+)>", lambda m: "@" + (names.get(m.group(1)) or m.group(1)), text)

@dataclass(frozen=True)
class Roll:
    name: str
    kakera: int | None
    wished: bool
    owned: bool
    emoji: str | None
    button: bool
    series: str | None = None
    claims_rank: int | None = None
    likes_rank: int | None = None
    wished_by: str | None = None
    owner: str | None = None
    image_url: str | None = None
    visible_text: str = ""
    embed_index: int = 0

def _series(description, fields, name):
    for field in fields:
        if normal_name(str(field.get("name") or "")).rstrip(":") in ("series", "origin", "source", "anime", "game"):
            value = strip_markdown(str(field.get("value") or ""))
            if value:
                return value
    for line in description.splitlines():
        value = strip_markdown(line)
        if not value or normal_name(value)==normal_name(name):
            continue
        if KAKERA.search(value) or KAKERA_REVERSE.search(value) or RANK_CLAIM.search(value) or RANK_LIKE.search(value) or WISH.search(value) or OWNED.search(value):
            continue
        if re.fullmatch(r"[\d., ]+",value) or re.match(r"(?i)^(?:<a?:|https?://|claimable|unclaimed|kakera|keys?\b|status\b|rank\b)", value):
            continue
        return re.sub(r"(?i)^(?:series|origin)\s*:\s*", "", value).strip() or None
    return None

def parse_characters(message: dict[str, Any]) -> list[Roll]:
    if str((message.get("author") or {}).get("id")) != MUDAE_ID:
        return []
    embeds = message.get("embeds") or []
    mentions = message.get("mentions") or []
    emojis = [heart_emoji(r.get("emoji") or {}) for r in message.get("reactions") or []]
    emoji = next((e for e in emojis if e), None)
    buttons = [c for row in message.get("components") or [] for c in row.get("components") or []]
    button = any(c.get("type") == 2 and not c.get("disabled", False) and
                 (heart_emoji(c.get("emoji") or {}) or re.search(r"(?i)\bclaim\b", str(c.get("label") or ""))) for c in buttons)
    parsed=[]
    for index, embed in enumerate(embeds):
        if not isinstance(embed, dict):
            continue
        fields = [f for f in (embed.get("fields") or []) if isinstance(f, dict)]
        raw_desc=str(embed.get("description") or "")
        author_name=strip_markdown(str((embed.get("author") or {}).get("name") or ""))
        title=strip_markdown(str(embed.get("title") or ""))
        name = author_name if author_name and author_name.casefold() not in ("mudae", "waifuroulette") else title
        if not name:
            # Mudae can put the character's bold name in the description.
            match_name=re.match(r"\s*\*\*([^\n*]+)\*\*",raw_desc)
            name=strip_markdown(match_name.group(1)) if match_name else ""
        if not name or re.match(r"(?i)^(?:wishlist|your harem|harem of|top characters|server settings|rolls left|timersup|help commands)\b",name):
            continue
        desc="\n".join([raw_desc,*[f"{f.get('name','')}: {f.get('value','')}" for f in fields]])
        full="\n".join([str(message.get("content") or ""),desc,str((embed.get("footer") or {}).get("text") or "")])
        plain=strip_markdown(full)
        # Parse value only from this individual embed, not the message-wide wish text.
        value_match=KAKERA.search(desc) or KAKERA_REVERSE.search(desc)
        value=number(value_match) if value_match else None
        claims=RANK_CLAIM.search(strip_markdown(desc))
        likes=RANK_LIKE.search(strip_markdown(desc))
        wished=bool(WISH.search(plain))
        owned=bool(OWNED.search(plain))
        image=(embed.get("image") or embed.get("thumbnail") or {})
        image_url=image.get("url") or image.get("proxy_url")
        series=_series(raw_desc,fields,name)
        # An illustrated name + series is sufficient to display; values/control
        # are not required. Rank or visible kakera also supports image-less rolls.
        if not (image or value is not None or claims or likes or ((emoji or button) and series)):
            continue
        owner_match=OWNER_NAME.search(plain)
        owner=visible_mentions(owner_match.group(1).strip(),mentions) if owner_match else None
        wish_lines=[visible_mentions(line.strip(),mentions) for line in plain.splitlines() if WISH.search(line)]
        wished_by="; ".join(wish_lines) if wish_lines else None
        parsed.append(Roll(name,value,wished,owned,emoji,button,series,
                           number(claims) if claims else None,number(likes) if likes else None,
                           wished_by,owner,image_url,visible_mentions(full,mentions),index))
    return parsed

def parse_roll(message: dict[str, Any]) -> Roll | None:
    characters=parse_characters(message)
    return characters[0] if characters else None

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
