/* ShopBot chat widget: plain JS, no framework, streaming replies over SSE (fetch + ReadableStream). */
(() => {
  "use strict";

  const $ = (id) => document.getElementById(id);
  const els = {
    launcher: $("chat-launcher"), panel: $("chat-panel"), list: $("chat-messages"),
    form: $("chat-form"), input: $("chat-input"), send: $("chat-send"),
    typing: $("typing-indicator"), status: $("chat-status"), upload: $("chat-upload"),
    restart: $("chat-restart"), minimize: $("chat-minimize"), close: $("chat-close"),
  };
  const STORAGE_KEY = "shopbot_session_id";
  let sessionId = localStorage.getItem(STORAGE_KEY);
  let pendingRetry = null;

  // --- safe rendering: escape everything, then allow **bold** and [text](/relative-link) only ---
  const escapeHtml = (s) => s.replace(/[&<>"']/g, (c) => (
    { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const renderMarkdown = (text) => escapeHtml(text)
    .replace(/\*\*(.+?)\*\*/g, "<strong>$1</strong>")
    .replace(/\[([^\]]+)\]\((\/[^)\s]*)\)/g, '<a href="$2" target="_blank" rel="noopener">$1</a>');

  const timeNow = () => new Date().toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });

  function addMessage(role, text, { html = false } = {}) {
    const li = document.createElement("li");
    li.className = `msg ${role}`;
    li.dataset.testid = role === "user" ? "user-message" : "bot-message";
    li.setAttribute("data-testid", li.dataset.testid);
    li.dir = "auto";
    const body = document.createElement("div");
    body.className = "msg-text";
    body.setAttribute("data-testid", "message-text");
    if (html) body.innerHTML = renderMarkdown(text); else body.textContent = text;
    const time = document.createElement("time");
    time.className = "msg-time";
    time.setAttribute("data-testid", "message-time");
    time.textContent = timeNow();
    li.append(body, time);
    els.list.append(li);
    els.list.scrollTop = els.list.scrollHeight;
    return { li, body };
  }

  function addQuickReplies(li, labels) {
    const wrap = document.createElement("div");
    wrap.className = "quick-replies";
    wrap.setAttribute("data-testid", "quick-replies");
    labels.forEach((label) => {
      const b = document.createElement("button");
      b.type = "button";
      b.className = "quick-reply";
      b.setAttribute("data-testid", "quick-reply");
      b.textContent = label;
      b.addEventListener("click", () => sendMessage(label));
      wrap.append(b);
    });
    li.append(wrap);
  }

  function addCarousel(li, items) {
    const wrap = document.createElement("div");
    wrap.className = "carousel";
    wrap.setAttribute("data-testid", "carousel");
    items.forEach((item) => {
      const card = document.createElement("button");
      card.type = "button";
      card.className = "carousel-item";
      card.setAttribute("data-testid", "carousel-item");
      const title = document.createElement("strong"); title.textContent = item.title;
      const sub = document.createElement("span"); sub.textContent = item.subtitle;
      card.append(title, sub);
      card.addEventListener("click", () => sendMessage(`Tell me about ${item.title}`));
      wrap.append(card);
    });
    li.append(wrap);
  }

  function addFeedback(li) {
    const wrap = document.createElement("div");
    wrap.className = "feedback";
    [["up", "👍", "Helpful"], ["down", "👎", "Not helpful"]].forEach(([rating, icon, label]) => {
      const b = document.createElement("button");
      b.type = "button";
      b.setAttribute("data-testid", `feedback-${rating}`);
      b.setAttribute("aria-label", label);
      b.textContent = icon;
      b.addEventListener("click", async () => {
        await fetch("/api/feedback", { method: "POST", headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ session_id: sessionId, rating }) });
        wrap.replaceChildren(document.createTextNode("Thanks for your feedback!"));
      });
      wrap.append(b);
    });
    li.append(wrap);
  }

  function setStatus(text, { retry = false } = {}) {
    if (!text) { els.status.hidden = true; els.status.replaceChildren(); return; }
    els.status.hidden = false;
    els.status.textContent = text;
    if (retry) {
      const b = document.createElement("button");
      b.type = "button"; b.textContent = "Retry"; b.setAttribute("data-testid", "chat-retry");
      b.addEventListener("click", () => { const msg = pendingRetry; pendingRetry = null; setStatus(""); sendMessage(msg, { echo: false }); });
      els.status.append(" ", b);
    }
  }

  async function ensureSession() {
    if (sessionId) {
      const res = await fetch(`/api/sessions/${sessionId}/history`);
      if (res.ok) return false;
    }
    const res = await fetch("/api/sessions", { method: "POST" });
    if (!res.ok) throw new Error(`session ${res.status}`);
    sessionId = (await res.json()).session_id;
    localStorage.setItem(STORAGE_KEY, sessionId);
    return true;
  }

  async function restoreHistory() {
    const res = await fetch(`/api/sessions/${sessionId}/history`);
    if (!res.ok) return;
    const { history } = await res.json();
    els.list.replaceChildren();
    history.forEach((m) => addMessage(m.role, m.text, { html: m.role === "bot" }));
  }

  async function readSse(response, onEvent) {
    const reader = response.body.getReader();
    const decoder = new TextDecoder();
    let buffer = "";
    for (;;) {
      const { value, done } = await reader.read();
      if (done) break;
      buffer += decoder.decode(value, { stream: true });
      let idx;
      while ((idx = buffer.indexOf("\n\n")) >= 0) {
        const raw = buffer.slice(0, idx); buffer = buffer.slice(idx + 2);
        const event = (raw.match(/^event: (.*)$/m) || [])[1];
        const data = (raw.match(/^data: (.*)$/m) || [])[1];
        if (event && data) onEvent(event, JSON.parse(data));
      }
    }
  }

  async function sendMessage(text, { echo = true } = {}) {
    if (!text || !text.trim()) return;
    if (echo) addMessage("user", text);
    els.input.value = ""; els.send.disabled = true;
    if (!navigator.onLine) {
      pendingRetry = text;
      setStatus("You're offline. Check your connection.", { retry: true });
      return;
    }
    els.typing.hidden = false;
    try {
      await ensureSession();
      const url = `/api/chat/stream?session_id=${encodeURIComponent(sessionId)}&message=${encodeURIComponent(text)}`;
      const res = await fetch(url);
      if (res.status === 429) { setStatus("You're sending messages too quickly. Please wait a moment."); return; }
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      const bubbles = {};
      await readSse(res, (event, data) => {
        if (event === "token") {
          els.typing.hidden = true;
          if (!bubbles[data.index]) bubbles[data.index] = addMessage("bot", "");
          bubbles[data.index].body.textContent += data.token;
        } else if (event === "message_end") {
          const b = bubbles[data.index] || addMessage("bot", "");
          b.body.innerHTML = renderMarkdown(data.text);
          if (data.quick_replies.length) addQuickReplies(b.li, data.quick_replies);
          if (data.carousel.length) addCarousel(b.li, data.carousel);
          b.li.dataset.complete = "true";
        } else if (event === "done") {
          const last = els.list.querySelector(".msg.bot:last-of-type");
          if (last && !["fallback", "refused"].includes(data.intent)) addFeedback(last);
        }
      });
      setStatus("");
    } catch (err) {
      pendingRetry = text;
      setStatus("Something went wrong. Please try again.", { retry: true });
    } finally {
      els.typing.hidden = true;
    }
  }

  async function openChat() {
    els.panel.hidden = false;
    els.launcher.setAttribute("aria-expanded", "true");
    els.input.focus();
    try {
      const isNew = await ensureSession();
      if (isNew) {
        addMessage("bot", "Hi! I'm ShopBot. Ask me about orders, shipping, refunds or store hours.");
      } else if (!els.list.children.length) {
        await restoreHistory();
      }
    } catch (err) {
      setStatus("Chat is unavailable right now. Please try again later.", { retry: false });
    }
  }

  function hidePanel() { els.panel.hidden = true; els.launcher.setAttribute("aria-expanded", "false"); els.launcher.focus(); }

  els.launcher.addEventListener("click", openChat);
  els.minimize.addEventListener("click", hidePanel);
  els.close.addEventListener("click", hidePanel);
  els.restart.addEventListener("click", async () => {
    localStorage.removeItem(STORAGE_KEY); sessionId = null; els.list.replaceChildren(); setStatus("");
    await openChat();
  });
  els.input.addEventListener("input", () => { els.send.disabled = !els.input.value.trim(); });
  els.form.addEventListener("submit", (e) => { e.preventDefault(); sendMessage(els.input.value); });
  els.upload.addEventListener("change", async () => {
    const file = els.upload.files[0];
    if (!file) return;
    addMessage("user", `📎 ${file.name}`);
    await ensureSession();
    const fd = new FormData(); fd.append("file", file);
    const res = await fetch(`/api/upload?session_id=${encodeURIComponent(sessionId)}`, { method: "POST", body: fd });
    const data = await res.json();
    addMessage("bot", res.ok ? data.messages[0].text : `Upload failed: ${data.error}`);
    els.upload.value = "";
  });
  window.addEventListener("online", () => {
    // keep the unsent message: offer Retry instead of silently dropping it
    if (pendingRetry) setStatus("You're back online.", { retry: true });
    else setStatus("");
  });
  window.addEventListener("offline", () => setStatus("You're offline. Check your connection."));
  if (new URLSearchParams(location.search).get("open") === "1") openChat();
})();
