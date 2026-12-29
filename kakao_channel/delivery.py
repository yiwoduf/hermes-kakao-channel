"""Decide when and where each answer goes. Knows nothing about Hermes or HTTP.

Every Kakao message opens a Window: one chance to answer, with a deadline. Text that finds no
open window is kept in the chat's outbox until the user asks for it.
"""

from __future__ import annotations

import asyncio
import logging
import time
from collections.abc import Awaitable, Callable, Coroutine, Sequence
from dataclasses import dataclass, field
from typing import Protocol

from . import render
from .settings import Texts

log = logging.getLogger(__name__)

Send = Callable[[dict[str, object]], Awaitable[bool]]
OUTBOX_LIMIT = 20
WINDOW_LIMIT = 20
MERGE_SECONDS = 0.7  # Hermes may send one answer as several messages


class Store(Protocol):
    def get(self, key: str, default: object = None) -> object: ...
    def set(self, key: str, value: object) -> None: ...
    def delete(self, key: str) -> None: ...


@dataclass(eq=False, slots=True)
class Notice:
    """Text that must be seen whole, such as an approval. Never put in the outbox."""

    text: str
    buttons: Sequence[str]
    shown: Callable[[], None]


@dataclass(eq=False, slots=True)
class Window:
    id: str
    send: Send
    deadline: float
    quiet: bool = False  # the sender is not authorized: expire with the private notice
    waiting: bool = False  # opened by the fetch button, no agent turn of its own
    done: bool = False  # its turn ended without text: superseded, or queued to run again
    parts: list[str] = field(default_factory=list)
    buttons: list[str] = field(default_factory=list)
    notice: Notice | None = None
    timer: asyncio.Task[None] | None = None
    flush: asyncio.Task[None] | None = None


@dataclass(eq=False, slots=True)
class Chat:
    outbox: list[str]
    windows: list[Window] = field(default_factory=list)
    running: set[str] = field(default_factory=set)


class Delivery:
    def __init__(self, store: Store, texts: Texts, *, merge: float = MERGE_SECONDS) -> None:
        self._store, self._texts, self._merge = store, texts, merge
        self._chats: dict[str, Chat] = {}
        self._tasks: set[asyncio.Task[None]] = set()

    # ---- called by the transport ----

    def open(self, chat_id: str, window_id: str, send: Send, budget: float, *,
             quiet: bool = False) -> bool:
        """Register a reply chance. False for a duplicate request or a flooded chat."""
        chat = self._chat(chat_id)
        if len(chat.windows) >= WINDOW_LIMIT or any(w.id == window_id for w in chat.windows):
            return False
        window = Window(window_id, send, time.monotonic() + budget, quiet=quiet)
        chat.windows.append(window)
        window.timer = self._spawn(self._expire(chat_id, window))
        return True

    def started(self, chat_id: str, window_id: str) -> None:
        chat = self._chat(chat_id)
        chat.running.add(window_id)
        for window in chat.windows:
            if window.id == window_id:
                window.done = False

    def finished(self, chat_id: str, window_id: str) -> None:
        """The turn ended.

        A window it left unused stays open: Hermes may have queued the message to run later. The
        next answer in this chat closes it.
        """
        chat = self._chat(chat_id)
        chat.running.discard(window_id)
        for window in chat.windows:
            if window.id == window_id and window.flush is None:
                window.done = True
        if not chat.running:
            for window in [w for w in chat.windows if w.waiting and w.flush is None]:
                self._add(chat_id, chat, window, self._texts.already_sent)
        self._forget_if_idle(chat_id)

    def wait(self, chat_id: str, window_id: str) -> None:
        """Keep this window for what the running turn says next."""
        chat = self._chat(chat_id)
        if not chat.running:
            self.fetch(chat_id, window_id)
            return
        for window in chat.windows:
            if window.id == window_id:
                window.waiting = True

    def show(self, chat_id: str, notice: Notice, reply_to: str | None = None) -> bool:
        """Show a notice now. False when no window is open; the caller shows it later."""
        chat = self._chat(chat_id)
        window = self._pick(chat, reply_to)
        if window is None or window.notice is not None:
            self._forget_if_idle(chat_id)
            return False
        window.notice = notice
        self._schedule(chat_id, chat, window)
        return True

    def deliver(self, chat_id: str, text: str, reply_to: str | None = None,
                buttons: Sequence[str] = ()) -> None:
        """Take responsibility for text: send it through a window or keep it."""
        chat = self._chat(chat_id)
        window = self._pick(chat, reply_to)
        if window is None:
            self._keep(chat_id, chat, text)
        else:
            window.buttons.extend(buttons)
            self._add(chat_id, chat, window, text)
        for stale in [w for w in chat.windows if w.done and w is not window]:
            self._close(chat, stale)

    def fetch(self, chat_id: str, window_id: str) -> None:
        """The user pressed the fetch button in this window."""
        chat = self._chat(chat_id)
        window = next(w for w in chat.windows if w.id == window_id)
        window.waiting = True
        if chat.outbox:
            text = chat.outbox.pop(0)
            self._save(chat_id, chat)
            self._add(chat_id, chat, window, text)
        elif not chat.running:
            self._add(chat_id, chat, window, self._texts.nothing)

    def knows(self, chat_id: str) -> bool:
        """The chat is in memory, so it can be served without reading the store."""
        return chat_id in self._chats

    def busy(self) -> bool:
        """A reply is still owed or a turn is running."""
        return any(chat.running or any(not w.done for w in chat.windows)
                   for chat in self._chats.values())

    async def close(self) -> None:
        """Keep unsent text and stop every timer."""
        for chat_id, chat in self._chats.items():
            for window in list(chat.windows):
                if window.parts:
                    self._keep(chat_id, chat, "\n\n".join(window.parts))
                self._close(chat, window)
        for task in list(self._tasks):
            task.cancel()
        await asyncio.gather(*self._tasks, return_exceptions=True)
        self._chats.clear()

    # ---- internals ----

    def _pick(self, chat: Chat, reply_to: str | None) -> Window | None:
        """The window being answered, else the oldest one still open."""
        for match in (lambda w: w.id == reply_to, lambda w: not w.done, lambda w: True):
            for window in chat.windows:
                if match(window):
                    return window
        return None

    def _add(self, chat_id: str, chat: Chat, window: Window, text: str) -> None:
        window.parts.append(text)
        self._schedule(chat_id, chat, window)

    def _schedule(self, chat_id: str, chat: Chat, window: Window) -> None:
        if window.flush is None:
            window.flush = self._spawn(self._flush(chat_id, chat, window))

    async def _flush(self, chat_id: str, chat: Chat, window: Window) -> None:
        await asyncio.sleep(self._merge)
        await self._finish(chat_id, chat, window)

    async def _expire(self, chat_id: str, window: Window) -> None:
        await asyncio.sleep(max(0.0, window.deadline - time.monotonic()))
        chat = self._chat(chat_id)
        if window not in chat.windows or window.flush is not None:
            return  # already answered, or about to be
        self._close(chat, window)
        if window.quiet:
            await self._attempt(window, render.response([self._texts.private]))
        elif not window.done or chat.outbox or chat.running:
            message = render.response([self._texts.late], [self._texts.fetch])
            await self._attempt(window, message)
        self._forget_if_idle(chat_id)

    async def _finish(self, chat_id: str, chat: Chat, window: Window) -> None:
        self._close(chat, window)
        text, notice = "\n\n".join(window.parts), window.notice
        if notice is not None:
            joined = "\n\n".join(filter(None, [render.plain(text), notice.text]))
            fits = len(joined) <= render.BUBBLE_CHARS
            bubbles, rest = render.split(joined if fits else notice.text)
            buttons = list(notice.buttons)
            after = "" if fits else text  # what to keep once this reply is delivered
        else:
            bubbles, rest = render.split(render.plain(text))
            buttons, after = list(window.buttons), rest
        if not bubbles:
            self._forget_if_idle(chat_id)
            return
        if after or chat.outbox:
            buttons.append(self._texts.fetch)
        held = text
        try:
            if await self._attempt(window, render.response(bubbles, buttons)):
                held = after
                if notice is not None and not rest:
                    notice.shown()
        finally:  # also on shutdown, when this task is cancelled mid-request
            # Look the chat up again: it may have been forgotten and reloaded meanwhile.
            self._keep(chat_id, self._chat(chat_id), held, first=True)
            self._forget_if_idle(chat_id)

    async def _attempt(self, window: Window, message: dict[str, object]) -> bool:
        try:
            return await window.send(message)
        except Exception as exc:  # the caller keeps the text
            log.warning("kakao: reply failed: %s", type(exc).__name__)
            return False

    def _keep(self, chat_id: str, chat: Chat, text: str, *, first: bool = False) -> None:
        if not text.strip():
            return
        chat.outbox.insert(0 if first else len(chat.outbox), text)
        if len(chat.outbox) > OUTBOX_LIMIT:
            log.warning("kakao: outbox full, dropping the oldest held reply")
            del chat.outbox[0]
        self._save(chat_id, chat)

    def _save(self, chat_id: str, chat: Chat) -> None:
        key = f"outbox:{chat_id}"
        try:
            if chat.outbox:
                self._store.set(key, list(chat.outbox))
            else:
                self._store.delete(key)
        except RuntimeError:  # the store was cut off by a plugin reload; shutdown must still finish
            log.warning("kakao: outbox not saved, %d held replies", len(chat.outbox))

    def _chat(self, chat_id: str) -> Chat:
        chat = self._chats.get(chat_id)
        if chat is None:
            saved = self._store.get(f"outbox:{chat_id}", [])
            chat = Chat([t for t in saved if isinstance(t, str)] if isinstance(saved, list) else [])
            self._chats[chat_id] = chat
        return chat

    def _forget_if_idle(self, chat_id: str) -> None:
        """The outbox is on disk, so an idle chat costs no memory."""
        chat = self._chats.get(chat_id)
        if chat is not None and not chat.windows and not chat.running:
            del self._chats[chat_id]

    def _close(self, chat: Chat, window: Window) -> None:
        if window in chat.windows:
            chat.windows.remove(window)
        if window.timer is not None and window.timer is not asyncio.current_task():
            window.timer.cancel()

    def _spawn(self, coro: Coroutine[object, object, None]) -> asyncio.Task[None]:
        task = asyncio.create_task(coro)
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)
        return task
