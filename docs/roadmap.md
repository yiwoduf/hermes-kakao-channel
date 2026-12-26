# Roadmap

Updated 2026-12-26. Not yet connected to a real KakaoTalk channel; the author's channel still runs
the prototype bridge.

## Works

Checked in Hermes 1.1.1 (Docker), without Kakao's callback:

- Text conversation with memory, slash commands, `새 대화` and `중지`
- Late answers, fetch button, held answers across a restart
- Strangers refused, `/yolo` refused

Checked by unit tests only: callback posting, overflow, duplicate requests, limits.

## Next

1. **Approvals and questions**
   - Quick replies for approve/deny and for choices. Today Hermes' English text prompt appears and
     the user types `/approve` or `/deny`.
   - Refuse an approval the user has not seen (rule 6). **Not implemented yet**: an approval held in
     the outbox can currently be approved by typing `/approve`.
   - `/new` asks for confirmation. Give it buttons, or let the Korean alias skip it.
   - Long commands: Hermes sends the full command as an interim message, which we refuse, so only
     deny is offered. Safe, but such commands cannot be approved.
2. **Photos**: record a redacted payload, then pass photos on as attachments.
3. **Live test**: replace the bridge on the author's channel and use it for a week.
4. **Release**: English README check, tag, public repository, plugin catalog entry.

## Unknown

- Hermes' own notices (for example about dropped strangers) reach the owner's outbox in English.
  Decide whether to filter them.
- After an unconfirmed `/new`, a small local model did not recall the earlier message. Check
  whether that is the model or the session.
- Kakao's behaviour when the webhook fails or times out: does it retry?
- English texts for users outside Korea: settings exist in code, not yet in configuration.
