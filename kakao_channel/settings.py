"""Validated settings. Knows nothing about Hermes."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

DEFAULT_PORT = 8647
MIN_SECRET = 32


@dataclass(frozen=True, slots=True)
class Texts:
    waiting: str = "잠시만요 🙏"
    fetch: str = "답변 받기"
    late: str = (
        "작업이 길어지고 있습니다. '답변 받기'를 눌러 두시면 끝나는 대로 여기로 보내드리겠습니다."
    )
    nothing: str = "기다리는 답변이 없습니다."
    already_sent: str = "답변을 이미 보내드렸습니다."
    private: str = "비공개 봇입니다."
    blocked: str = "이 명령은 카카오톡에서 사용할 수 없습니다."


@dataclass(frozen=True, slots=True)
class Settings:
    secret: str
    host: str = "127.0.0.1"
    port: int = DEFAULT_PORT
    path: str = "/kakao/skill"
    callback_budget: float = 270.0  # Kakao's documented limit is 300 s
    texts: Texts = Texts()

    def __post_init__(self) -> None:
        if len(self.secret) < MIN_SECRET:
            raise ValueError(f"KAKAO_CHANNEL_SECRET needs at least {MIN_SECRET} characters")
        if not 0 < self.port < 65536:
            raise ValueError("port must be between 1 and 65535")
        if not self.path.startswith("/"):
            raise ValueError("path must start with /")
        if not 5 <= self.callback_budget <= 290:
            raise ValueError("callback_budget must be between 5 and 290 seconds")


def load(secret: str | None, port: str | None, extra: Mapping[str, object]) -> Settings:
    """Environment values win over ``platforms.kakao_channel.extra``."""
    return Settings(
        secret=secret or "",
        host=str(extra.get("host") or "127.0.0.1"),
        port=int(str(port or extra.get("port") or DEFAULT_PORT)),
        path=str(extra.get("path") or "/kakao/skill"),
        callback_budget=float(str(extra.get("callback_budget") or 270)),
    )
