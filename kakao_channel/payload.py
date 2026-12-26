"""Parse Kakao's skill request. Knows nothing about Hermes."""

from __future__ import annotations

import hashlib
import time
from dataclasses import dataclass
from urllib.parse import urlsplit


@dataclass(frozen=True, slots=True)
class SkillRequest:
    user_id: str
    text: str
    callback_url: str | None
    message_id: str


def is_kakao_url(url: str) -> bool:
    """Only HTTPS on kakao.com, so a forged request cannot make us call another host."""
    try:
        parts = urlsplit(url)
        host, port = parts.hostname or "", parts.port
    except ValueError:
        return False
    return (
        parts.scheme == "https"
        and parts.username is None
        and port in (None, 443)
        and (host == "kakao.com" or host.endswith(".kakao.com"))
    )


def parse(body: object) -> SkillRequest:
    """Raise ValueError when a required field is missing."""
    try:
        request = body["userRequest"]  # type: ignore[index]
        user_id, text = request["user"]["id"], request["utterance"]
        callback = request.get("callbackUrl") or None
    except (KeyError, TypeError, AttributeError) as exc:
        raise ValueError("not a Kakao skill request") from exc
    if not isinstance(user_id, str) or not user_id or not isinstance(text, str):
        raise ValueError("not a Kakao skill request")
    if callback is not None and not (isinstance(callback, str) and is_kakao_url(callback)):
        raise ValueError("unexpected callback host")
    seed = callback or f"{time.time_ns()}:{user_id}"
    message_id = hashlib.sha256(seed.encode()).hexdigest()[:32]
    return SkillRequest(user_id, text.strip(), callback, message_id)
