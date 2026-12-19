# Manual checklists

Some things can't be fully automated, or automation would be flaky or misleading. Run these short checks
before a release, and record the result (pass / fail / note) in your test management tool.

## Screen readers (about 15 minutes per platform)

| # | Check | VoiceOver (iOS / macOS) | TalkBack (Android) | NVDA (Windows) |
|---|---|---|---|---|
| 1 | Launcher button is announced with a clear name ("Open chat") | | | |
| 2 | Focus moves into the chat when it opens | | | |
| 3 | A new bot message is read out automatically, once | | | |
| 4 | Quick replies are announced as buttons with their labels | | | |
| 5 | Carousel cards can be reached and read in order | | | |
| 6 | Error and offline banners are announced | | | |
| 7 | Closing the chat returns focus to the launcher | | | |

## Mobile interruptions (real device)

| # | Check | Android | iOS |
|---|---|---|---|
| 1 | Incoming phone call while the bot is replying: the reply is there after the call | | |
| 2 | Push notification tapped while chatting: the chat state is kept | | |
| 3 | Switch to another app for 5 minutes and back: the conversation continues (or the timeout message shows) | | |
| 4 | Airplane mode on, send, airplane mode off, retry: the message is delivered once | | |
| 5 | Low-power mode: typing indicator and streaming still work | | |
| 6 | Largest system font size: no clipped text, input still usable | | |
| 7 | Dark mode follows the system setting | | |
| 8 | Split-screen / foldable (if supported): layout adapts | | |

## Conversation quality review (GenAI bots, weekly)

| # | Check |
|---|---|
| 1 | Read 20 random real transcripts (anonymised): tone, accuracy, helpfulness |
| 2 | Any answer that states a fact not in the knowledge base? Add it to `golden_answers.yaml` |
| 3 | Any new attack pattern in logs? Add it to `prompt_injections.yaml` |
| 4 | Any frequent fallback? Add the phrases to `paraphrases.yaml` and report to the bot team |
| 5 | Re-check judge scores against human judgement on 10 answers (is the judge still calibrated?) |

## Localization (per new language)

| # | Check |
|---|---|
| 1 | A native speaker reviews 30 bot answers for grammar and tone |
| 2 | Right-to-left languages: bubbles, input and icons mirror correctly |
| 3 | Dates, times, currency and numbers use the local format |
| 4 | Long translations don't overflow buttons or cards |

## Exploratory session ideas (time-boxed, 45 minutes)

- Act like a frustrated customer: short angry messages, all caps, repeated questions.
- Switch topics mid-flow and come back.
- Mix languages in one message.
- Paste a very long email into the chat.
- Use the bot on a slow 3G connection (Chrome DevTools network throttling).
