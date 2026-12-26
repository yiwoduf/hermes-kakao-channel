import asyncio
import socket

import pytest
from aiohttp import ClientSession, web

from kakao_channel import payload
from kakao_channel.server import SECRET_HEADER, Server
from kakao_channel.settings import Settings, load

SECRET = "s" * 40


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture
async def rig(monkeypatch):
    """A running server, a client, and a local stand-in for Kakao's callback endpoint."""
    calls, posts = [], []
    status = {"value": "SUCCESS"}

    async def handler(skill, send, budget):
        calls.append((skill, send, budget))
        return True

    async def callback(request):
        posts.append(await request.json())
        return web.json_response({"status": status["value"], "message": "m"})

    kakao_port = free_port()
    app = web.Application()
    app.router.add_post("/cb", callback)
    runner = web.AppRunner(app)
    await runner.setup()
    await web.TCPSite(runner, "127.0.0.1", kakao_port).start()
    monkeypatch.setattr(payload, "is_kakao_url", lambda url: True)

    settings = Settings(SECRET, port=free_port())
    server = Server(settings, handler)
    await server.start()
    async with ClientSession(f"http://127.0.0.1:{settings.port}") as client:
        class Rig:
            pass
        r = Rig()
        r.calls, r.posts, r.status, r.client, r.server = calls, posts, status, client, server
        r.url = f"http://127.0.0.1:{kakao_port}/cb"
        yield r
    await server.stop()
    await runner.cleanup()


def body(url=None):
    request = {"user": {"id": "u"}, "utterance": "hi"}
    return {"userRequest": request | ({"callbackUrl": url} if url else {})}


@pytest.mark.parametrize("headers", [{}, {SECRET_HEADER: "wrong"}, {SECRET_HEADER: "é"}])
async def test_wrong_secret(rig, headers):
    async with rig.client.post("/kakao/skill", json=body(rig.url), headers=headers) as res:
        assert res.status == 403
    assert not rig.calls


async def test_bad_body_and_size(rig):
    ok = {SECRET_HEADER: SECRET}
    async with rig.client.post("/kakao/skill", data=b"{", headers=ok) as res:
        assert res.status == 400
    async with rig.client.post("/kakao/skill", data=b"x" * 100_000, headers=ok) as res:
        assert res.status == 413
    assert not rig.calls


async def test_acknowledges_then_uses_the_callback(rig):
    async with rig.client.post("/kakao/skill", json=body(rig.url),
                               headers={SECRET_HEADER: SECRET}) as res:
        ack = await res.json()
    assert ack["useCallback"] is True and "template" not in ack
    send = rig.calls[0][1]
    assert await send({"version": "2.0"}) is True and rig.posts == [{"version": "2.0"}]
    rig.status["value"] = "FAIL"
    assert await send({}) is False


async def test_without_callback_the_response_is_the_answer(rig):
    async def answer():
        while not rig.calls:
            await asyncio.sleep(0.01)
        await rig.calls[0][1]({"version": "2.0", "template": {}})

    task = asyncio.create_task(answer())
    async with rig.client.post("/kakao/skill", json=body(), headers={SECRET_HEADER: SECRET}) as res:
        assert await res.json() == {"version": "2.0", "template": {}}
    await task


@pytest.mark.parametrize("args", [("short", None, {}), (None, None, {}), (SECRET, "0", {}),
                                  (SECRET, "x", {}), (SECRET, None, {"callback_budget": 400})])
def test_invalid_settings(args):
    with pytest.raises(ValueError):
        load(*args)


async def test_photo_download_limits(rig):
    async def photo(request):
        kind = request.query.get("type", "image/jpeg")
        return web.Response(body=b"x" * 1000, content_type=kind)

    app = web.Application()
    app.router.add_get("/p", photo)
    runner = web.AppRunner(app)
    await runner.setup()
    port = free_port()
    await web.TCPSite(runner, "127.0.0.1", port).start()
    url = f"http://127.0.0.1:{port}/p"
    assert await rig.server.download(url, 1000) == (b"x" * 1000, "image/jpeg")
    with pytest.raises(ValueError):
        await rig.server.download(url, 999)
    with pytest.raises(ValueError):
        await rig.server.download(f"{url}?type=text/html", 1000)
    await runner.cleanup()
