"""Needs Hermes on the path (see docs/development.md); skipped otherwise."""

import asyncio

import pytest

pytest.importorskip("hermes_sdk")

from hermes_sdk.platform import Media, Outbound  # noqa: E402

from kakao_channel.payload import SkillRequest  # noqa: E402
from kakao_channel.settings import Settings, Texts  # noqa: E402
from kakao_channel.transport import KakaoTransport  # noqa: E402


class Store(dict):
    def set(self, key, value):
        self[key] = value

    def delete(self, key):
        self.pop(key, None)


@pytest.fixture
async def rig(unused_tcp_port):
    transport = KakaoTransport(Settings("s" * 40, port=unused_tcp_port), Store())
    inbound, shown = [], []

    async def dispatch(message):
        inbound.append(message)

    async def authorized(user_id, chat_type="dm", chat_id=None):
        return user_id == "owner"

    async def report_failure(reason, *, retryable):
        raise AssertionError(reason)

    async def phone(message):
        shown.append(message["template"]["outputs"][0]["simpleText"]["text"])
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


async def test_yolo_never_reaches_hermes(rig):
    _, inbound, shown, say = rig
    await say("/YOLO on")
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
