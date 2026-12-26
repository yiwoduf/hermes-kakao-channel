"""The approvals waiting in each chat, and which of them the user has seen.

Knows nothing about Hermes. One prompt is shown at a time, oldest first. This list only decides
what to show: Hermes itself refuses an answer to a request that is no longer open.
"""

from __future__ import annotations

import threading
from dataclasses import dataclass


@dataclass(eq=False, slots=True)
class Prompt:
    session_key: str
    request_id: str
    text: str
    approvable: bool
    shown: bool = False


class Approvals:
    def __init__(self) -> None:
        self._lock = threading.Lock()  # Hermes reports endings from the agent's thread
        self._prompts: dict[str, list[Prompt]] = {}  # chat ID -> prompts, oldest first

    def add(self, chat_id: str, prompt: Prompt) -> None:
        with self._lock:
            self._prompts.setdefault(chat_id, []).append(prompt)

    def current(self, chat_id: str) -> Prompt | None:
        with self._lock:
            return next(iter(self._prompts.get(chat_id, [])), None)

    def remove(self, chat_id: str, prompt: Prompt) -> None:
        with self._lock:
            self._drop(chat_id, prompt)

    def ended(self, session_key: str, command: str) -> None:
        """Hermes 1.1 reports the command but not the request ID, so match on the text."""
        with self._lock:
            for chat_id, prompts in list(self._prompts.items()):
                for prompt in prompts:
                    if prompt.session_key == session_key and command and command in prompt.text:
                        self._drop(chat_id, prompt)
                        return

    def _drop(self, chat_id: str, prompt: Prompt) -> None:
        left = [p for p in self._prompts.get(chat_id, []) if p is not prompt]
        if left:
            self._prompts[chat_id] = left
        else:
            self._prompts.pop(chat_id, None)
