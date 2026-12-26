# Working on this repository

Read this first, whichever tool you are (Claude Code, Codex, Hermes, a person).

**What it is:** a Hermes Agent gateway plugin that connects a KakaoTalk Channel chatbot to
Hermes. The user owns the channel, the chatbot and the public HTTPS address.

**Status:** pre-release. See [docs/roadmap.md](docs/roadmap.md) for what works and what is next.

| Question | Read |
|---|---|
| How do the parts fit together? How is an answer delivered? | [docs/architecture.md](docs/architecture.md) |
| What does Kakao allow, and how do we know? | [docs/kakao-platform.md](docs/kakao-platform.md) |
| Why is it built this way? | [docs/decisions.md](docs/decisions.md) |
| How do I run the tests or try it in a real Hermes? | [docs/development.md](docs/development.md) |
| What is done, what is next, what is unknown? | [docs/roadmap.md](docs/roadmap.md) |
| How does a user set it up? | [docs/setup.ko.md](docs/setup.ko.md) |

## Rules

1. Only `kakao_channel/plugin.py` and `kakao_channel/transport.py` may import Hermes, and only
   from `hermes_sdk`. The one exception is the approval resolver in `plugin.py` (decision 7).
   Everything else stays testable without Hermes.
2. An answer is never lost silently. If a send fails, the text goes to the outbox.
3. Never report a message as delivered before Kakao confirms it.
4. Check the secret header before parsing the body. `user.id` alone proves nothing.
5. Never log message text, secrets, callback URLs or full user IDs.
6. No approval may be answered before the user has seen it. Answer by request ID, never with
   `/approve`, which takes the oldest request.
7. No new runtime dependency without an entry in `docs/decisions.md`.
8. Do not copy code from the unlicensed projects named in `docs/decisions.md`.

## Before you finish

```bash
uv run ruff check . && uv run mypy && uv run pytest -q tests
hermes plugins manifest . --check
hermes plugins validate .
```

Run the Docker check in `docs/development.md` for any change to delivery or the transport. Unit
tests passed while real delivery and approval bugs were still there.

Update the docs in the same commit: `roadmap.md` when something is finished or discovered,
`decisions.md` when a choice is made, `kakao-platform.md` when a Kakao fact is measured.
Verify Hermes APIs against the installed version. The Python SDK is in beta.
