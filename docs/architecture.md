# Architecture

```
KakaoTalk -> Kakao -> HTTPS tunnel -> server -> transport -> Hermes gateway
KakaoTalk <- Kakao <- callback URL <- server <- delivery <- transport <-
```

| Module | Responsibility | Hermes |
|---|---|---|
| `__init__.py` | Entry point Hermes loads | - |
| `kakao_channel/plugin.py` | Declares the platform, settings source, home chat | `hermes_sdk` |
| `kakao_channel/transport.py` | `PlatformAdapter`: aliases, blocked commands, `Inbound`/`Outbound` | `hermes_sdk` |
| `kakao_channel/approvals.py` | Which approvals wait, and which the user has seen | none |
| `kakao_channel/delivery.py` | Which answer goes out when; the outbox | none |
| `kakao_channel/server.py` | Webhook listener and callback client | none |
| `kakao_channel/payload.py` | Parses the request, checks the callback host | none |
| `kakao_channel/render.py` | Plain text, bubbles, quick replies | none |
| `kakao_channel/settings.py` | Validated settings and user-facing texts | none |

## Inbound

1. `server` compares `X-Bridge-Secret`, limits the body to 64 KB, then parses it.
2. `transport` asks Hermes whether the sender is authorized and opens a window.
3. Fetch button and blocked commands are handled here. Everything else goes to Hermes.
4. `server` answers Kakao at once with `useCallback: true`.

An unauthorized sender is still passed to Hermes, which ignores or pairs them. After 3 s without
an answer they get the "private bot" notice.

## Delivery

A **window** is one chance to answer: one callback URL with a deadline. Kakao gives one per
user message. The **outbox** holds text that found no window, per chat, in Hermes' plugin state
(on disk, so it survives a restart).

| Event | Result |
|---|---|
| Hermes sends text | Goes to the window named by `reply_to`, else the oldest open one, else the outbox |
| More text within 0.7 s | Joined into the same reply |
| Deadline passes first | "Still working" notice with the fetch button |
| Fetch pressed, answer ready | Delivered |
| Fetch pressed, still working | The new window waits and the answer arrives by itself |
| Text beyond 3 bubbles | First part sent with the fetch button, rest in the outbox |
| Kakao rejects the callback | Text goes to the outbox |
| Turn ends without text | Window stays open: Hermes may have queued the message. The next answer closes it |
| Shutdown | Unsent text goes to the outbox |

`send` returns `Receipt(success=False, final=False)`. In the SDK that means "accepted, the
transport will finish it", which is what the outbox guarantees.

Limits per chat: 20 windows, 20 held replies. An idle chat uses no memory.

If the block has no callback, the HTTP response itself is the window, with a 4 s deadline.

## Reconnecting after a plugin reload

Installing or updating any plugin makes Hermes load all of them again. It ends the services it gave us,
such as the outbox storage, but keeps our transport running when our own code did not change. Such a
transport can receive a message and can do nothing with it.

1. `plugin.py` registers a setup function. Hermes calls its cleanup just before it unloads us.
2. The cleanup tells every live transport that its services have ended.
3. The transport waits 2 s for the reload, lets a running answer finish (300 s at most), and calls
   `report_failure(retryable=True)`.
4. Hermes disconnects it and builds a new one with working services. Measured in Docker: answering
   again within about 6 s.

There is no polling. As a fallback, a message from a chat not in memory checks the storage first. If it
is gone, the user is asked to send the message again and step 3 starts. That message is not kept.

An answer that must go to the outbox after the services have ended cannot be saved. The log then has
`outbox not saved` with a count.

## Approvals

1. Hermes sends an `ApprovalCard` with a request ID. It is shown with 승인/거절 at once if a window
   is open, otherwise at the user's next message. It never goes to the outbox.
2. Several requests are shown one at a time, oldest first.
3. The button answers exactly that request ID, once only. Hermes refuses if it has ended, and the
   user is told so. Pressing 승인 for a request not yet seen shows it instead.
4. While a request waits, other text goes to Hermes marked as conversation, because Hermes would
   otherwise take a bare "yes" as an approval.
5. A command too long to show whole can only be denied.

Confirmations such as `/new` get 진행/취소, and questions with choices get one button per choice.

## Photos

Kakao sends a photo as a message that is only a signed `talk.kakaocdn.net` URL. After the
acknowledgement the plugin downloads it (images only, 20 MB, no redirects), stores it in Hermes'
media cache and passes it on as an attachment. The URL never reaches the model.

## Security

- The secret header authenticates Kakao. Kakao does not sign requests.
- Hermes' allowlist authorizes the person. It refuses everyone when empty.
- Callbacks go only to HTTPS on `kakao.com`, port 443, without redirects.
- `/yolo` and `/approvals` are refused, because they can switch approvals off.
- The listener binds 127.0.0.1. Expose only the webhook path through the tunnel.
