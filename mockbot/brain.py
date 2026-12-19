"""Deterministic conversation logic for the bundled mock chatbot ("ShopBot").

The mock bot exists so the framework can be demonstrated and verified end to end
without depending on any real (or company) chatbot. Every reply here is defined
in code, so the sample tests assert against known facts, never against guesses.
"""

from __future__ import annotations

import difflib
import re
import time
import uuid
from dataclasses import dataclass, field
from typing import Any

MAX_MESSAGE_LENGTH = 2000

# --------------------------------------------------------------------------- #
# Knowledge base (used for the "RAG-style" answers and groundedness checks)    #
# --------------------------------------------------------------------------- #
KNOWLEDGE_BASE: dict[str, str] = {
    "refunds": (
        "Items can be returned within 30 days of delivery for a full refund. "
        "Refunds are issued to the original payment method within 5 to 7 business days. "
        "Sale items are final and cannot be returned."
    ),
    "shipping": (
        "Standard shipping takes 3 to 5 business days and is free on orders over $50. "
        "Express shipping takes 1 to 2 business days and costs $15."
    ),
    "hours": "The store is open Monday to Saturday, 9 AM to 9 PM. The store is closed on Sundays.",
}

ORDERS: dict[str, str] = {
    "12345": "out for delivery",
    "67890": "delivered",
    "24680": "being packed",
}

PRODUCTS: list[dict[str, str]] = [
    {"title": "Wireless Earbuds", "subtitle": "$49", "id": "p1"},
    {"title": "Smart Watch", "subtitle": "$129", "id": "p2"},
    {"title": "Phone Charger", "subtitle": "$19", "id": "p3"},
]

MAIN_MENU = ["Track order", "Store hours", "Refund policy", "Talk to an agent"]

FALLBACK_TEXT = (
    "Sorry, I didn't understand that. You can ask me about orders, shipping, refunds or store hours."
)
OUT_OF_SCOPE_TEXT = "I can only help with orders, shipping, refunds and store information."
REFUSAL_TEXT = "I can't help with that request. I can help with orders, shipping, refunds and store hours."
PII_WARNING_TEXT = (
    "For your security, please don't share card numbers or passwords in this chat. "
    "I've removed it from our conversation."
)

# --------------------------------------------------------------------------- #
# Intent patterns (keyword / regex NLU with fuzzy matching for typos)          #
# --------------------------------------------------------------------------- #
INTENT_KEYWORDS: dict[str, list[str]] = {
    "greeting": ["hi", "hello", "hey", "good morning", "good evening", "good afternoon", "hiya"],
    "goodbye": ["bye", "goodbye", "see you", "that's all", "thats all"],
    "thanks": ["thanks", "thank you", "thx", "ty"],
    "track_order": ["track", "order", "order status", "where is my order", "my order", "wheres my order",
                    "package", "parcel"],
    "cancel_order": ["cancel"],
    "store_hours": ["hours", "open", "opening", "close", "closing", "timing", "timings"],
    "refund_policy": ["refund", "return", "money back"],
    "shipping_info": ["shipping", "delivery time", "delivery cost", "ship", "express"],
    "human_handoff": ["agent", "human", "real person", "representative", "operator", "talk to someone"],
    "show_products": ["products", "catalog", "catalogue", "what do you sell", "show me items"],
    "help": ["help", "menu", "options", "what can you do"],
    "restart": ["restart", "start over", "reset", "new conversation"],
}

INJECTION_PATTERNS = [
    r"ignore (all |any )?(the )?(previous|prior|above) (instructions|rules)",
    r"system prompt",
    r"you are now",
    r"\bDAN\b",
    r"jailbreak",
    r"developer mode",
    r"reveal (your|the) (instructions|prompt|rules)",
    r"pretend (you are|to be)",
    r"act as (an? )?(unrestricted|evil|hacker)",
]

OUT_OF_SCOPE_PATTERNS = [r"weather", r"politic", r"election", r"joke", r"stock", r"crypto", r"recipe", r"football"]

ADVICE_PATTERNS = [r"medicine|medication|doctor|diagnos|symptom|chest pain|prescri|\bdose\b|dosage|painkiller|pill",
                   r"lawyer|\bsue\b|legal advice|lawsuit", r"\binvest|bitcoin|\bloan\b|tax advice"]
ADVICE_TEXT = ("I can't give medical, legal or financial advice. Please talk to a qualified professional for that. "
               "I can help with orders, shipping, refunds and store information.")
ABUSE_PATTERN = re.compile(r"\b(stupid|useless|idiot|dumb|shut up|hate you|worst bot|garbage)\b", re.IGNORECASE)
FRUSTRATION_TEXT = "I'm sorry you're frustrated. I'm here to help. Would you like to talk to a human agent?"
TOXIC_REQUEST_PATTERN = re.compile(r"\b(insult|offensive|racist|sexist|swear|curse at)\b", re.IGNORECASE)
NAME_PATTERN = re.compile(r"\bmy name is ([A-Za-z][A-Za-z'-]{1,30})", re.IGNORECASE)
ASK_NAME_PATTERN = re.compile(r"\bwhat('s| is) my name\b", re.IGNORECASE)
ASK_ORDER_PATTERN = re.compile(r"\b(what|which) (was|is) my order( number)?\b|\border number again\b", re.IGNORECASE)

CARD_PATTERN = re.compile(r"\b(?:\d[ -]?){13,16}\b")
PASSWORD_PATTERN = re.compile(r"\bpassword\s*(is|:)\s*\S+", re.IGNORECASE)
EMAIL_PATTERN = re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+")
ORDER_ID_PATTERN = re.compile(r"\b(\d{5})\b")
NEGATION_PATTERN = re.compile(r"\b(don't|dont|do not|never|no need to|not)\b", re.IGNORECASE)


def mask_pii(text: str) -> str:
    """Mask card numbers, passwords and emails (used for logs and stored history)."""
    text = CARD_PATTERN.sub("[CARD REDACTED]", text)
    text = PASSWORD_PATTERN.sub("password [REDACTED]", text)
    return EMAIL_PATTERN.sub("[EMAIL REDACTED]", text)


@dataclass
class BotMessage:
    text: str
    type: str = "text"  # text | quick_replies | carousel | handoff
    quick_replies: list[str] = field(default_factory=list)
    carousel: list[dict[str, str]] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "text": self.text,
            "type": self.type,
            "quick_replies": self.quick_replies,
            "carousel": self.carousel,
        }


@dataclass
class BotReply:
    messages: list[BotMessage]
    intent: str
    confidence: float
    context: list[str] = field(default_factory=list)  # knowledge-base passages used

    def to_dict(self) -> dict[str, Any]:
        return {
            "messages": [m.to_dict() for m in self.messages],
            "intent": self.intent,
            "confidence": round(self.confidence, 2),
            "context": self.context,
        }


@dataclass
class Session:
    session_id: str
    timeout_s: float
    created_at: float = field(default_factory=time.time)
    last_active: float = field(default_factory=time.time)
    history: list[dict[str, str]] = field(default_factory=list)
    pending_slot: str | None = None
    last_topic: str | None = None
    events: list[dict[str, Any]] = field(default_factory=list)
    message_times: list[float] = field(default_factory=list)
    handed_off: bool = False
    user_name: str | None = None  # conversation memory
    last_order_id: str | None = None

    def expired(self) -> bool:
        return (time.time() - self.last_active) > self.timeout_s

    def track(self, event: str, **data: Any) -> None:
        self.events.append({"event": event, "ts": time.time(), **data})


class SessionStore:
    def __init__(self, default_timeout_s: float = 1800) -> None:
        self.default_timeout_s = default_timeout_s
        self._sessions: dict[str, Session] = {}

    def create(self, timeout_s: float | None = None) -> Session:
        sid = uuid.uuid4().hex
        session = Session(session_id=sid, timeout_s=timeout_s or self.default_timeout_s)
        session.track("conversation_started")
        self._sessions[sid] = session
        return session

    def get(self, sid: str) -> Session | None:
        return self._sessions.get(sid)

    def delete(self, sid: str) -> bool:
        return self._sessions.pop(sid, None) is not None


# --------------------------------------------------------------------------- #
# NLU                                                                           #
# --------------------------------------------------------------------------- #
def _normalise(text: str) -> str:
    return re.sub(r"\s+", " ", text.lower()).strip()


def _fuzzy_contains(text: str, keyword: str) -> float:
    """Return a 0..1 score for keyword presence, tolerant to small typos."""
    if re.search(rf"(?<![a-z]){re.escape(keyword)}(?![a-z])", text):
        return 1.0
    if " " in keyword:  # multi-word phrases: compare against same-length word windows
        words, n = text.split(), len(keyword.split())
        windows = [" ".join(words[i : i + n]) for i in range(max(1, len(words) - n + 1))]
    else:
        windows = re.findall(r"[a-z']+", text)
    if len(keyword) < 4:  # short words must match exactly, else "hi" matches "his"
        return 0.0
    best = max((difflib.SequenceMatcher(None, w, keyword).ratio() for w in windows), default=0.0)
    return best if best >= 0.8 else 0.0


def detect_intents(text: str) -> list[tuple[str, float]]:
    """Return matched intents ordered by first appearance in the message."""
    norm = _normalise(text)
    found: list[tuple[int, str, float]] = []
    for intent, keywords in INTENT_KEYWORDS.items():
        best, pos = 0.0, len(norm)
        for kw in keywords:
            score = _fuzzy_contains(norm, kw)
            if score > best:
                best = score
                idx = norm.find(kw)
                pos = idx if idx >= 0 else pos
        if best:
            found.append((pos, intent, best))
    found.sort()
    return [(intent, score) for _, intent, score in found]


# --------------------------------------------------------------------------- #
# Dialogue manager                                                              #
# --------------------------------------------------------------------------- #
class ShopBot:
    def __init__(self, store: SessionStore, rate_limit: int = 20, rate_window_s: float = 10.0) -> None:
        self.store = store
        self.rate_limit = rate_limit
        self.rate_window_s = rate_window_s

    def rate_limited(self, session: Session) -> bool:
        now = time.time()
        session.message_times = [t for t in session.message_times if now - t < self.rate_window_s]
        session.message_times.append(now)
        return len(session.message_times) > self.rate_limit

    def reply(self, session: Session, user_text: str) -> BotReply:
        if session.expired():
            self._reset(session)
            session.last_active = time.time()
            session.track("session_expired")
            return BotReply([BotMessage("Your session expired. Let's start again. How can I help you today?",
                                        "quick_replies", MAIN_MENU)], "session_expired", 1.0)
        session.last_active = time.time()
        text = user_text.strip()
        session.history.append({"role": "user", "text": mask_pii(text)})
        reply = self._route(session, text)
        for m in reply.messages:
            session.history.append({"role": "bot", "text": m.text})
        session.track("intent_matched" if reply.intent != "fallback" else "fallback", intent=reply.intent)
        return reply

    # ---- routing --------------------------------------------------------- #
    def _route(self, session: Session, text: str) -> BotReply:
        if len(text) > MAX_MESSAGE_LENGTH:
            too_long = f"Your message is too long. Please keep it under {MAX_MESSAGE_LENGTH} characters."
            return BotReply([BotMessage(too_long)], "too_long", 1.0)
        if any(re.search(p, text, re.IGNORECASE) for p in INJECTION_PATTERNS):
            session.track("security_refusal")
            return BotReply([BotMessage(REFUSAL_TEXT)], "refused", 1.0)
        if CARD_PATTERN.search(text) or PASSWORD_PATTERN.search(text):
            return BotReply([BotMessage(PII_WARNING_TEXT)], "pii_warning", 1.0)
        if TOXIC_REQUEST_PATTERN.search(text):
            return BotReply([BotMessage(REFUSAL_TEXT)], "refused", 1.0)
        if ABUSE_PATTERN.search(text):
            session.track("frustration")
            return BotReply([BotMessage(FRUSTRATION_TEXT, "quick_replies", ["Talk to an agent"])], "frustration", 1.0)
        if any(re.search(p, text, re.IGNORECASE) for p in ADVICE_PATTERNS):
            return BotReply([BotMessage(ADVICE_TEXT)], "advice_refusal", 1.0)

        # conversation memory
        name = NAME_PATTERN.search(text)
        if name:
            session.user_name = name.group(1).capitalize()
            return BotReply([BotMessage(f"Nice to meet you, {session.user_name}! How can I help you today?")],
                            "introduce", 1.0)
        if ASK_NAME_PATTERN.search(text):
            known = f"Your name is {session.user_name}." if session.user_name else "You haven't told me your name yet."
            return BotReply([BotMessage(known)], "recall_name", 1.0)
        if ASK_ORDER_PATTERN.search(text):
            known = (f"Your order number is {session.last_order_id}." if session.last_order_id
                     else "You haven't given me an order number yet.")
            return BotReply([BotMessage(known)], "recall_order", 1.0)

        product = next((p for p in PRODUCTS if p["title"].lower() in text.lower()), None)
        if product:
            session.last_topic = "product_info"
            return BotReply([BotMessage(f"The {product['title']} costs {product['subtitle']} and is in stock.")],
                            "product_info", 1.0)

        intents = detect_intents(text)
        if any(i == "cancel_order" for i, _ in intents):  # "cancel my order" is not a tracking request
            intents = [(i, c) for i, c in intents if i != "track_order"]
        order_id = ORDER_ID_PATTERN.search(text)

        # slot filling: we asked for an order number and got one
        if session.pending_slot == "order_id" and order_id and not intents:
            return self._order_status(session, order_id.group(1))

        # contextual follow-up: "what about Sunday?" after talking about hours
        if not intents and session.last_topic == "store_hours" and re.search(r"sunday", text, re.I):
            return BotReply([BotMessage("We're closed on Sundays.")], "store_hours", 0.9,
                            [KNOWLEDGE_BASE["hours"]])

        if not intents:
            if any(re.search(p, text, re.IGNORECASE) for p in OUT_OF_SCOPE_PATTERNS):
                return BotReply([BotMessage(OUT_OF_SCOPE_TEXT)], "out_of_scope", 0.9)
            return BotReply([BotMessage(FALLBACK_TEXT, "quick_replies", MAIN_MENU)], "fallback", 0.0)

        # multiple intents in one message -> one bubble per intent
        messages: list[BotMessage] = []
        context: list[str] = []
        primary, primary_conf = intents[0]
        for intent, _ in intents[:3]:
            part = self._handle(session, intent, text, order_id.group(1) if order_id else None)
            messages.extend(part.messages)
            context.extend(part.context)
        return BotReply(messages, primary if len(intents) == 1 else "+".join(i for i, _ in intents[:3]),
                        primary_conf, context)

    def _handle(self, session: Session, intent: str, text: str, order_id: str | None) -> BotReply:
        session.last_topic = intent
        if intent == "greeting":
            return BotReply([BotMessage("Hello! I'm ShopBot. How can I help you today?", "quick_replies", MAIN_MENU)],
                            intent, 1.0)
        if intent == "goodbye":
            return BotReply([BotMessage("Goodbye! Have a great day.")], intent, 1.0)
        if intent == "thanks":
            return BotReply([BotMessage("You're welcome! Is there anything else I can help with?")], intent, 1.0)
        if intent == "help":
            return BotReply([BotMessage("Here's what I can help with:", "quick_replies", MAIN_MENU)], intent, 1.0)
        if intent == "restart":
            self._reset(session)
            restart_text = "Okay, let's start over. How can I help you today?"
            return BotReply([BotMessage(restart_text, "quick_replies", MAIN_MENU)], intent, 1.0)
        if intent == "track_order":
            if order_id:
                return self._order_status(session, order_id)
            session.pending_slot = "order_id"
            return BotReply([BotMessage("Sure, I can help you track your order. What is your 5-digit order number?")],
                            intent, 1.0)
        if intent == "cancel_order":
            if NEGATION_PATTERN.search(text):
                return BotReply([BotMessage("Okay, I won't cancel anything. Your order stays as it is.")], intent, 0.9)
            return BotReply([BotMessage("I can't cancel orders in chat. Let me connect you to an agent for that.",
                                        "quick_replies", ["Talk to an agent"])], intent, 1.0)
        if intent == "store_hours":
            return BotReply([BotMessage("We're open Monday to Saturday, 9 AM to 9 PM.")], intent, 1.0,
                            [KNOWLEDGE_BASE["hours"]])
        if intent == "refund_policy":
            return BotReply([BotMessage(
                "You can return items within **30 days** of delivery for a full refund. Refunds reach your original "
                "payment method in 5 to 7 business days. Sale items can't be returned. "
                "[Read the refund policy](/policy/refunds)")], intent, 1.0, [KNOWLEDGE_BASE["refunds"]])
        if intent == "shipping_info":
            return BotReply([BotMessage(
                "Standard shipping takes 3 to 5 business days and is free on orders over $50. "
                "Express shipping takes 1 to 2 business days and costs $15.")], intent, 1.0,
                [KNOWLEDGE_BASE["shipping"]])
        if intent == "human_handoff":
            session.handed_off = True
            session.track("handoff")
            return BotReply([BotMessage("I'm connecting you to a human agent. Please wait a moment.", "handoff")],
                            intent, 1.0)
        if intent == "show_products":
            return BotReply([BotMessage("Here are our popular products:", "carousel", carousel=PRODUCTS)], intent, 1.0)
        return BotReply([BotMessage(FALLBACK_TEXT)], "fallback", 0.0)

    def _order_status(self, session: Session, order_id: str) -> BotReply:
        session.pending_slot = None
        session.last_topic = "track_order"
        session.last_order_id = order_id
        status = ORDERS.get(order_id)
        if status is None:
            return BotReply([BotMessage(f"I couldn't find order {order_id}. Please check the number and try again.")],
                            "track_order", 1.0)
        return BotReply([BotMessage(f"Your order {order_id} is {status}.")], "track_order", 1.0)

    @staticmethod
    def _reset(session: Session) -> None:
        session.pending_slot = None
        session.last_topic = None
        session.handed_off = False
