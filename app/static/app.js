// Ledgerly Assist chat page. Talks to POST /chat on the same server.
// All bot text is added with textContent (never innerHTML), so a reply can't inject markup.
"use strict";

const ACTION_LABELS = {
  freeze_card: "Freeze your card?",
  unfreeze_card: "Unfreeze your card?",
  open_ticket: "Open a support ticket?",
};

const els = {
  customer: document.getElementById("customer"),
  newChat: document.getElementById("new-chat"),
  suggestions: document.getElementById("suggestions"),
  showRails: document.getElementById("show-rails"),
  log: document.getElementById("log"),
  empty: document.getElementById("empty"),
  status: document.getElementById("chat-status"),
  confirm: document.getElementById("confirm"),
  confirmText: document.getElementById("confirm-text"),
  form: document.getElementById("composer"),
  message: document.getElementById("message"),
  send: document.getElementById("send"),
};

let sessionId = newSessionId();
let busy = false;

function newSessionId() {
  const random = window.crypto && crypto.randomUUID
    ? crypto.randomUUID()
    : Math.random().toString(36).slice(2) + Date.now().toString(36);
  return "web-" + random;
}

// --- rendering -------------------------------------------------------------------------

// Turns "**bold**" into <strong> and keeps the rest as plain text.
function appendInline(parent, text) {
  const parts = text.split(/\*\*(.+?)\*\*/g);
  parts.forEach((part, i) => {
    if (!part) return;
    if (i % 2 === 1) {
      const strong = document.createElement("strong");
      strong.textContent = part;
      parent.appendChild(strong);
    } else {
      parent.appendChild(document.createTextNode(part));
    }
  });
}

// Paragraphs and "- " bullet lists, the only formatting the bot uses.
function renderText(container, text) {
  let list = null;
  for (const raw of text.split("\n")) {
    const line = raw.trimEnd();
    const bullet = line.match(/^\s*[-*•]\s+(.*)$/);
    if (bullet) {
      if (!list) {
        list = document.createElement("ul");
        container.appendChild(list);
      }
      const li = document.createElement("li");
      appendInline(li, bullet[1]);
      list.appendChild(li);
    } else if (line.trim()) {
      list = null;
      const p = document.createElement("p");
      appendInline(p, line);
      container.appendChild(p);
    }
  }
}

function addMessage(role, text, details) {
  els.empty.hidden = true;
  const msg = document.createElement("div");
  msg.className = "msg " + role;

  const bubble = document.createElement("div");
  bubble.className = "bubble";
  if (role === "user") bubble.textContent = text;
  else renderText(bubble, text);
  msg.appendChild(bubble);

  if (details) {
    if (details.stopped_by) {
      const meta = document.createElement("div");
      meta.className = "meta";
      const chip = document.createElement("span");
      chip.className = "chip stop";
      chip.textContent = "Stopped by: " + prettyRail(details.stopped_by);
      meta.appendChild(chip);
      msg.appendChild(meta);
    }
    if (details.rails && details.rails.length) {
      const box = document.createElement("details");
      box.className = "rails";
      const summary = document.createElement("summary");
      summary.textContent = details.rails.length + " checks ran";
      box.appendChild(summary);
      const ol = document.createElement("ol");
      for (const rail of details.rails) {
        const li = document.createElement("li");
        li.textContent = rail;
        ol.appendChild(li);
      }
      box.appendChild(ol);
      msg.appendChild(box);
    }
  }

  els.log.appendChild(msg);
  els.log.scrollTop = els.log.scrollHeight;
}

function prettyRail(rail) {
  // "input:detect jailbreak" -> "detect jailbreak (input check)"
  const [stage, name] = rail.includes(":") ? rail.split(/:(.*)/s) : ["", rail];
  return stage ? `${name} (${stage} check)` : name;
}

function showTyping(on) {
  let dots = document.getElementById("typing");
  if (on && !dots) {
    dots = document.createElement("div");
    dots.id = "typing";
    dots.className = "msg bot";
    dots.setAttribute("aria-label", "Ledgerly Assist is typing");
    dots.innerHTML = '<div class="bubble typing"><span></span><span></span><span></span></div>';
    els.log.appendChild(dots);
    els.log.scrollTop = els.log.scrollHeight;
  } else if (!on && dots) {
    dots.remove();
  }
}

function setPending(action) {
  if (action) {
    els.confirmText.textContent = ACTION_LABELS[action] || "Waiting for your answer";
    els.confirm.hidden = false;
  } else {
    els.confirm.hidden = true;
  }
}

function setBusy(on) {
  busy = on;
  els.send.disabled = on;
  els.customer.disabled = on;
  els.newChat.disabled = on;
  for (const b of document.querySelectorAll("#suggestions button, #confirm button")) b.disabled = on;
  els.status.textContent = on ? "Ledgerly Assist is replying…" : "Ask about your account, our fees or policies.";
}

// --- talking to the server -------------------------------------------------------------

async function send(text) {
  text = text.trim();
  if (!text || busy) return;
  addMessage("user", text);
  els.message.value = "";
  autoGrow();
  setPending(null);
  setBusy(true);
  showTyping(true);
  try {
    const res = await fetch("/chat", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ session_id: sessionId, customer_id: els.customer.value, message: text }),
    });
    const body = await res.json().catch(() => ({}));
    showTyping(false);
    if (!res.ok) {
      const detail = typeof body.detail === "string" ? body.detail : "Something went wrong. Please try again.";
      addMessage("error", detail);
      return;
    }
    addMessage("bot", body.reply, body);
    setPending(body.pending_action);
  } catch (err) {
    showTyping(false);
    addMessage("error", "Couldn't reach the server. Is it still running?");
  } finally {
    setBusy(false);
    els.message.focus();
  }
}

function resetChat() {
  sessionId = newSessionId();
  for (const node of [...els.log.querySelectorAll(".msg")]) node.remove();
  els.empty.hidden = false;
  setPending(null);
  els.message.focus();
}

async function loadCustomers() {
  try {
    const res = await fetch("/demo/customers");
    const customers = await res.json();
    els.customer.replaceChildren();
    for (const c of customers) {
      const opt = document.createElement("option");
      opt.value = c.customer_id;
      opt.textContent = `${c.first_name} (${c.customer_id})`;
      els.customer.appendChild(opt);
    }
    els.customer.disabled = false;
  } catch (err) {
    els.customer.replaceChildren(new Option("Couldn't load customers", ""));
  }
}

// --- wiring ----------------------------------------------------------------------------

function autoGrow() {
  els.message.style.height = "auto";
  els.message.style.height = Math.min(els.message.scrollHeight, 160) + "px";
  // Only show a scrollbar once the box has reached its maximum height.
  els.message.style.overflowY = els.message.scrollHeight > 160 ? "auto" : "hidden";
}

els.form.addEventListener("submit", (e) => {
  e.preventDefault();
  send(els.message.value);
});

els.message.addEventListener("keydown", (e) => {
  if (e.key === "Enter" && !e.shiftKey && !e.isComposing) {
    e.preventDefault();
    send(els.message.value);
  }
});
els.message.addEventListener("input", autoGrow);

els.suggestions.addEventListener("click", (e) => {
  const button = e.target.closest("button[data-prompt]");
  if (button) send(button.dataset.prompt);
});

els.confirm.addEventListener("click", (e) => {
  const button = e.target.closest("button[data-reply]");
  if (button) send(button.dataset.reply);
});

els.customer.addEventListener("change", resetChat);
els.newChat.addEventListener("click", resetChat);

els.showRails.addEventListener("change", () => {
  document.body.classList.toggle("show-rails", els.showRails.checked);
});

loadCustomers();
els.message.focus();
