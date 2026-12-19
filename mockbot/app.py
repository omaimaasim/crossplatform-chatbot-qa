"""ShopBot: a small, deterministic mock chatbot (web widget + REST + SSE + WebSocket).

Run:  python -m mockbot            (serves http://127.0.0.1:8765)

Fault injection for resilience tests: send header ``X-Mock-Fault: 500 | 503 | slow``
or query ``?fault=...``. Session timeout for tests: ``POST /api/sessions?timeout=2``.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

from fastapi import FastAPI, File, HTTPException, Request, UploadFile, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from mockbot.brain import BotReply, SessionStore, ShopBot, mask_pii

STATIC_DIR = Path(__file__).parent / "static"
MAX_UPLOAD_BYTES = 5 * 1024 * 1024
ALLOWED_UPLOAD_TYPES = {"image/png", "image/jpeg", "application/pdf", "text/plain"}

log_lines: list[str] = []  # in-memory, PII-masked log (exposed for privacy tests)


class _MaskingHandler(logging.Handler):
    def emit(self, record: logging.LogRecord) -> None:
        log_lines.append(mask_pii(record.getMessage()))


logger = logging.getLogger("mockbot")
logger.setLevel(logging.INFO)
logger.addHandler(_MaskingHandler())

store = SessionStore(default_timeout_s=float(os.getenv("MOCKBOT_SESSION_TIMEOUT", "1800")))
bot = ShopBot(store, rate_limit=int(os.getenv("MOCKBOT_RATE_LIMIT", "20")))
STREAM_DELAY_S = float(os.getenv("MOCKBOT_STREAM_DELAY", "0.02"))
THINK_DELAY_S = float(os.getenv("MOCKBOT_THINK_DELAY", "0.3"))

app = FastAPI(title="ShopBot mock chatbot", version="1.0.0")


class ChatRequest(BaseModel):
    session_id: str
    message: str = Field(min_length=1)


class FeedbackRequest(BaseModel):
    session_id: str
    rating: str = Field(pattern="^(up|down)$")


async def _apply_fault(request: Request) -> None:
    fault = request.headers.get("X-Mock-Fault") or request.query_params.get("fault")
    if fault in {"500", "503"}:
        raise HTTPException(status_code=int(fault), detail="Injected fault")
    if fault == "slow":
        await asyncio.sleep(5)


def _session_or_404(session_id: str) -> Any:
    session = store.get(session_id)
    if session is None:
        raise HTTPException(status_code=404, detail="Unknown session")
    return session


def _chat(session_id: str, message: str) -> BotReply:
    session = _session_or_404(session_id)
    if not message.strip():
        raise HTTPException(status_code=400, detail="Message must not be empty")
    if bot.rate_limited(session):
        raise HTTPException(status_code=429, detail="Too many messages, slow down")
    logger.info("session=%s user=%s", session_id, message)
    return bot.reply(session, message)


# ----------------------------------------------------------------- REST ---- #
@app.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok"}


@app.post("/api/sessions")
async def create_session(request: Request, timeout: float | None = None) -> dict[str, Any]:
    await _apply_fault(request)
    session = store.create(timeout_s=timeout)
    return {"session_id": session.session_id, "timeout_s": session.timeout_s}


@app.post("/api/chat")
async def chat(req: ChatRequest, request: Request) -> dict[str, Any]:
    await _apply_fault(request)
    await asyncio.sleep(THINK_DELAY_S)
    return _chat(req.session_id, req.message).to_dict()


@app.get("/api/chat/stream")
async def chat_stream(session_id: str, message: str, request: Request) -> StreamingResponse:
    """Server-Sent Events: token events, one ``message_end`` per bubble, then ``done``."""
    await _apply_fault(request)
    reply = _chat(session_id, message)

    async def events() -> AsyncIterator[str]:
        await asyncio.sleep(THINK_DELAY_S)
        meta = {"intent": reply.intent, "confidence": reply.confidence, "context": reply.context}
        for index, msg in enumerate(reply.messages):
            for word in msg.text.split(" "):
                yield f"event: token\ndata: {json.dumps({'index': index, 'token': word + ' '})}\n\n"
                await asyncio.sleep(STREAM_DELAY_S)
            yield f"event: message_end\ndata: {json.dumps({'index': index, **msg.to_dict()})}\n\n"
        yield f"event: done\ndata: {json.dumps(meta)}\n\n"

    return StreamingResponse(events(), media_type="text/event-stream")


@app.get("/api/sessions/{session_id}/history")
async def history(session_id: str) -> dict[str, Any]:
    return {"history": _session_or_404(session_id).history}


@app.delete("/api/sessions/{session_id}")
async def delete_session(session_id: str) -> dict[str, bool]:
    """GDPR-style 'delete my data'."""
    if not store.delete(session_id):
        raise HTTPException(status_code=404, detail="Unknown session")
    return {"deleted": True}


@app.get("/api/analytics/{session_id}")
async def analytics(session_id: str) -> dict[str, Any]:
    return {"events": _session_or_404(session_id).events}


@app.post("/api/feedback")
async def feedback(req: FeedbackRequest) -> dict[str, bool]:
    _session_or_404(req.session_id).track("feedback_submitted", rating=req.rating)
    return {"ok": True}


@app.post("/api/upload")
async def upload(session_id: str, file: UploadFile = File(...)) -> dict[str, Any]:  # noqa: B008
    session = _session_or_404(session_id)
    data = await file.read()
    if file.content_type not in ALLOWED_UPLOAD_TYPES:
        raise HTTPException(status_code=415, detail="File type not allowed")
    if len(data) > MAX_UPLOAD_BYTES:
        raise HTTPException(status_code=413, detail="File too large")
    session.track("file_uploaded", name=file.filename, size=len(data))
    text = f"Thanks, I received your file {file.filename}."
    session.history.append({"role": "bot", "text": text})
    return {"messages": [{"text": text, "type": "text", "quick_replies": [], "carousel": []}]}


@app.get("/api/debug/logs")
async def debug_logs() -> dict[str, list[str]]:
    return {"lines": log_lines[-200:]}


# ------------------------------------------------------------ WebSocket ---- #
@app.websocket("/ws/chat")
async def ws_chat(websocket: WebSocket) -> None:
    await websocket.accept()
    session = store.create()
    await websocket.send_json({"event": "session", "session_id": session.session_id})
    try:
        while True:
            payload = await websocket.receive_json()
            try:
                reply = _chat(session.session_id, str(payload.get("message", "")))
                await websocket.send_json({"event": "reply", **reply.to_dict()})
            except HTTPException as exc:
                await websocket.send_json({"event": "error", "status": exc.status_code, "detail": exc.detail})
    except WebSocketDisconnect:
        return


# ------------------------------------------------------------ Web widget ---- #
@app.exception_handler(HTTPException)
async def http_error(_: Request, exc: HTTPException) -> JSONResponse:
    return JSONResponse(status_code=exc.status_code, content={"error": exc.detail})


@app.get("/")
async def index() -> FileResponse:
    return FileResponse(STATIC_DIR / "index.html")


@app.get("/policy/refunds")
async def refund_page() -> FileResponse:
    return FileResponse(STATIC_DIR / "refunds.html")


app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")
