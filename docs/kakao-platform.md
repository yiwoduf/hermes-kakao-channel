# What Kakao allows

"Docs" is Kakao's official guide. "Measured" is our own channel, with the date.

| Fact | Value | Evidence |
|---|---|---|
| Time to answer the webhook | 5 s, fixed | Docs |
| `callbackUrl` | One use, valid 5 min | Docs |
| Late callback | Accepted about 270 s after the request | Measured 2026-12-25 |
| Text bubble | 1000 characters, folded after 500 | Docs |
| Bubbles per reply | 1 to 3 | Docs |
| Quick replies | 10 | Docs |
| Custom request headers | Supported in the skill settings | Docs |
| Port 8443 in the skill URL | Works | Measured 2026-12-25 |
| Photos | The utterance is only a signed URL on `talk.kakaocdn.net` | Measured 2026-12-25 |
| Quick reply label | We cut at 14 characters, the limit documented for card buttons | Assumed |
| `user.id` | Up to 70 characters, different for each bot | Docs |
| Callback on the fallback block | Works, no approval was needed | Measured 2026-12-25 |
| Hiding the channel | Not possible while a chatbot is connected; search can be off | Measured 2026-12-25 |
| Messaging first (Event API) | Business channel and business app, 15 KRW each plus VAT | Docs |

The author of Hermes PR #56931 reports callbacks expiring after about one minute. We did not see
that. If you do, lower `callback_budget` and record it here.

The waiting message the user sees is the one typed in the block's callback settings. The `data.text`
we return is shown only if the block refers to it.

## Links

- Callback: <https://kakaobusiness.gitbook.io/main/tool/chatbot/skill_guide/ai_chatbot_callback_guide>
- Response format: <https://kakaobusiness.gitbook.io/main/tool/chatbot/skill_guide/answer_json_format>
- Skill settings: <https://kakaobusiness.gitbook.io/main/tool/chatbot/skill_guide/make_skill>
- Event API: <https://kakaobusiness.gitbook.io/main/tool/chatbot/main_notions/event-api>
