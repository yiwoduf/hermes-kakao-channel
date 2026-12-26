import asyncio

import pytest

from kakao_channel.delivery import OUTBOX_LIMIT, WINDOW_LIMIT, Delivery
from kakao_channel.settings import Texts

T = Texts()


class Store(dict):
    def set(self, key, value):
        self[key] = value

    def delete(self, key):
        self.pop(key, None)


class Phone:
    """What the user sees. ok=False makes Kakao reject the callback."""

    def __init__(self):
        self.seen, self.ok, self.block = [], True, None

    async def __call__(self, message):
        if self.block:
            await self.block.wait()
        if self.ok:
            template = message["template"]
            self.seen.append(("".join(o["simpleText"]["text"] for o in template["outputs"]),
                              [q["label"] for q in template.get("quickReplies", [])]))
        return self.ok


@pytest.fixture
async def make():
    made = []

    def build(store=None):
        delivery = Delivery(store if store is not None else Store(), T, merge=0.01)
        made.append(delivery)
        return delivery

    yield build
    for delivery in made:
        await delivery.close()


async def settle(seconds=0.05):
    await asyncio.sleep(seconds)


async def test_parts_of_one_answer_are_merged(make):
    d, phone = make(), Phone()
    d.open("c", "1", phone, 5)
    d.deliver("c", "a")
    d.deliver("c", "b")
    await settle()
    assert phone.seen == [("a\n\nb", [])]


async def test_late_answer_waits_for_the_button(make):
    d, phone = make(), Phone()
    d.open("c", "1", phone, 0.02)
    d.started("c", "1")
    await settle()
    assert phone.seen == [(T.late, [T.fetch])]
    d.deliver("c", "answer")
    d.finished("c", "1")
    d.open("c", "2", phone, 5)
    d.fetch("c", "2")
    await settle()
    assert phone.seen[1] == ("answer", [])


async def test_early_press_delivers_without_another_press(make):
    d, phone = make(), Phone()
    d.open("c", "1", phone, 0.02)
    d.started("c", "1")
    await settle()
    d.open("c", "2", phone, 5)
    d.fetch("c", "2")
    await settle()
    assert len(phone.seen) == 1  # still holding the window
    d.deliver("c", "answer")
    d.finished("c", "1")
    await settle()
    assert phone.seen[1] == ("answer", [])


async def test_double_press_delivers_once(make):
    d, phone = make(), Phone()
    d.open("c", "1", phone, 0.02)
    d.started("c", "1")
    await settle()
    for window in ("2", "3"):
        d.open("c", window, phone, 5)
        d.fetch("c", window)
    d.deliver("c", "answer")
    d.finished("c", "1")
    await settle()
    assert sorted(t for t, _ in phone.seen[1:]) == sorted(["answer", T.already_sent])


async def test_press_with_nothing_waiting(make):
    d, phone = make(), Phone()
    d.open("c", "1", phone, 5)
    d.fetch("c", "1")
    await settle()
    assert phone.seen == [(T.nothing, [])]


async def test_rejected_callback_keeps_the_answer_across_a_restart(make):
    store, phone = Store(), Phone()
    d = make(store)
    phone.ok = False
    d.open("c", "1", phone, 5)
    d.deliver("c", "answer")
    await settle()
    await d.close()
    phone.ok = True
    d = make(store)
    d.open("c", "2", phone, 5)
    d.fetch("c", "2")
    await settle()
    assert phone.seen == [("answer", [])] and not store


async def test_shutdown_during_a_callback_keeps_the_answer(make):
    store, phone = Store(), Phone()
    phone.block = asyncio.Event()
    d = make(store)
    d.open("c", "1", phone, 5)
    d.deliver("c", "answer")
    await settle()
    await d.close()
    assert store == {"outbox:c": ["answer"]}


async def test_overflow_comes_with_the_button(make):
    d, phone = make(), Phone()
    d.open("c", "1", phone, 5)
    d.deliver("c", "가" * 4000)
    await settle()
    d.open("c", "2", phone, 5)
    d.fetch("c", "2")
    await settle()
    assert phone.seen[0][1] == [T.fetch] and phone.seen[1][1] == []
    assert sum(len(t) for t, _ in phone.seen) == 4000


async def test_chats_do_not_mix(make):
    d, a, b = make(), Phone(), Phone()
    d.open("a", "1", a, 5)
    d.open("b", "2", b, 5)
    d.deliver("b", "for b")
    await settle()
    assert a.seen == [] and b.seen == [("for b", [])]


async def test_reply_to_picks_its_own_window(make):
    d, first, second = make(), Phone(), Phone()
    d.open("c", "1", first, 5)
    d.open("c", "2", second, 5)
    d.deliver("c", "status", reply_to="2")
    await settle()
    assert first.seen == [] and second.seen == [("status", [])]


async def test_unauthorized_sender_gets_the_private_notice(make):
    d, phone = make(), Phone()
    d.open("c", "1", phone, 0.01, quiet=True)
    await settle()
    assert phone.seen == [(T.private, [])]


async def test_message_queued_by_hermes_is_still_answered(make):
    d, phone = make(), Phone()
    d.open("c", "1", phone, 5)
    d.started("c", "1")
    d.finished("c", "1")  # queued: the turn ends without text and runs again later
    await settle()
    d.started("c", "1")
    d.deliver("c", "answer")
    d.finished("c", "1")
    await settle()
    assert phone.seen == [("answer", [])]


async def test_superseded_message_gets_no_late_notice(make):
    d, first, second = make(), Phone(), Phone()
    d.open("c", "1", first, 0.1)
    d.started("c", "1")
    d.open("c", "2", second, 5)
    d.finished("c", "1")  # interrupted by the second message
    d.started("c", "2")
    d.deliver("c", "answer")
    d.finished("c", "2")
    await settle(0.2)
    assert first.seen == [] and second.seen == [("answer", [])]


async def test_limits_and_memory(make):
    store, phone = Store(), Phone()
    d = make(store)
    assert d.open("c", "1", phone, 5) and not d.open("c", "1", phone, 5)
    for i in range(WINDOW_LIMIT * 2):
        d.open("flood", str(i), phone, 5)
    assert len(d._chats["flood"].windows) == WINDOW_LIMIT
    for i in range(OUTBOX_LIMIT + 5):
        d.deliver("quiet", str(i))
    assert store["outbox:quiet"][0] == "5" and len(store["outbox:quiet"]) == OUTBOX_LIMIT
    d.deliver("c", "x")
    await settle()
    assert "c" not in d._chats
