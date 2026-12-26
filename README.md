# hermes-kakao-channel

Talk to your [Hermes Agent](https://github.com/NousResearch/hermes-agent) from KakaoTalk, through a
KakaoTalk Channel chatbot you own.

**[한국어 설치 안내](docs/setup.ko.md)**

> **Pre-release.** Not yet tested on a live KakaoTalk channel; see the [roadmap](docs/roadmap.md).

- Runs inside the Hermes gateway. No extra service and no third-party relay.
- Waits up to 4.5 minutes for an answer. Slower answers are kept and arrive with one tap.
- Only people on your allowlist reach the agent.
- Approve or deny risky commands with a button, and send photos.

## What it does on your computer

- Listens on `127.0.0.1:8647`. You expose that one path through your own HTTPS tunnel.
- Sends answers to `kakao.com` and downloads your photos from `kakaocdn.net`. It contacts nothing
  else.
- Stores undelivered answers in Hermes' plugin data directory until you fetch them.
- No telemetry.

Conversations pass through Kakao's servers. Kakao offers no free way for a bot to message first, so
scheduled results wait until you ask for them.

## Development

Start with [AGENTS.md](AGENTS.md).

MIT license. Not affiliated with Kakao or Nous Research.
