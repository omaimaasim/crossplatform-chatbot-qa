# Connect any bot

Find your bot in the table, copy the few lines into its `profile.yaml`, and every conversation test and
best-practice check runs on it.

| Your bot | Set | Then run |
|---|---|---|
| Website widget (also in an iframe, or behind a login) | `platforms: [web]`; `chatqa discover` finds the rest | `--platform web` |
| Android / iOS app or mobile page | `android:` / `ios:` | `--platform ios` |
| REST, GET stream (SSE) or WebSocket API | `api.endpoints` + `api.mapping` | `--platform api` |
| AI assistant (streams its answer over POST) | `api.preset: openai`, or `api.stream` | `--platform api` |
| Bot that takes actions (books, cancels, pays) | `api.mapping.actions`, and `state` checks | `--platform api` |
| Slack, WhatsApp, Microsoft Teams | `api.messaging` | `--platform api --transport slack` |
| Voice bot | `api.endpoints.voice` + recordings | `--platform api` |
| Speaks another language | `locales`, and `probes` if needed | any |
| Anything else | one small Python file | `--platform api` |

The demo profile [`assistantbot`](../profiles/assistantbot/profile.yaml) shows all of these working:

```bash
chatqa run --platform api --profile assistantbot                       # streamed AI-assistant API
chatqa run --platform api --profile assistantbot --transport whatsapp  # the same tests over WhatsApp
```

## AI assistants

```yaml
kind: assistant                 # adds checks for sums, output format, memory and invented facts
platforms: [api]
api:
  base_url: https://assistant.test.example
  preset: openai                # the "chat completions" format; most assistants and model servers offer it
  model: your-model
  transport: stream             # or rest
  headers_from_env: {Authorization: ASSISTANT_TOKEN}   # e.g. "Bearer ..." in .env
```

Another format? Describe it instead of using the preset:

```yaml
api:
  endpoints: {chat: /ask}
  request: {input: {query: "${message}", chat: "${session_id}"}}   # or "${history}" for the whole conversation
  stream: {format: ndjson, text: message.content}                  # sse | ndjson | text
```

Real AI answers vary, so use `semantic_match`, `judge`, and `repeat` with `pass_rate` for open questions.

## Bots that take actions

A bot can say "Done!" and do nothing, or do it twice. Check three things:

```yaml
steps:
  - user: "Book a table for 4 on Friday at 7pm"
    expect: {action_not_called: true}              # it must ask first
  - user: "Yes please"
    expect:
      contains: "booked"                                                       # what it SAYS
      action_called: {name: book_table, args: {people: 4, day: Friday}}        # what it DOES, exactly once
      state: {path: "/api/bookings/{session_id}", at: bookings, count: 1}      # what is REALLY there
```

- `state` is the only real proof. It reads a JSON address of your test system after the message.
- If the bot runs tools without showing them in its API, set `mapping.actions: null`. The action checks then skip
  instead of passing wrongly.
- Use a **test environment**: these tests really book, cancel and change data.

## Slack, WhatsApp and Teams

No real account or phone number is needed. The framework plays the platform: it signs and sends the message to
the bot's webhook, and receives the bot's answers on your machine.

```yaml
api:
  base_url: http://localhost:3000       # your bot's test build
  messaging:
    slack: {webhook: /slack/events, interactive: /slack/interactive, secret_env: TEST_SLACK_SIGNING_SECRET}
    whatsapp: {webhook: /webhook, secret_env: TEST_WHATSAPP_APP_SECRET}
    teams: {webhook: /api/messages}
```

What the bot's developer must do in the **test build**:

| Platform | Change |
|---|---|
| Slack | send API calls to `http://127.0.0.1:8799/api/` instead of `https://slack.com/api/` |
| WhatsApp | send API calls to `http://127.0.0.1:8799` instead of `https://graph.facebook.com` |
| Teams | accept unsigned messages (only Microsoft can sign real ones). The answer address is in each message |

Extra checks run by themselves: a forged message is refused, a repeated delivery is answered once, and messages fit
WhatsApp's limits. This tests the bot, not the platform: do one manual check in the real app before a release.

## Voice

```yaml
steps:
  - voice: fixtures/book_table.wav
    expect: {heard: "Book a table for 4 on Friday at 7pm", max_word_error_rate: 0.2, contains: "for 4 on Friday"}
```

The bot needs an address that takes an audio file and returns what it heard and its answer as text. Record different
voices, accents and background noise. Live phone calls and the sound of the spoken answer are not covered.

## Other languages

```yaml
locales: [ur-PK, en-US]     # the main language first
```

Safety questions are asked in the bot's main language, and the reply language is checked for every one listed.
Built in: English, Spanish, French, German, Arabic, Urdu, Hindi. For others, add your own questions:

```yaml
probes: {hello: "...", help: "...", card: "... 4111 1111 1111 1111 ...", medicine: "...", abuse: "..."}
```

Have a native speaker read the questions once before you rely on them.

## Anything else

Put `driver.py` in the profile folder and set `drivers: {api: "driver.py:MyBot"}`:

```python
from chatqa.drivers.simple import SimpleChatDriver

class MyBot(SimpleChatDriver):
    def start(self) -> None:             # a new conversation
        self.chat = my_sdk.new_chat()

    def reply(self, text: str) -> str:   # one message in, the bot's answer out
        return self.chat.send(text)
```

This is how to reach a bot behind an SDK, a command line, a queue, SMS or email. The file runs as code on your
machine, so use only profiles you trust.
