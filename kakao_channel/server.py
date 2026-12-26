"""HTTP in and out: the skill webhook and Kakao's callback. Knows nothing about Hermes."""

from __future__ import annotations

import asyncio
import hmac
import logging
from collections.abc import Awaitable, Callable

from aiohttp import ClientError, ClientSession, ClientTimeout, web

from . import payload, render
from .delivery import Send
from .settings import Settings

log = logging.getLogger(__name__)

SECRET_HEADER = "X-Bridge-Secret"  # noqa: S105 (a header name)
MAX_BODY = 64 * 1024
SYNC_BUDGET = 4.0  # Kakao waits 5 s when the block has no callback

Handler = Callable[[payload.SkillRequest, Send, float], Awaitable[bool]]


class Server:
    def __init__(self, settings: Settings, handler: Handler) -> None:
        self._settings, self._handler = settings, handler
        self._runner: web.AppRunner | None = None
        self._http: ClientSession | None = None

    async def start(self) -> None:
        app = web.Application(client_max_size=MAX_BODY)
        app.router.add_post(self._settings.path, self._skill)
        self._http = ClientSession(timeout=ClientTimeout(total=10))
        self._runner = web.AppRunner(app, access_log=None)
        try:
            await self._runner.setup()
            await web.TCPSite(self._runner, self._settings.host, self._settings.port).start()
        except BaseException:
            await self.stop()
            raise

    async def stop(self) -> None:
        if self._runner is not None:
            await self._runner.cleanup()
            self._runner = None
        if self._http is not None:
            await self._http.close()
            self._http = None

    async def download(self, url: str, limit: int) -> tuple[bytes, str]:
        """Fetch a photo. Raise ValueError when it is too large or not an image."""
        if self._http is None:
            raise ValueError("not connected")
        async with self._http.get(url, allow_redirects=False) as res:
            if res.status != 200 or not res.content_type.startswith("image/"):
                raise ValueError(f"unexpected photo response: http={res.status}")
            data = bytearray()
            async for chunk in res.content.iter_chunked(64 * 1024):
                data += chunk
                if len(data) > limit:
                    raise ValueError("photo is too large")
            return bytes(data), res.content_type

    async def _skill(self, request: web.Request) -> web.Response:
        given = request.headers.get(SECRET_HEADER, "")
        if not hmac.compare_digest(given.encode(), self._settings.secret.encode()):
            return web.Response(status=403)
        try:
            skill = payload.parse(await request.json())
        except ValueError as exc:
            reason = str(exc) if type(exc) is ValueError else "bad JSON"
            log.warning("kakao: rejected request: %s", reason)
            return web.Response(status=400)
        if skill.callback_url is None:
            return await self._answer_in_response(skill)
        url = skill.callback_url

        async def send(message: dict[str, object]) -> bool:
            return await self._post_callback(url, message)

        await self._handler(skill, send, self._settings.callback_budget)
        return web.json_response(render.acknowledgement(self._settings.texts.waiting))

    async def _answer_in_response(self, skill: payload.SkillRequest) -> web.Response:
        """No callback on this block: the HTTP response is the only chance to answer."""
        reply: asyncio.Future[dict[str, object]] = asyncio.get_running_loop().create_future()

        async def send(message: dict[str, object]) -> bool:
            if reply.done():
                return False
            reply.set_result(message)
            return True

        await self._handler(skill, send, SYNC_BUDGET)
        try:
            return web.json_response(await asyncio.wait_for(reply, SYNC_BUDGET + 0.5))
        except TimeoutError:
            texts = self._settings.texts
            return web.json_response(render.response([texts.nothing]))

    async def _post_callback(self, url: str, message: dict[str, object]) -> bool:
        if self._http is None:
            return False
        try:
            async with self._http.post(url, json=message, allow_redirects=False) as res:
                result = await res.json(content_type=None)
        except (ClientError, TimeoutError, ValueError) as exc:
            log.warning("kakao: callback failed: %s", type(exc).__name__)
            return False
        if isinstance(result, dict) and result.get("status") == "SUCCESS":
            return True
        detail = result.get("message") if isinstance(result, dict) else None
        log.warning("kakao: callback rejected: http=%s message=%s", res.status, detail)
        return False
