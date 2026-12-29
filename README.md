# hermes-kakao-channel

Talk to your [Hermes Agent](https://github.com/NousResearch/hermes-agent) from KakaoTalk, through a
KakaoTalk Channel chatbot you own.

**[한국어 설치 안내](docs/setup.ko.md)**

> **Pre-release.** Live testing is in progress; see the [roadmap](docs/roadmap.md).

- Runs inside the Hermes gateway. No extra service and no third-party relay.
- Waits up to 4.5 minutes for an answer. Slower answers are kept and arrive with one tap.
- Only people on your allowlist reach the agent.
- Approve or deny risky commands with a button, and send photos.
- Reconnects by itself when Hermes reloads its plugins, for example after a plugin update.

## What it does on your computer

- Listens on `127.0.0.1:8647`. You expose that one path through your own HTTPS tunnel.
- Sends answers to `kakao.com` and downloads your photos from `kakaocdn.net`. It contacts nothing
  else.
- Stores undelivered answers in Hermes' plugin data directory until you fetch them.
- No telemetry.

Conversations pass through Kakao's servers. Kakao offers no free way for a bot to message first, so
scheduled results wait until you ask for them.

## Development

Read [docs/development.md](docs/development.md) first: it has the rules, the checks and how to try
a change in a real Hermes.

| Document | What it answers |
|---|---|
| [setup.ko.md](docs/setup.ko.md) | How do I install it? (Korean) |
| [architecture.md](docs/architecture.md) | How do the parts fit together? How is an answer delivered? |
| [kakao-platform.md](docs/kakao-platform.md) | What does Kakao allow, and how do we know? |
| [decisions.md](docs/decisions.md) | Why is it built this way? |
| [development.md](docs/development.md) | How do I change it safely? |
| [roadmap.md](docs/roadmap.md) | What works, what is next, what is unknown? |

MIT license. Not affiliated with Kakao or Nous Research.
