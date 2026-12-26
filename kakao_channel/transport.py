"""The Hermes side: map Kakao requests to Inbound and Outbound to deliveries."""

from __future__ import annotations

import logging
from typing import Literal

from hermes_sdk.platform import (
    Authorized,
    ChatInfo,
    Dispatch,
    Inbound,
    Outbound,
    Receipt,
    ReportFailure,
)

from .delivery import Delivery, Send, Store
from .payload import SkillRequest
from .server import Server
from .settings import Settings

log = logging.getLogger(__name__)

ALIASES = {"새 대화": "/new", "중지": "/stop"}
BLOCKED_COMMANDS = (["/yolo"],)  # turns approvals off; too risky from a phone
UNAUTHORIZED_BUDGET = 3.0  # time for Hermes to send a pairing code, if pairing is on


class KakaoTransport:
    def __init__(self, settings: Settings, store: Store) -> None:
        self._settings = settings
        self._store = store
        self._delivery = Delivery(store, settings.texts)
        self._server: Server | None = None
        self._dispatch: Dispatch | None = None
        self._authorized: Authorized | None = None

    async def connect(self, dispatch: Dispatch, *, report_failure: ReportFailure,
                      is_reconnect: bool, authorized: Authorized) -> bool:
        self._dispatch, self._authorized = dispatch, authorized
        self._delivery = Delivery(self._store, self._settings.texts)
        server = Server(self._settings, self._receive)
        try:
            await server.start()
        except OSError as exc:
            await report_failure(f"cannot listen on port {self._settings.port}: {exc.strerror}",
                                 retryable=True)
            return False
        self._server = server
        return True

    async def disconnect(self) -> None:
        if self._server is not None:
            await self._delivery.close()
            await self._server.stop()
            self._server = None
        self._dispatch = self._authorized = None

    async def send(self, message: Outbound) -> Receipt:
        if message.payload is not None:
            return Receipt(False, error="KakaoTalk Channel sends text only", never_sent=True)
        if message.interim:
            return Receipt(False, error="progress is not sent to KakaoTalk", permanent=True)
        if self._server is None:
            return Receipt(False, error="not connected", never_sent=True)
        self._delivery.deliver(message.chat_id, message.text, message.reply_to)
        # Accepted, not yet delivered: the outbox finishes it even if the callback fails.
        return Receipt(False, final=False)

    async def get_chat_info(self, chat_id: str) -> ChatInfo:
        return ChatInfo("KakaoTalk", "dm")

    async def processing_started(self, chat_id: str, message_id: str | None) -> None:
        if message_id:
            self._delivery.started(chat_id, message_id)

    async def processing_finished(self, chat_id: str, message_id: str | None,
                                  outcome: Literal["success", "failure", "cancelled"]) -> None:
        if message_id:
            self._delivery.finished(chat_id, message_id)

    async def _receive(self, skill: SkillRequest, send: Send, budget: float) -> bool:
        if self._dispatch is None or self._authorized is None:
            return False
        chat_id, texts = skill.user_id, self._settings.texts
        allowed = await self._authorized(skill.user_id)
        if not allowed:
            budget = min(budget, UNAUTHORIZED_BUDGET)
        if not self._delivery.open(chat_id, skill.message_id, send, budget, quiet=not allowed):
            return False
        text = ALIASES.get(skill.text, skill.text)
        if allowed and text == texts.fetch:
            self._delivery.fetch(chat_id, skill.message_id)
            return True
        if text.lower().split(maxsplit=1)[:1] in BLOCKED_COMMANDS:
            self._delivery.deliver(chat_id, texts.blocked, skill.message_id)
            return True
        kind: Literal["text", "command"] = "command" if text.startswith("/") else "text"
        await self._dispatch(Inbound(
            chat_id=chat_id, user_id=skill.user_id, text=text,
            message_id=skill.message_id, kind=kind))
        return True
