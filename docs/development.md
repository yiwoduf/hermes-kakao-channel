# Development

Needs [uv](https://docs.astral.sh/uv/). The files at the top level (`plugin.yaml`, `__init__.py`)
are the plugin; the repository can be cloned straight into `~/.hermes/plugins/`.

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
7. No new runtime dependency without an entry in [decisions.md](decisions.md).
8. Do not copy code from the unlicensed projects named in [decisions.md](decisions.md).

Update the docs in the same commit: `roadmap.md` when something is finished or discovered,
`decisions.md` when a choice is made, `kakao-platform.md` when a Kakao fact is measured. Check
Hermes APIs against the installed version, because the Python SDK is in beta.

## Checks

```bash
uv sync
uv run ruff check . && uv run mypy && uv run pytest -q tests
hermes plugins manifest . --check
hermes plugins validate .
```

`tests/test_transport.py` is skipped unless `hermes_sdk` can be imported. To include it, use the
Python version of your Hermes and put its source and site-packages on the path. On macOS with the
desktop app:

```bash
H="/Applications/Hermes Agent.app/Contents/Resources/agent-payload"
uv venv -p 3.14 /tmp/kakao-314
uv pip install -p /tmp/kakao-314 pytest pytest-asyncio
PYTHONPATH="$H/hermes-agent:$H/venv/lib/python3.14/site-packages" \
  /tmp/kakao-314/bin/python -m pytest -q tests
```

Pytest settings live in `tests/pytest.ini`. In `pyproject.toml` they would make pytest import the
root `__init__.py`, which only works inside Hermes.

## Try it in a real Hermes

Do this for every change to delivery, approvals or the transport. Unit tests passed while real bugs
in all three were still there.

Hermes allows one gateway per host, so use Docker. Never use your own `~/.hermes`.

1. Make an empty directory with a `config.yaml`: a model, `plugins.enabled:
   [hermes-kakao-channel]`, and `platforms.kakao_channel` with `enabled: true` and
   `extra.host: 0.0.0.0` (only inside the container).
2. Copy this repository to `plugins/hermes-kakao-channel` in it.
3. Run:

```bash
docker run -d --name kakao-test -p 127.0.0.1:8698:8647 -v "$DIR:/opt/data" \
  -e KAKAO_CHANNEL_SECRET="$SECRET" -e KAKAO_CHANNEL_ALLOWED_USERS=owner \
  nousresearch/hermes-agent:latest gateway run
curl -X POST http://127.0.0.1:8698/kakao/skill -H "X-Bridge-Secret: $SECRET" \
  -H "Content-Type: application/json" \
  -d '{"userRequest":{"user":{"id":"owner"},"utterance":"hi"}}'
```

The first start takes a few minutes. Without a `callbackUrl` the answer comes in the response, so
no Kakao account is needed. Send `답변 받기` to fetch a late one.

Check at least: an answer, a follow-up that needs memory, a slow answer, a stranger, a restart
while an answer is held, a plugin reload, and approvals. For the reload, send `reload-plugins` to the
gateway's control socket (`gateway.control_socket.query_gateway_control`) inside the container; `/help`
must answer again within about 10 s, without a model. For approvals set `approvals.mode: manual`, ask for
`chmod -R 777` on a scratch directory, and look at the directory's mode after deny, after typing
"yes" (both must leave it alone) and after the button. A real photo needs a real Kakao channel.
