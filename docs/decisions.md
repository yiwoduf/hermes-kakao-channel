# Decisions

Newest last. Add an entry instead of rewriting an old one.

## 1. A plugin, not a separate bridge (2026-12-25)

A prototype FastAPI bridge proved the Kakao side. As a plugin it starts with Hermes, needs no API
server or API key, and gets sessions, slash commands and approvals from the gateway.

## 2. Our own plugin, although a pull request exists (2026-12-25)

<https://github.com/NousResearch/hermes-agent/pull/56931> has been open since July 2026. It uses
the registration API Hermes has since deprecated and stops waiting after 50 s. If it is merged,
offer our delivery model there rather than compete with a bundled plugin.

Also reviewed: `ebrAIn-Lab-3B/hermes-kakao-talkchannel-plugin` (messages pass through a third
party's relay) and `wo-o/hermes-kakao-bridge` (turns approvals off). Neither has a license, so
their code must not be copied.

## 3. Only `hermes_sdk` (2026-12-25)

The plugin catalog requires it for new plugins. The SDK is in beta, so Hermes imports are kept to
two files. Decision 7 makes one exception.

## 4. Send after a short pause, not at the end of the turn (2026-12-25)

An approval prompt arrives while the turn is still running and the turn waits for the answer.
Holding text until the turn ends would deadlock. A 0.7 s pause still joins split answers.

## 5. The only allowed user is the home chat (2026-12-26)

Hermes otherwise sends a "no home channel" notice first, and it used up the single callback. It
also gives scheduled jobs a place: their results wait in the outbox.

## 6. No new dependencies (2026-12-25)

aiohttp comes with Hermes' messaging extra.

## 7. One import outside the SDK, for approvals (2026-12-26)

`tools.approval.resolve_gateway_approval_card` answers one approval by its ID. Hermes documents it
for platform plugins, but `hermes_sdk` has no equivalent, so `validate --require-sdk` fails and the
plugin cannot enter the official catalog yet. Installing from GitHub is not affected.

We first tried the SDK only: follow `approval.requested`/`resolved` and send `/approve`. In Hermes
1.1.1 those events have an empty `request_id`, and `/approve` takes the oldest request, so nothing
guarantees that the approved command is the one on screen. Move to the SDK when it can do this.

## 8. Reconnect through `report_failure` after a plugin reload (2026-12-28)

Updating other plugins on the live gateway ended our services while our listener stayed up. Every
message crashed with `plugin activation has been disposed`, and KakaoTalk showed a skill error until
the gateway was restarted.

We first checked the storage every 5 s. That worked, but the SDK's setup cleanup announces the unload,
so nothing needs to run in between. `report_failure` is also in the SDK and makes Hermes rebuild the
whole transport, so we never handle new services ourselves. Remove this when Hermes rebuilds a
transport whose services it has ended.
