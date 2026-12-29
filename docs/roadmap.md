# Roadmap

Updated 2026-12-28. Running on the author's KakaoTalk channel since 2026-12-25, 19:04 CST; the live
test is in progress. Confirmed there so far: answers by callback, a real photo, `/new`, the fetch
button, and approve and deny (an approved email was sent, a denied one was not).

## Works

Checked in Hermes 1.1.1 (Docker), without Kakao's callback:

- Text conversation with memory, slash commands, `새 대화` and `중지`
- Late answers, fetch button, held answers across a restart
- Strangers refused, `/yolo` and `/approvals` refused
- Approve and deny buttons, checked by their effect on a file; typing "yes" does not approve
- Buttons to confirm `/new`
- Photos reach the model (with a local test picture in place of Kakao's file server)
- Recovers by itself after Hermes reloads its plugins, three times in a row and after a change to our
  own code. The version before it stayed broken in the same setup. Not yet seen on the live channel

Checked by unit tests only: callback posting, photo download, overflow, duplicate requests, limits,
several approvals in a row, expired approvals, questions with choices.

## Next

1. **Live test**: use it on the author's channel for a week. Still to see there: an answer that takes
   more than five minutes, and one too long for a single reply.
2. **Korean notices**: approval details and confirmations arrive in Hermes' language setting.
   Check them with Hermes set to Korean.
3. **Release**: tag, public repository. The official catalog has to wait (decision 7).

## Unknown

- Any held text adds the fetch button to every reply until it is fetched. Hermes' restart notice did
  this on the live channel. It is now switched off in the setup guide, because a plugin cannot set
  that default. Decide whether scheduled results should be announced more clearly than by a button.
- Hermes' own notices (for example about dropped strangers) reach the owner's outbox in English.
  Decide whether to filter them.
- After an unconfirmed `/new`, a small local model did not recall the earlier message. Check
  whether that is the model or the session.
- Kakao's behaviour when the webhook fails or times out: does it retry?
- English texts for users outside Korea: settings exist in code, not yet in configuration.
