"""Needs Hermes on the path (see docs/development.md); skipped otherwise."""

import asyncio

import pytest

pytest.importorskip("hermes_sdk")

from hermes_sdk.platform import (  # noqa: E402
    ApprovalCard,
    Attachment,
    ClarifyCard,
    Media,
    Outbound,
)

from kakao_channel.approvals import Approvals  # noqa: E402
from kakao_channel.payload import SkillRequest  # noqa: E402
from kakao_channel.settings import Settings, Texts  # noqa: E402
from kakao_channel.transport import KakaoTransport  # noqa: E402


class Store(dict):
    def set(self, key, value):
        self[key] = value

    def delete(self, key):
        self.pop(key, None)


class FakeMedia:
    def max_inbound_bytes(self):
        return 0

    def save_inbound(self, data, *, mime_type="", kind=None, filename=""):
        return Attachment(f"/cache/{len(data)}", mime_type)


@pytest.fixture
async def rig(unused_tcp_port):
    answers, still_open = [], {"value": True}

    def resolve(prompt, choice, user_id):
        answers.append((prompt.request_id, choice, user_id))
        return still_open["value"]

    transport = KakaoTransport(Settings("s" * 40, port=unused_tcp_port), Store(), Approvals(),
                               resolve, FakeMedia())
    transport.answers, transport.still_open = answers, still_open
    inbound, shown = [], []

    async def dispatch(message):
        inbound.append(message)

    async def authorized(user_id, chat_type="dm", chat_id=None):
        return user_id == "owner"

    async def report_failure(reason, *, retryable):
        raise AssertionError(reason)

    async def phone(message):
        template = message["template"]
        shown.append(template["outputs"][0]["simpleText"]["text"])
        transport.buttons = [q["messageText"] for q in template.get("quickReplies", [])]
        return True

    async def say(text, user="owner", window="m1"):
        await transport._receive(SkillRequest(user, text, "https://kakao.com", window), phone, 5)

    assert await transport.connect(dispatch, report_failure=report_failure, is_reconnect=False,
                                   authorized=authorized)
    yield transport, inbound, shown, say
    await transport.disconnect()


async def test_round_trip(rig):
    transport, inbound, shown, say = rig
    await say("hi")
    assert (inbound[0].text, inbound[0].kind, inbound[0].message_id) == ("hi", "text", "m1")
    receipt = await transport.send(Outbound("owner", "hello"))
    assert not receipt.success and not receipt.final  # accepted, not claimed as delivered
    await asyncio.sleep(0.9)
    assert shown == ["hello"]


async def test_aliases_and_commands(rig):
    _, inbound, _, say = rig
    await say("새 대화", window="1")
    await say("/status", window="2")
    assert [(m.text, m.kind) for m in inbound] == [("/new", "command"), ("/status", "command")]


@pytest.mark.parametrize("command", ["/YOLO on", "/approvals off"])
async def test_approvals_cannot_be_switched_off(rig, command):
    _, inbound, shown, say = rig
    await say(command)
    await asyncio.sleep(0.9)
    assert not inbound and shown == [Texts().blocked]


async def test_stranger_cannot_fetch_held_answers(rig):
    transport, inbound, shown, say = rig
    transport._delivery.deliver("stranger", "held")
    await say(Texts().fetch, user="stranger")
    await asyncio.sleep(0.9)
    assert shown == [] and inbound[0].user_id == "stranger"  # Hermes decides what to do


async def test_interim_and_files_are_refused(rig):
    transport, *_ = rig
    assert (await transport.send(Outbound("owner", "...", interim=True))).permanent
    assert (await transport.send(Outbound("owner", "", payload=Media("image", "/x")))).never_sent


T = Texts()
ACTIONS = (("Once", "once", ""), ("Always", "always", ""), ("Deny", "deny", ""))


async def ask(transport, request_id="r1", text="rm x", actions=ACTIONS):
    return await transport.send(
        Outbound("owner", text, payload=ApprovalCard("s", request_id, actions)))


async def test_approval_round_trip(rig):
    transport, inbound, shown, say = rig
    await say("delete x", window="1")
    await transport.processing_started("owner", "1")
    await ask(transport)
    await asyncio.sleep(0.9)
    assert "rm x" in shown[0] and transport.buttons == [T.approve, T.deny]
    await say("/approve always", window="2")
    assert transport.answers == [("r1", "once", "owner")]  # never wider than once
    await transport.send(Outbound("owner", "done"))
    await asyncio.sleep(0.9)
    assert shown[1:] == ["done"] and len(inbound) == 1


async def test_unseen_approval_is_shown_instead_of_approved(rig):
    transport, inbound, shown, say = rig
    await ask(transport)  # no window is open, so the user sees nothing
    await say(T.approve)
    await asyncio.sleep(0.9)
    assert transport.answers == [] and "rm x" in shown[0]
    await say(T.approve, window="2")
    assert transport.answers == [("r1", "once", "owner")] and inbound == []


async def test_expired_approval_says_so(rig):
    transport, _, shown, say = rig
    await say("go", window="1")
    await ask(transport)
    await asyncio.sleep(0.9)
    transport.still_open["value"] = False
    await say(T.approve, window="2")
    await asyncio.sleep(0.9)
    assert shown[1] == T.expired


async def test_words_reach_the_agent_but_do_not_approve(rig):
    transport, inbound, shown, say = rig
    await ask(transport)
    await say("yes")
    await asyncio.sleep(0.9)
    assert inbound[0].allow_gateway_control is False and transport.answers == []
    assert "rm x" in shown[0]


async def test_next_approval_follows_the_first(rig):
    transport, _, shown, say = rig
    await say("go", window="1")
    await ask(transport, "r1", "first")
    await ask(transport, "r2", "second")
    await asyncio.sleep(0.9)
    assert "first" in shown[0] and "second" not in shown[0]
    await say(T.deny, window="2")
    await asyncio.sleep(0.9)
    assert transport.answers == [("r1", "deny", "owner")] and "second" in shown[1]


async def test_command_that_cannot_be_shown_whole_is_deny_only(rig):
    transport, inbound, shown, say = rig
    await say("go", window="1")
    await ask(transport, text="x" * 5000)
    await asyncio.sleep(0.9)
    assert transport.buttons == [T.deny]
    await say(T.approve, window="2")
    assert transport.answers == []


async def test_nothing_to_approve(rig):
    _, inbound, shown, say = rig
    await say(T.approve)
    await asyncio.sleep(0.9)
    assert inbound == [] and shown == [T.no_approval]


async def test_confirming_a_command(rig):
    transport, inbound, shown, say = rig
    await say("새 대화", window="1")
    await transport.send(Outbound("owner", "Confirm /new: `/approve`, `/always` or `/cancel`"))
    await asyncio.sleep(0.9)
    assert transport.buttons == [T.proceed, T.cancel]
    await say(T.proceed, window="2")
    assert inbound[-1].text == "/approve"
    await say(T.proceed, window="3")
    assert inbound[-1].text == T.proceed  # an ordinary word again


async def test_question_with_choices(rig):
    transport, _, shown, say = rig
    await say("go")
    card = ClarifyCard("s", "c", ("A", "B"), False)
    await transport.send(Outbound("owner", "Which?", payload=card))
    await asyncio.sleep(0.9)
    assert shown == ["Which?\n\n1. A\n2. B"] and transport.buttons == ["A", "B"]


async def test_photo(rig, monkeypatch):
    transport, inbound, shown, _ = rig

    async def download(url, limit):
        if "bad" in url:
            raise ValueError("no")
        return b"123", "image/jpeg"

    async def phone(message):
        shown.append(message["template"]["outputs"][0]["simpleText"]["text"])
        return True

    monkeypatch.setattr(transport._server, "download", download)
    for n, url in enumerate(["good", "bad"]):
        await transport._receive(SkillRequest("owner", "", "https://kakao.com", str(n), (url,)),
                                 phone, 5)
        await asyncio.sleep(0.9)
    assert len(inbound) == 1 and inbound[0].kind == "photo"
    assert inbound[0].media == (Attachment("/cache/3", "image/jpeg"),)
    assert shown == [T.photo_failed]


class CutOffStore(Store):
    """What Hermes leaves us with after it reloads plugins."""

    dead = False

    def get(self, key, default=None):
        self._check()
        return super().get(key, default)

    def set(self, key, value):
        self._check()
        super().set(key, value)

    def delete(self, key):
        self._check()
        super().delete(key)

    def _check(self):
        if self.dead:
            raise RuntimeError("plugin activation has been disposed")


@pytest.fixture
async def reloaded(unused_tcp_port, monkeypatch):
    monkeypatch.setattr("kakao_channel.transport.RELOAD_SECONDS", 0.1)
    store, failures, shown, inbound = CutOffStore(), [], [], []
    settings = Settings("s" * 40, port=unused_tcp_port)

    def build():
        return KakaoTransport(settings, store, Approvals(), lambda *a: True, FakeMedia())

    async def dispatch(message):
        inbound.append(message)

    async def authorized(user_id, chat_type="dm", chat_id=None):
        return user_id == "owner"

    async def report_failure(reason, *, retryable):
        failures.append(retryable)

    async def phone(message):
        shown.append(message["template"]["outputs"][0]["simpleText"]["text"])
        return True

    async def connect(transport):
        return await transport.connect(dispatch, report_failure=report_failure,
                                       is_reconnect=False, authorized=authorized)

    async def say(transport, user="owner", window="m1"):
        await transport._receive(SkillRequest(user, "hi", "https://kakao.com", window), phone, 5)

    transport = build()
    assert await connect(transport)
    yield transport, store, failures, shown, inbound, say, build, connect
    await transport.disconnect()


async def test_a_reload_asks_for_a_new_transport_without_a_message(reloaded):
    transport, store, failures, *_ = reloaded
    await asyncio.sleep(0.3)
    assert failures == []
    await asyncio.to_thread(transport.services_ended)  # Hermes unloads on another thread
    store.dead = True
    await asyncio.sleep(0.5)
    assert failures == [True]  # retryable, once


async def test_a_message_after_a_reload_gets_a_notice(reloaded):
    transport, store, failures, shown, inbound, say, *_ = reloaded
    store.dead = True
    await say(transport)
    await say(transport, user="stranger", window="m2")
    await asyncio.sleep(1.2)
    assert shown == [Texts().reconnecting] and inbound == [] and failures == [True]
    refused = await transport.send(Outbound("owner", "scheduled"))
    assert refused.never_sent


async def test_a_running_answer_is_delivered_before_reconnecting(reloaded):
    transport, store, failures, shown, _, say, *_ = reloaded
    await say(transport)
    await transport.processing_started("owner", "m1")
    transport.services_ended()
    store.dead = True
    await asyncio.sleep(0.4)
    assert failures == []
    await transport.send(Outbound("owner", "answer", "m1"))
    await asyncio.sleep(0.9)
    await transport.processing_finished("owner", "m1", "success")
    await asyncio.sleep(0.5)
    assert shown == ["answer"] and failures == [True]


async def test_the_port_is_released_when_the_store_is_cut_off(reloaded):
    transport, store, _, _, _, say, build, connect = reloaded
    await say(transport)
    transport._delivery._chat("owner").windows[0].parts.append("unsent")
    store.dead = True
    await transport.disconnect()
    store.dead = False
    following = build()
    assert await connect(following)
    await following.disconnect()


async def test_unloading_the_plugin_reaches_its_transports(reloaded):
    from kakao_channel import plugin

    transport, _, failures, *_ = reloaded
    plugin.live.add(transport)
    plugin._setup(None)()
    await asyncio.sleep(0.5)
    assert failures == [True]


async def test_unloading_before_connecting_is_not_missed(reloaded):
    transport, _, failures, _, _, _, build, connect = reloaded
    await transport.disconnect()
    following = build()
    following.services_ended()
    assert await connect(following)
    await asyncio.sleep(0.5)
    await following.disconnect()
    assert failures == [True]
