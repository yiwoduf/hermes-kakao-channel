"""Declare the platform to Hermes."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from weakref import WeakSet

from hermes_sdk import HookContext, Plugin
from hermes_sdk.hooks import ApprovalReported, approval
from hermes_sdk.platform import Platform, PlatformSettings, PlatformTraits
from hermes_sdk.services import Services, SetupContext

from . import settings
from .approvals import Approvals, Prompt
from .transport import KakaoTransport, Resolve

plugin = Plugin()
approvals = Approvals()
live: WeakSet[KakaoTransport] = WeakSet()


@plugin.setup  # type: ignore[untyped-decorator, unused-ignore]
def _setup(ctx: SetupContext) -> Callable[[], None]:
    """Return what Hermes calls before it unloads us, while our services still work."""
    def unload() -> None:
        for transport in list(live):
            transport.services_ended()

    return unload


@plugin.on(approval.resolved)  # type: ignore[untyped-decorator, unused-ignore]
def _resolved(ctx: HookContext, event: ApprovalReported) -> None:
    """Stop showing a request that timed out or was answered elsewhere."""
    if event.surface == "gateway" and event.session_key:
        approvals.ended(event.session_key, event.command)


def _resolver(extra: Mapping[str, object]) -> Resolve:
    def resolve(prompt: Prompt, choice: str, user_id: str) -> bool:
        # Not in hermes_sdk yet. Hermes documents it for platform plugins; see docs/decisions.md.
        from tools.approval import resolve_gateway_approval_card

        return bool(resolve_gateway_approval_card(
            prompt.session_key, choice, prompt.request_id, actor_id=user_id, extra=dict(extra)))

    return resolve


HINT = (
    "You are chatting on KakaoTalk. It shows plain text only, so do not use Markdown or tables. "
    "Keep replies short, under 800 characters unless asked for detail. You cannot send files, and "
    "you cannot message first: every reply answers a message from the user."
)


def _load(services: Services, config: PlatformSettings) -> settings.Settings:
    return settings.load(
        services.secrets.get("KAKAO_CHANNEL_SECRET"),
        services.secrets.get("KAKAO_CHANNEL_PORT"),
        config.extra,
    )


def _available() -> bool:
    try:
        import aiohttp  # noqa: F401
    except ImportError:
        return False
    return True


def _configured(services: Services, config: PlatformSettings) -> bool:
    try:
        _load(services, config)
    except ValueError:
        return False
    return True


def _create(services: Services, config: PlatformSettings) -> KakaoTransport:
    transport = KakaoTransport(_load(services, config), services.state, approvals,
                               _resolver(config.extra), services.media)
    live.add(transport)
    return transport


def _seed(services: Services) -> dict[str, object]:
    """With one allowed user, that chat is home. Scheduled results then wait in its outbox."""
    users = (services.secrets.get("KAKAO_CHANNEL_ALLOWED_USERS") or "").split(",")
    ids = [user.strip() for user in users if user.strip()]
    if len(ids) != 1 or ids == ["*"]:
        return {}
    return {"home_channel": {"chat_id": ids[0], "name": "KakaoTalk"}}


plugin.platform(Platform(
    name="kakao_channel",
    label="KakaoTalk Channel",
    available=_available,
    configured=_configured,
    create=_create,
    cards=True,
    seed=_seed,
    allowed_users_env="KAKAO_CHANNEL_ALLOWED_USERS",
    allow_all_env="KAKAO_CHANNEL_ALLOW_ALL_USERS",
    allowlist_suppresses_pairing=True,
    required_env=("KAKAO_CHANNEL_SECRET",),
    env_enable_credentials=("KAKAO_CHANNEL_SECRET",),
    install_hint="KakaoTalk Channel needs aiohttp, which the Hermes messaging extra installs",
    traits=PlatformTraits(
        splits_long_messages=True,
        supports_message_editing=False,
        display_tier="minimal",
        platform_hint=HINT,
        emoji="💬",
        listen_port=("port", settings.DEFAULT_PORT),
    ),
))
