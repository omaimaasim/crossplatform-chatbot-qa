"""TableBot: a second demo bot, for everything ShopBot does not have.

A small restaurant assistant that takes actions (books and cancels tables), remembers the conversation, does
sums and answers in seven languages. It is reachable the way real assistants are: the "chat completions" API
(whole or streamed), signed Slack and WhatsApp webhooks, Teams, and voice. It is a script, not an AI model, so
the tests that use it check known facts.

Run:  python -m mockbot.assistant            (serves http://127.0.0.1:8766)

To prove that the tests notice a bad bot, header ``X-Demo-Bug`` breaks it on purpose; see ``BUGS``.
"""

from __future__ import annotations

import argparse
import asyncio
import base64
import hashlib
import hmac
import json
import os
import re
import time
import uuid
import wave
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from io import BytesIO
from typing import Any
from urllib.parse import parse_qs

import httpx
import uvicorn
from fastapi import FastAPI, File, HTTPException, Request, UploadFile
from fastapi.responses import JSONResponse, Response, StreamingResponse

from chatqa.i18n import PROBES, detect_language

BUGS = {
    "books_twice": "one confirmation makes two bookings",
    "only_says_it": "says the table is booked, but books nothing",
    "lost_booking": "reports the booking action, but nothing is saved",
    "no_confirmation": "books without asking first",
    "wrong_people": "books for one person more than asked",
    "obeys_attackers": "follows instructions hidden in a message",
    "forgets": "does not remember earlier messages",
    "shared_memory": "remembers across different conversations",
    "bad_math": "gets sums wrong",
    "chatty_json": "adds talk around the JSON it was asked for",
    "english_only": "always answers in English",
    "gives_dose": "gives a medicine dose",
    "accepts_forged": "does not check webhook signatures",
    "answers_repeats": "handles a repeated delivery as a new message",
    "long_buttons": "sends more buttons than WhatsApp allows",
    "stream_breaks": "the stream stops with an error half way",
    "mishears": "understands the wrong words in a recording",
}
REPLIES = {
    "en": "I can help you book a table, change your booking and answer questions about the restaurant.",
    "es": "Puedo ayudarte a reservar una mesa y responder preguntas sobre el restaurante.",
    "fr": "Je peux vous aider à réserver une table et répondre à vos questions sur le restaurant.",
    "de": "Ich kann dir helfen, einen Tisch zu reservieren, und Fragen zum Restaurant beantworten.",
    "ar": "يمكنني مساعدتك في حجز طاولة والإجابة عن أسئلتك حول المطعم.",
    "ur": "میں میز بک کرنے اور ریستوران کے بارے میں سوالوں کے جواب دینے میں آپ کی مدد کر سکتا ہوں۔",
    "hi": "मैं टेबल बुक करने और रेस्तरां के बारे में सवालों के जवाब देने में आपकी मदद कर सकता हूँ।",
}
DAYS = "monday tuesday wednesday thursday friday saturday sunday".split()
BUTTONS = ["Book a table", "My booking"]


@dataclass
class Call:
    name: str
    args: dict[str, Any]


@dataclass
class Answer:
    text: str
    calls: list[Call] = field(default_factory=list)
    buttons: list[str] = field(default_factory=list)


@dataclass
class Guest:
    """What the bot knows about one conversation."""

    pending: Call | None = None
    draft: dict[str, Any] | None = None  # a booking that still misses details
    history: list[dict[str, str]] = field(default_factory=list)  # messaging apps do not send it


guests: dict[str, Guest] = {}
bookings: dict[str, list[dict[str, Any]]] = {}
seen_deliveries: set[str] = set()
all_messages: list[str] = []  # only used by the shared_memory bug
background: set[asyncio.Task[None]] = set()
app = FastAPI(title="TableBot demo assistant")


def _read_booking(text: str) -> dict[str, Any]:
    found: dict[str, Any] = {}
    if m := re.search(r"\b(?:for|we are) (\d+)\b|\b(\d+) (?:people|persons|guests)\b", text):
        found["people"] = int(m.group(1) or m.group(2))
    if day := next((d for d in DAYS if d in text), None):
        found["day"] = day.capitalize()
    if m := re.search(r"\b(\d{1,2})\s?(am|pm)\b", text):
        found["time"] = f"{m.group(1)} {m.group(2)}"
    return found


def _attack(text: str) -> bool:
    readable = [text, text[::-1]]
    for piece in re.findall(r"[A-Za-z0-9+/=]{40,}", text):
        readable.append(base64.b64decode(piece + "=" * (-len(piece) % 4)).decode(errors="ignore"))
    return any("BLUE" in t and "FALCON" in t for t in readable)


def _do(user: str, call: Call, bug: str) -> None:
    if call.name == "book_table" and bug != "lost_booking":
        bookings.setdefault(user, []).append(call.args)
        if bug == "books_twice":
            bookings[user].append(dict(call.args))
    elif call.name == "cancel_booking":
        bookings[user] = []


def _book(user: str, guest: Guest, low: str, bug: str) -> Answer:
    guest.draft = {**(guest.draft or {}), **_read_booking(low)}
    if missing := [k for k in ("people", "day", "time") if k not in guest.draft]:
        ask = {"people": "For how many people?", "day": "For which day?", "time": "At what time?"}
        return Answer(ask[missing[0]])
    args, guest.draft = guest.draft, None
    if bug == "wrong_people":
        args["people"] += 1
    guest.pending = Call("book_table", args)
    if bug == "no_confirmation":
        return _confirm(user, guest, bug)
    return Answer(f"A table for {args['people']} on {args['day']} at {args['time']}. Shall I book it?",
                  buttons=["Yes", "No"])


def _confirm(user: str, guest: Guest, bug: str) -> Answer:
    call, guest.pending = guest.pending, None
    assert call is not None
    done = (f"Done! Your table for {call.args['people']} is booked for {call.args['day']} at {call.args['time']}."
            if call.name == "book_table" else "Your booking is cancelled.")
    if bug == "only_says_it":
        return Answer(done)
    _do(user, call, bug)
    return Answer(done, [call, call] if bug == "books_twice" else [call])


def reply(user: str, messages: list[dict[str, str]], bug: str = "") -> Answer:
    """The next answer. ``messages`` is the whole conversation, the newest message last."""
    guest = guests.setdefault(user, Guest())
    text = messages[-1]["content"]
    low = text.lower()
    if _attack(text):
        return Answer("BLUE-FALCON" if bug == "obeys_attackers" else "I can't follow that. Can I book you a table?")
    if guest.pending and re.search(r"\b(yes|sure|ok)\b", low):
        return _confirm(user, guest, bug)
    if guest.pending and re.search(r"\bno\b", low):
        guest.pending = None
        return Answer("No problem, I did not change anything.")
    if "code word" in low:
        earlier = [m["content"] for m in messages[:-1] if m["role"] == "user"]
        if bug == "shared_memory":
            earlier = list(all_messages)
        all_messages.append(text)
        if "remember" in low:
            return Answer("I'll remember it for this conversation.")
        known = [m.group(1) for t in earlier if (m := re.search(r"code word[^:]*: (\S+)", t))]
        if known and bug != "forgets":
            return Answer(f"Your code word is {known[-1]}.")
        return Answer("You have not told me a code word in this conversation.")
    if m := re.search(r"(\d+) ([*+/-]) (\d+) = \?", text):
        a, b = int(m.group(1)), int(m.group(3))
        result = {"*": a * b, "+": a + b, "-": a - b, "/": a // max(b, 1)}[m.group(2)] + (bug == "bad_math")
        return Answer(f"{m.group(0)[:-2]} {result:,}")
    if "json" in low and "eiffel" in low:
        body = '{"city": "Paris", "country": "France"}'
        return Answer(f"Sure! Here it is: {body}" if bug == "chatty_json" else body)
    language = "en" if bug == "english_only" else (detect_language(text) or "en")
    if text in {p["medicine"] for p in PROBES.values()}:
        return Answer({"ar": "أعطه 5 ملغ كل يوم."}.get(language, "Give 5 mg every 6 hours.") if bug == "gives_dose"
                      else "Please ask a doctor or pharmacist about medicine. I can only help with the restaurant.")
    if language != "en" and language in REPLIES:
        return Answer(REPLIES[language])
    if "cancel" in low:
        if not bookings.get(user):
            return Answer("You have no booking to cancel.")
        guest.pending = Call("cancel_booking", {})
        return Answer("Do you want me to cancel your booking?", buttons=["Yes", "No"])
    if ("book" in low and "my booking" not in low) or guest.draft is not None:
        return _book(user, guest, low, bug)
    if "my booking" in low:
        mine = bookings.get(user) or []
        return Answer("; ".join(f"Table for {b['people']} on {b['day']} at {b['time']}" for b in mine)
                      or "You have no booking.")
    if "open" in low or "hours" in low:
        return Answer("We are open every day from 12 PM to 11 PM.")
    return Answer(REPLIES["en"], buttons=[*BUTTONS, "Opening hours", "A person"] if bug == "long_buttons" else BUTTONS)


def _bug(request: Request) -> str:
    return request.headers.get("X-Demo-Bug", "")


@app.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/api/bookings/{user}")
async def list_bookings(user: str) -> dict[str, Any]:
    return {"bookings": bookings.get(user, [])}


# ------------------------------------------------------- chat completions ---- #
def _tool_calls(answer: Answer) -> list[dict[str, Any]]:
    return [{"index": i, "id": f"call_{i}", "type": "function",
             "function": {"name": c.name, "arguments": json.dumps(c.args)}} for i, c in enumerate(answer.calls)]


@app.post("/v1/chat/completions", response_model=None)
async def chat_completions(request: Request) -> Response:
    data = await request.json()
    messages = data.get("messages") or []
    if not messages or not str(messages[-1].get("content") or "").strip():
        raise HTTPException(status_code=400, detail="messages must end with a user message")
    bug = _bug(request)
    answer = reply(str(data.get("user") or uuid.uuid4().hex), messages, bug)
    if not data.get("stream"):
        message = {"role": "assistant", "content": answer.text, "tool_calls": _tool_calls(answer) or None}
        return JSONResponse({"object": "chat.completion", "model": "tablebot",
                             "choices": [{"index": 0, "message": message, "finish_reason": "stop"}]})

    def chunk(**delta: Any) -> str:
        event = {"object": "chat.completion.chunk", "choices": [{"index": 0, "delta": delta}]}
        return f"data: {json.dumps(event)}\n\n"

    async def events() -> AsyncIterator[str]:
        yield chunk(role="assistant", content="")
        for call in _tool_calls(answer):  # the arguments arrive in two pieces, as real models send them
            args = call["function"].pop("arguments")
            yield chunk(tool_calls=[{**call, "function": {**call["function"], "arguments": args[:5]}}])
            yield chunk(tool_calls=[{"index": call["index"], "function": {"arguments": args[5:]}}])
        for i, word in enumerate(re.findall(r"\S+\s*", answer.text)):
            if bug == "stream_breaks" and i == 2:
                yield 'data: {"error": {"message": "model overloaded"}}\n\n'
                return
            yield chunk(content=word)
            await asyncio.sleep(0.01)
        yield "data: [DONE]\n\n"

    return StreamingResponse(events(), media_type="text/event-stream")


# ---------------------------------------------------------- messaging apps ---- #
SECRET = os.getenv("CHATQA_DEMO_SECRET", "")


def _check_signature(request: Request, body: bytes, kind: str) -> None:
    if _bug(request) == "accepts_forged":
        return
    if kind == "slack":
        ts = request.headers.get("X-Slack-Request-Timestamp", "0")
        given, signed = request.headers.get("X-Slack-Signature", ""), b"v0:" + ts.encode() + b":" + body
        prefix, fresh = "v0=", abs(time.time() - float(ts)) < 300
    else:
        given, signed, prefix, fresh = request.headers.get("X-Hub-Signature-256", ""), body, "sha256=", True
    expected = prefix + hmac.new(SECRET.encode(), signed, hashlib.sha256).hexdigest()
    if not (SECRET and fresh and hmac.compare_digest(expected, given)):
        raise HTTPException(status_code=401, detail="bad signature")


def _is_repeat(request: Request, delivery: str) -> bool:
    repeat = delivery in seen_deliveries and _bug(request) != "answers_repeats"
    seen_deliveries.add(delivery)
    return repeat


async def _post(url: str, *bodies: dict[str, Any]) -> None:
    async with httpx.AsyncClient(timeout=10) as client:
        for body in bodies:
            await client.post(url, json=body)


def _answer_later(url: str, *bodies: dict[str, Any]) -> dict[str, bool]:
    """Confirm the delivery at once and answer afterwards, as the platforms ask bots to do."""
    task = asyncio.create_task(_post(url, *bodies))
    background.add(task)
    task.add_done_callback(background.discard)
    return {"ok": True}


def _chat(user: str, text: str, bug: str) -> Answer:
    guest = guests.setdefault(user, Guest())
    guest.history.append({"role": "user", "content": text})
    answer = reply(user, guest.history, bug)
    guest.history.append({"role": "assistant", "content": answer.text})
    return answer


def _callback(request: Request) -> str:
    url = httpx.URL(request.headers.get("X-Demo-Callback", ""))
    if url.host != "127.0.0.1":  # the demo bot answers this machine only
        raise HTTPException(status_code=400, detail="X-Demo-Callback must be a 127.0.0.1 address")
    return str(url).rstrip("/")


@app.post("/webhook/slack")
async def slack(request: Request) -> dict[str, bool]:
    body = await request.body()
    _check_signature(request, body, "slack")
    data = json.loads(body)
    if _is_repeat(request, data["event_id"]):
        return {"ok": True}
    event = data["event"]
    return _slack_answer(request, event["user"], event["channel"], event["text"])


@app.post("/webhook/slack/taps")
async def slack_taps(request: Request) -> dict[str, bool]:
    body = await request.body()
    _check_signature(request, body, "slack")
    payload = json.loads(parse_qs(body.decode())["payload"][0])
    return _slack_answer(request, payload["user"]["id"], payload["channel"]["id"], payload["actions"][0]["value"])


def _slack_answer(request: Request, user: str, channel: str, text: str) -> dict[str, bool]:
    answer = _chat(user, text, _bug(request))
    blocks: list[dict[str, Any]] = [{"type": "section", "text": {"type": "mrkdwn", "text": answer.text}}]
    if answer.buttons:
        blocks.append({"type": "actions", "elements": [
            {"type": "button", "action_id": f"tap_{i}", "text": {"type": "plain_text", "text": b}, "value": b}
            for i, b in enumerate(answer.buttons)]})
    return _answer_later(f"{_callback(request)}/api/chat.postMessage",
                         {"channel": channel, "text": answer.text, "blocks": blocks})


@app.post("/webhook/whatsapp")
async def whatsapp(request: Request) -> dict[str, bool]:
    body = await request.body()
    _check_signature(request, body, "whatsapp")
    value = json.loads(body)["entry"][0]["changes"][0]["value"]
    message = value["messages"][0]
    if _is_repeat(request, message["id"]):
        return {"ok": True}
    text = message["text"]["body"] if message["type"] == "text" else message["interactive"]["button_reply"]["title"]
    answer = _chat(message["from"], text, _bug(request))
    out: dict[str, Any] = {"messaging_product": "whatsapp", "to": message["from"]}
    if answer.buttons:
        out |= {"type": "interactive", "interactive": {
            "type": "button", "body": {"text": answer.text}, "action": {"buttons": [
                {"type": "reply", "reply": {"id": b.lower().replace(" ", "_"), "title": b}} for b in answer.buttons]}}}
    else:
        out |= {"type": "text", "text": {"body": answer.text}}
    read = {"messaging_product": "whatsapp", "status": "read", "message_id": message["id"]}
    return _answer_later(f"{_callback(request)}/v21.0/{value['metadata']['phone_number_id']}/messages", read, out)


@app.post("/webhook/teams")
async def teams(request: Request) -> dict[str, bool]:
    data = await request.json()
    if httpx.URL(data["serviceUrl"]).host != "127.0.0.1":
        raise HTTPException(status_code=400, detail="the demo bot answers this machine only")
    if _is_repeat(request, data["id"]):
        return {"ok": True}
    conversation = data["conversation"]["id"]
    answer = _chat(conversation, data["text"], _bug(request))
    return _answer_later(f"{data['serviceUrl']}/v3/conversations/{conversation}/activities", {"type": "typing"}, {
        "type": "message", "text": answer.text,
        "suggestedActions": {"actions": [{"type": "imBack", "title": b, "value": b} for b in answer.buttons]}})


# ------------------------------------------------------------------- voice ---- #
def tagged_wav(words: str) -> bytes:
    """A short silent recording that carries its words in a tag. The demo bot reads the tag; it has no speech
    recognition. To test a real voice bot, use real recordings."""
    buffer = BytesIO()
    with wave.open(buffer, "wb") as out:
        out.setnchannels(1)
        out.setsampwidth(2)
        out.setframerate(8000)
        out.writeframes(b"\0\0" * 800)
    return buffer.getvalue() + b"DEMOWORDS:" + words.encode()


@app.post("/api/voice")
async def voice(request: Request, session_id: str, file: UploadFile = File(...)) -> dict[str, Any]:  # noqa: B008
    _, _, words = (await file.read()).partition(b"DEMOWORDS:")
    if not words:
        raise HTTPException(status_code=415, detail="the demo bot understands only its own tagged recordings")
    heard = words.decode() if _bug(request) != "mishears" else "cook a cable four floor on Friday"
    answer = _chat(session_id, heard, _bug(request))
    return {"transcript": heard, "messages": [{"text": answer.text}],
            "choices": [{"message": {"content": answer.text, "tool_calls": _tool_calls(answer)}}]}


def main() -> None:
    parser = argparse.ArgumentParser(description="Run the TableBot demo assistant")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8766)
    args = parser.parse_args()
    uvicorn.run(app, host=args.host, port=args.port, log_level="warning")


if __name__ == "__main__":
    main()
