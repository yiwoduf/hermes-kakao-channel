"""Turn agent text into Kakao skill responses. Knows nothing about Hermes."""

from __future__ import annotations

import re
from collections.abc import Sequence

BUBBLE_CHARS = 900  # Kakao allows 1000
MAX_BUBBLES = 3
MAX_QUICK_REPLIES = 10
MAX_LABEL = 14
MAX_TEXT = BUBBLE_CHARS * MAX_BUBBLES

_MARKDOWN = (
    (re.compile(r"```[\w+-]*\n?(.*?)```", re.S), r"\1"),
    (re.compile(r"^#{1,6}\s+", re.M), ""),
    (re.compile(r"\*\*(.+?)\*\*"), r"\1"),
    (re.compile(r"\[([^\]]+)\]\((https?://[^\s)]+)\)"), r"\1 (\2)"),
)


def plain(text: str) -> str:
    """Drop the Markdown that KakaoTalk would show literally."""
    for pattern, replacement in _MARKDOWN:
        text = pattern.sub(replacement, text)
    return text.strip()


def verbatim(text: str) -> str:
    """Drop code fences only. A command must be shown exactly as it will run."""
    return "\n".join(line for line in text.splitlines() if line.strip() != "```").strip()


def split(text: str) -> tuple[list[str], str]:
    """Return at most three bubbles and the text that did not fit."""
    bubbles: list[str] = []
    while text and len(bubbles) < MAX_BUBBLES:
        cut = len(text)
        if cut > BUBBLE_CHARS:
            cut = text.rfind("\n", BUBBLE_CHARS // 2, BUBBLE_CHARS)
            cut = cut if cut > 0 else BUBBLE_CHARS
        bubbles.append(text[:cut].strip())
        text = text[cut:].strip()
    return bubbles, text


def response(bubbles: Sequence[str], buttons: Sequence[str] = ()) -> dict[str, object]:
    template: dict[str, object] = {"outputs": [{"simpleText": {"text": b}} for b in bubbles]}
    if buttons:
        template["quickReplies"] = [
            {"label": b[:MAX_LABEL], "action": "message", "messageText": b}
            for b in list(dict.fromkeys(buttons))[:MAX_QUICK_REPLIES]
        ]
    return {"version": "2.0", "template": template}


def acknowledgement(text: str) -> dict[str, object]:
    return {"version": "2.0", "useCallback": True, "data": {"text": text}}
