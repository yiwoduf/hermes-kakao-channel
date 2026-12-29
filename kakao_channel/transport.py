"""The Hermes side: map Kakao requests to Inbound and Outbound to deliveries."""

from __future__ import annotations

import asyncio
import logging
import time
from collections.abc import Callable, Coroutine
from typing import Literal

from aiohttp import ClientError
from hermes_sdk.platform import (
    ApprovalCard,
    Attachment,
    Authorized,
    ChatInfo,
    ClarifyCard,
    Dispatch,
    Inbound,
    Outbound,
    Receipt,
    ReportFailure,
)
from hermes_sdk.services import MediaService

from . import render
from .approvals import Approvals, Prompt
from .delivery import Delivery, Notice, Send, Store
from .payload import SkillRequest
from .server import Server
from .settings import Settings

log = logging.getLogger(__name__)

ALIASES = {"새 대화": "/new", "중지": "/stop"}
BLOCKED_COMMANDS = (["/yolo"], ["/approvals"])  # can turn approvals off
UNAUTHORIZED_BUDGET = 3.0  # time for Hermes to send a pairing code, if pairing is on
PHOTO_LIMIT = 20 * 1024 * 1024
Resolve = Callable[[Prompt, str, str], bool]  # (prompt, choice, user ID) -> was it still open?
ACCEPTED = Receipt(False, final=False)  # not delivered yet; the plugin finishes it
RELOAD_SECONDS = 2.0  # Hermes needs under a second to load the plugins again
DRAIN_SECONDS = 300.0  # let a running answer finish before reconnecting
NOTICE_DELAY = 0.7  # Kakao needs our acknowledgement before the callback


class KakaoTransport:
    def __init__(self, settings: Settings, store: Store, approvals: Approvals,
                 resolve: Resolve, media: MediaService) -> None:
        self._settings, self._store = settings, store
        self._approvals, self._resolve, self._media = approvals, resolve, media
        self._delivery = Delivery(store, settings.texts)
        self._server: Server | None = None
        self._dispatch: Dispatch | None = None
        self._authorized: Authorized | None = None
        self._full_commands: dict[str, str] = {}
        self._confirming: set[str] = set()
        self._tasks: set[asyncio.Task[None]] = set()
        self._wake = asyncio.Event()
        self._ended = False
        self._loop: asyncio.AbstractEventLoop | None = None

    # ---- connection ----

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
        self._loop = asyncio.get_running_loop()
        if self._ended:  # unloaded before we were connected
            self._wake.set()
        self._spawn(self._watch(report_failure))
        return True

    def _store_alive(self) -> bool:
        """Hermes cuts off our services when it reloads plugins, yet keeps us running."""
        try:
            self._store.get("alive")
        except RuntimeError:
            return False
        return True

    def services_ended(self) -> None:
        """Hermes is unloading the plugin that made us. Called from any thread."""
        self._ended = True
        if self._loop is not None and not self._loop.is_closed():
            self._loop.call_soon_threadsafe(self._wake.set)

    async def _watch(self, report_failure: ReportFailure) -> None:
        """Ask Hermes for a new transport, with working services, once ours end."""
        await self._wake.wait()
        log.warning("kakao: Hermes reloaded its plugins, reconnecting")
        await asyncio.sleep(RELOAD_SECONDS)
        deadline = time.monotonic() + DRAIN_SECONDS
        # The other tasks are photo downloads and reconnect notices.
        while self._delivery.busy() or len(self._tasks) > 1:  # noqa: ASYNC110 (several sources)
            if time.monotonic() > deadline:
                break
            await asyncio.sleep(0.2)
        await report_failure("Hermes reloaded its plugins", retryable=True)

    async def _say_reconnecting(self, send: Send) -> None:
        await asyncio.sleep(NOTICE_DELAY)
        try:
            await send(render.response([self._settings.texts.reconnecting]))
        finally:
            self._wake.set()

    async def disconnect(self) -> None:
        for task in list(self._tasks):
            task.cancel()
        if self._server is not None:
            try:
                await self._delivery.close()
            finally:  # a listener left behind would block the next connection
                await self._server.stop()
                self._server = None
        self._dispatch = self._authorized = None

    async def get_chat_info(self, chat_id: str) -> ChatInfo:
        return ChatInfo("KakaoTalk", "dm")

    # ---- Hermes to Kakao ----

    async def send(self, message: Outbound) -> Receipt:
        if self._server is None:
            return Receipt(False, error="not connected", never_sent=True)
        chat_id, text, payload = message.chat_id, message.text, message.payload
        if not self._delivery.knows(chat_id) and not self._store_alive():
            return Receipt(False, error="reconnecting", never_sent=True)
        if isinstance(payload, ApprovalCard):
            return self._send_approval(chat_id, text, payload)
        if isinstance(payload, ClarifyCard):
            return self._send_question(chat_id, text, payload)
        if payload is not None:
            return Receipt(False, error="KakaoTalk Channel sends text only", never_sent=True)
        if message.interim:
            # Hermes sends a long command in full just before its approval card.
            if text.startswith("```") and len(text) <= render.MAX_TEXT // 2:
                self._full_commands[chat_id] = text
                return ACCEPTED
            return Receipt(False, error="progress is not sent to KakaoTalk", permanent=True)
        buttons: list[str] = []
        if "/approve" in text and "/cancel" in text:  # Hermes confirms commands such as /new
            self._confirming.add(chat_id)
            buttons = [self._settings.texts.proceed, self._settings.texts.cancel]
        self._delivery.deliver(chat_id, text, message.reply_to, buttons)
        return ACCEPTED

    def _send_approval(self, chat_id: str, text: str, card: ApprovalCard) -> Receipt:
        texts = self._settings.texts
        full = self._full_commands.pop(chat_id, "")
        body = "\n\n".join(filter(None, [
            texts.approval_title, render.verbatim(full), render.verbatim(text),
            texts.approval_help]))
        approvable = any(choice == "once" for _, choice, _ in card.actions)
        if len(body) > render.MAX_TEXT:
            approvable = False
            body = f"{body[: render.MAX_TEXT // 2]}…\n\n{texts.approval_too_long}"
        prompt = Prompt(card.session_key, card.request_id or "", body, approvable)
        self._approvals.add(chat_id, prompt)
        if self._approvals.current(chat_id) is prompt:
            self._show(chat_id, prompt)
        return ACCEPTED

    def _show(self, chat_id: str, prompt: Prompt, reply_to: str | None = None) -> None:
        texts = self._settings.texts

        def shown() -> None:
            prompt.shown = True

        buttons = [texts.approve, texts.deny] if prompt.approvable else [texts.deny]
        self._delivery.show(chat_id, Notice(prompt.text, buttons, shown), reply_to)

    def _send_question(self, chat_id: str, text: str, card: ClarifyCard) -> Receipt:
        lines = [f"{n}. {choice}" for n, choice in enumerate(card.choices, 1)]
        if card.multi_select:
            lines.append(f"\n{self._settings.texts.choose_many}")
        buttons = () if card.multi_select else card.choices
        self._delivery.deliver(chat_id, "\n".join([text, "", *lines]), None, buttons)
        return ACCEPTED

    async def processing_started(self, chat_id: str, message_id: str | None) -> None:
        if message_id:
            self._delivery.started(chat_id, message_id)

    async def processing_finished(self, chat_id: str, message_id: str | None,
                                  outcome: Literal["success", "failure", "cancelled"]) -> None:
        if message_id:
            self._delivery.finished(chat_id, message_id)

    # ---- Kakao to Hermes ----

    async def _receive(self, skill: SkillRequest, send: Send, budget: float) -> bool:
        if self._dispatch is None or self._authorized is None:
            return False
        chat_id, window = skill.user_id, skill.message_id
        allowed = await self._authorized(skill.user_id)
        if not allowed:
            budget = min(budget, UNAUTHORIZED_BUDGET)
        if not self._delivery.knows(chat_id) and not self._store_alive():
            if allowed:
                self._spawn(self._say_reconnecting(send))
            return False
        if not self._delivery.open(chat_id, window, send, budget, quiet=not allowed):
            return False
        text = ALIASES.get(skill.text, skill.text)
        if allowed:
            handled = self._handle_here(chat_id, window, text)
            if handled is None:
                return True
            text = handled
            if skill.photo_urls:
                self._spawn(self._receive_photos(skill))
                return True
        kind: Literal["text", "command"] = "command" if text.startswith("/") else "text"
        # Hermes takes a bare "yes" as an approval. Only our button may approve.
        literal = kind == "text" and self._approvals.current(chat_id) is not None
        await self._dispatch(Inbound(chat_id=chat_id, user_id=skill.user_id, text=text,
                                     message_id=window, kind=kind,
                                     allow_gateway_control=False if literal else None))
        return True

    def _handle_here(self, chat_id: str, window: str, text: str) -> str | None:
        """Return the text to pass to Hermes, or None when the message is dealt with."""
        texts = self._settings.texts
        command = text.lower().split(maxsplit=1)[:1]
        if command in BLOCKED_COMMANDS:
            self._delivery.deliver(chat_id, texts.blocked, window)
            return None
        prompt = self._approvals.current(chat_id)
        approve = text == texts.approve or command in (["/approve"], ["/always"])
        if approve or text == texts.deny or command == ["/deny"]:
            if prompt is None:
                return self._confirm(chat_id, window, "/approve" if approve else "/cancel")
            self._answer(chat_id, window, prompt, approve)
            return None
        if prompt is not None and (text == texts.fetch or not prompt.shown):
            self._show(chat_id, prompt, window)
        elif text == texts.fetch:
            self._delivery.fetch(chat_id, window)
        if text == texts.fetch:
            return None
        if chat_id in self._confirming and text in (texts.proceed, texts.cancel):
            answer = "/approve" if text == texts.proceed else "/cancel"
            return self._confirm(chat_id, window, answer)
        self._confirming.discard(chat_id)
        return text

    def _answer(self, chat_id: str, window: str, prompt: Prompt, approve: bool) -> None:
        """Answer the request on screen, and only that one. Approval is always for one time."""
        if approve and not (prompt.shown and prompt.approvable):
            self._show(chat_id, prompt, window)
            return
        settled = self._resolve(prompt, "once" if approve else "deny", chat_id)
        self._approvals.remove(chat_id, prompt)
        following = self._approvals.current(chat_id)
        if not settled:
            self._delivery.deliver(chat_id, self._settings.texts.expired, window)
        elif following is not None:
            self._show(chat_id, following, window)
        else:
            self._delivery.wait(chat_id, window)

    def _confirm(self, chat_id: str, window: str, answer: str) -> str | None:
        """Answer Hermes' question about a command such as /new, if it asked one."""
        if chat_id in self._confirming:
            self._confirming.discard(chat_id)
            return answer
        self._delivery.deliver(chat_id, self._settings.texts.no_approval, window)
        return None

    def _spawn(self, coro: Coroutine[object, object, None]) -> None:
        task = asyncio.create_task(coro)
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

    async def _receive_photos(self, skill: SkillRequest) -> None:
        """Download after Kakao has its acknowledgement; the links expire."""
        server, dispatch = self._server, self._dispatch
        if server is None or dispatch is None:
            return
        try:
            limit = min(self._media.max_inbound_bytes() or PHOTO_LIMIT, PHOTO_LIMIT)
            photos: list[Attachment] = []
            for url in skill.photo_urls:
                data, mime = await server.download(url, limit)
                photos.append(await asyncio.to_thread(
                    self._media.save_inbound, data, mime_type=mime, kind="image"))
        except (ClientError, TimeoutError, ValueError) as exc:
            log.warning("kakao: photo failed: %s", type(exc).__name__)
            self._delivery.deliver(skill.user_id, self._settings.texts.photo_failed,
                                   skill.message_id)
            return
        await dispatch(Inbound(chat_id=skill.user_id, user_id=skill.user_id, text="",
                               message_id=skill.message_id, media=tuple(photos), kind="photo"))
