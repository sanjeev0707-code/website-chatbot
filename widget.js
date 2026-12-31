/*
  Website Chat Widget

  Kisi bhi website par lagane ke liye us website ke HTML mein </body> se pehle yeh ek line jodo:

    <script src="https://AAPKA-SERVER/widget.js"
            data-company="sharma"
            data-title="Sharma Electronics"
            data-color="#1d5bd8"
            data-greeting="Namaste! Main aapki kya madad kar sakta hoon?"
            data-suggestions="Dukaan ka timing?|Address kya hai?|EMI milti hai?"></script>

  data-ask-contact="yes" lagane par chat se pehle customer ka naam aur mobile number poocha jaata hai.
  data-company batata hai ki bot kis dukaan ki jaankari se jawaab de (server.py ke COMPANIES mein jo naam hai).
  Baaki data-... wali lines optional hain; unse naam, rang, pehla message aur ready sawaal badalte hain.
*/
(function () {
  "use strict";

  var script = document.currentScript;
  if (!script || window.__chatWidgetLoaded) return;
  window.__chatWidgetLoaded = true;

  // Server ka pata wahi hai jahan se yeh file load hui
  var SERVER = new URL(script.src).origin;

  var COMPANY = (script.getAttribute("data-company") || "").trim().toLowerCase();
  var TITLE = script.getAttribute("data-title") || "Chat with us";
  var COLOR = script.getAttribute("data-color") || "#1d5bd8";
  var GREETING =
    script.getAttribute("data-greeting") ||
    "Namaste! Main aapki kya madad kar sakta hoon?";
  var SUGGESTIONS = (script.getAttribute("data-suggestions") || "")
    .split("|")
    .map(function (s) { return s.trim(); })
    .filter(Boolean);

  var ASK_CONTACT = (script.getAttribute("data-ask-contact") || "").toLowerCase() === "yes";
  // data-lang="en" lagane par widget ke apne shabd English mein dikhte hain (bina iske Hinglish).
  var EN = (script.getAttribute("data-lang") || "").trim().toLowerCase() === "en";
  function tr(hinglish, english) { return EN ? english : hinglish; }
  var STORAGE_KEY = "chat-widget-history" + (COMPANY ? "-" + COMPANY : "");
  var CONTACT_KEY = "chat-widget-contact" + (COMPANY ? "-" + COMPANY : "");
  var history = loadHistory(); // [{role: "user" | "bot", text: "..."}]
  var busy = false;

  // ---------- Baatcheet ko tab ke andar yaad rakhna ----------
  function loadHistory() {
    try {
      var saved = JSON.parse(sessionStorage.getItem(STORAGE_KEY) || "[]");
      return Array.isArray(saved) ? saved.slice(-40) : [];
    } catch (e) {
      return [];
    }
  }
  function saveHistory() {
    try {
      sessionStorage.setItem(STORAGE_KEY, JSON.stringify(history.slice(-40)));
    } catch (e) { /* storage band ho to bhi chat chalti rahe */ }
  }

  // Naam aur number ek baar dene ke baad dobara nahi poocha jaata (tab band hone tak)
  function loadContact() {
    try { return JSON.parse(sessionStorage.getItem(CONTACT_KEY) || "null"); } catch (e) { return null; }
  }
  function saveContact(contact) {
    try { sessionStorage.setItem(CONTACT_KEY, JSON.stringify(contact)); } catch (e) { /* koi baat nahi */ }
  }
  var contact = loadContact();

  // ---------- Widget ka dhaancha (Shadow DOM: website ki CSS se alag rehta hai) ----------
  var host = document.createElement("div");
  host.id = "chat-widget-host";
  document.body.appendChild(host);
  var root = host.attachShadow({ mode: "open" });

  var style = document.createElement("style");
  style.textContent = [
    ":host { all: initial; }",
    "* { box-sizing: border-box; font-family: 'Segoe UI', system-ui, -apple-system, Roboto, Arial, sans-serif; }",
    ".launcher { position: fixed; right: 22px; bottom: 22px; width: 60px; height: 60px; border-radius: 50%;",
    "  border: none; cursor: pointer; background: var(--c); color: #fff; z-index: 2147483000;",
    "  box-shadow: 0 10px 28px rgba(15,23,42,.28); display: flex; align-items: center; justify-content: center;",
    "  transition: transform .18s ease, box-shadow .18s ease; }",
    ".launcher:hover { transform: translateY(-2px) scale(1.04); box-shadow: 0 14px 34px rgba(15,23,42,.34); }",
    ".launcher:focus-visible, .send:focus-visible, .close:focus-visible, .chip:focus-visible { outline: 3px solid rgba(29,91,216,.45); outline-offset: 2px; }",
    ".launcher svg { width: 28px; height: 28px; }",
    ".panel { position: fixed; right: 22px; bottom: 96px; width: 372px; height: 560px; max-height: calc(100vh - 120px);",
    "  background: #fff; border-radius: 18px; overflow: hidden; z-index: 2147483000; display: none; flex-direction: column;",
    "  box-shadow: 0 24px 60px rgba(15,23,42,.30); border: 1px solid #e3e8f2; }",
    ".panel.open { display: flex; animation: pop .2s ease; }",
    "@keyframes pop { from { opacity: 0; transform: translateY(12px) scale(.98); } to { opacity: 1; transform: none; } }",
    ".head { background: var(--c); color: #fff; padding: 16px 16px 16px 18px; display: flex; align-items: center; gap: 12px; }",
    ".avatar { width: 40px; height: 40px; border-radius: 12px; background: rgba(255,255,255,.2); border: 1px solid rgba(255,255,255,.4);",
    "  display: flex; align-items: center; justify-content: center; font-weight: 700; font-size: 17px; flex: none; }",
    ".head-text { flex: 1; min-width: 0; }",
    ".title { font-size: 15.5px; font-weight: 700; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }",
    ".sub { font-size: 12px; opacity: .9; margin-top: 2px; display: flex; align-items: center; gap: 6px; }",
    ".dot { width: 8px; height: 8px; border-radius: 50%; background: #4ade80; }",
    ".close { background: rgba(255,255,255,.16); border: none; color: #fff; width: 32px; height: 32px; border-radius: 9px; cursor: pointer; font-size: 18px; line-height: 1; }",
    ".close:hover { background: rgba(255,255,255,.28); }",
    ".msgs { flex: 1; overflow-y: auto; padding: 16px; background: #f4f6fb; display: flex; flex-direction: column; gap: 10px; }",
    ".msg { max-width: 84%; padding: 10px 13px; font-size: 14px; line-height: 1.5; white-space: pre-wrap; word-wrap: break-word; }",
    ".bot { align-self: flex-start; background: #fff; color: #1f2937; border: 1px solid #e3e8f2; border-radius: 4px 14px 14px 14px; }",
    ".user { align-self: flex-end; background: var(--c); color: #fff; border-radius: 14px 4px 14px 14px; }",
    ".error { align-self: flex-start; background: #fef2f2; color: #b91c1c; border: 1px solid #fecaca; border-radius: 4px 14px 14px 14px; }",
    ".typing { align-self: flex-start; background: #fff; border: 1px solid #e3e8f2; border-radius: 4px 14px 14px 14px; padding: 13px 14px; display: flex; gap: 5px; }",
    ".typing span { width: 7px; height: 7px; border-radius: 50%; background: #94a3b8; animation: blink 1.2s infinite ease-in-out; }",
    ".typing span:nth-child(2) { animation-delay: .2s; } .typing span:nth-child(3) { animation-delay: .4s; }",
    "@keyframes blink { 0%, 80%, 100% { opacity: .3; transform: translateY(0); } 40% { opacity: 1; transform: translateY(-3px); } }",
    ".chips { display: flex; flex-wrap: wrap; gap: 8px; padding: 0 16px 12px; background: #f4f6fb; }",
    ".chip { border: 1px solid #cfdcf5; background: #fff; color: var(--c); font-size: 12.5px; font-weight: 600; padding: 7px 12px; border-radius: 999px; cursor: pointer; }",
    ".chip:hover { background: var(--c); color: #fff; border-color: var(--c); }",
    ".foot { display: flex; gap: 8px; padding: 12px; border-top: 1px solid #e3e8f2; background: #fff; }",
    ".input { flex: 1; border: 1.5px solid #dbe2ee; border-radius: 12px; padding: 10px 12px; font-size: 14px; outline: none; color: #1f2937; background: #fff; }",
    ".input:focus { border-color: var(--c); }",
    ".send { border: none; background: var(--c); color: #fff; width: 44px; border-radius: 12px; cursor: pointer; display: flex; align-items: center; justify-content: center; }",
    ".send:disabled { opacity: .45; cursor: default; }",
    ".send svg { width: 18px; height: 18px; }",
    ".lead { display: none; flex: 1; flex-direction: column; gap: 12px; padding: 22px 20px; background: #f4f6fb; overflow-y: auto; }",
    ".panel.asking .lead { display: flex; }",
    ".panel.asking .msgs, .panel.asking .chips, .panel.asking .foot { display: none; }",
    ".lead h4 { margin: 0; font-size: 17px; color: #1f2937; }",
    ".lead p { margin: 0; font-size: 13.5px; color: #5b6678; line-height: 1.5; }",
    ".lead label { font-size: 12.5px; font-weight: 600; color: #374151; display: block; margin-bottom: 5px; }",
    ".lead input { width: 100%; border: 1.5px solid #dbe2ee; border-radius: 12px; padding: 11px 12px; font-size: 14.5px; outline: none; color: #1f2937; background: #fff; }",
    ".lead input:focus { border-color: var(--c); }",
    ".lead .go { border: none; background: var(--c); color: #fff; font-weight: 600; font-size: 14.5px; padding: 12px; border-radius: 12px; cursor: pointer; margin-top: 4px; }",
    ".lead .go:disabled { opacity: .5; cursor: default; }",
    ".lead .err { color: #b91c1c; font-size: 13px; min-height: 18px; }",
    ".lead .fine { font-size: 11.5px; color: #94a3b8; }",
    ".note { text-align: center; font-size: 10.5px; color: #94a3b8; padding: 0 12px 9px; background: #fff; }",
    "@media (max-width: 480px) {",
    "  .panel { right: 0; left: 0; bottom: 0; width: 100%; height: 100%; max-height: 100%; border-radius: 0; border: none; }",
    "  .panel.open ~ .launcher { display: none; }",
    "}",
    "@media (prefers-reduced-motion: reduce) { .panel.open, .typing span, .launcher { animation: none; transition: none; } }"
  ].join("\n");
  root.appendChild(style);

  var wrap = document.createElement("div");
  wrap.style.setProperty("--c", COLOR);
  wrap.innerHTML =
    '<div class="panel" role="dialog" aria-label="Chat">' +
    '  <div class="head">' +
    '    <div class="avatar"></div>' +
    '    <div class="head-text"><div class="title"></div><div class="sub"><span class="dot"></span>Online \u00b7 turant jawaab</div></div>' +
    '    <button class="close" aria-label="Chat band karein">&#x2715;</button>' +
    "  </div>" +
    '  <form class="lead" novalidate>' +
    '    <h4>Chat shuru karne se pehle</h4>' +
    '    <p>Apna naam aur mobile number bata dein, taaki zaroorat padne par dukaan aapse sampark kar sake.</p>' +
    '    <div><label for="cw-name">Aapka naam</label><input id="cw-name" class="lead-name" type="text" maxlength="60" autocomplete="name" placeholder="Jaise: Rahul Sharma" /></div>' +
    '    <div><label for="cw-phone">Mobile number</label><input id="cw-phone" class="lead-phone" type="tel" maxlength="14" autocomplete="tel" inputmode="numeric" placeholder="10 ank ka number" /></div>' +
    '    <div class="err" role="alert"></div>' +
    '    <button class="go" type="submit">Chat shuru karein</button>' +
    '    <div class="fine">Aapka naam aur number sirf is dukaan ko sampark ke liye bheja jaata hai.</div>' +
    '  </form>' +
    '  <div class="msgs" aria-live="polite"></div>' +
    '  <div class="chips"></div>' +
    '  <form class="foot">' +
    '    <input class="input" type="text" maxlength="500" placeholder="Apna sawaal likhein..." aria-label="Apna sawaal likhein" />' +
    '    <button class="send" type="submit" aria-label="Bhejein"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><path d="M22 2 11 13"/><path d="M22 2 15 22l-4-9-9-4 20-7z"/></svg></button>' +
    "  </form>" +
    '  <div class="note">AI assistant \u00b7 jawaab mein galti ho sakti hai</div>' +
    "</div>" +
    '<button class="launcher" aria-label="Chat kholein"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M21 12a8.5 8.5 0 0 1-12.6 7.4L3 21l1.6-5.4A8.5 8.5 0 1 1 21 12z"/></svg></button>';
  if (EN) {
    var q = function (sel) { return wrap.querySelector(sel); };
    q(".sub").lastChild.textContent = "Online \u00b7 quick replies";
    q(".close").setAttribute("aria-label", "Close chat");
    q(".lead h4").textContent = "Before we start";
    q(".lead p").textContent = "Please share your name and mobile number so the business can contact you if needed.";
    q('label[for="cw-name"]').textContent = "Your name";
    q(".lead-name").placeholder = "e.g. Rahul Sharma";
    q('label[for="cw-phone"]').textContent = "Mobile number";
    q(".lead-phone").placeholder = "10-digit number";
    q(".go").textContent = "Start chat";
    q(".fine").textContent = "Your name and number are sent only to this business so it can contact you.";
    q(".input").placeholder = "Type your question...";
    q(".input").setAttribute("aria-label", "Type your question");
    q(".send").setAttribute("aria-label", "Send");
    q(".note").textContent = "AI assistant \u00b7 answers may contain mistakes";
    q(".launcher").setAttribute("aria-label", "Open chat");
  }
  root.appendChild(wrap);

  var panel = wrap.querySelector(".panel");
  var launcher = wrap.querySelector(".launcher");
  var msgs = wrap.querySelector(".msgs");
  var chips = wrap.querySelector(".chips");
  var form = wrap.querySelector(".foot");
  var input = wrap.querySelector(".input");
  var sendBtn = wrap.querySelector(".send");
  var leadForm = wrap.querySelector(".lead");
  var leadName = wrap.querySelector(".lead-name");
  var leadPhone = wrap.querySelector(".lead-phone");
  var leadErr = wrap.querySelector(".lead .err");
  var leadGo = wrap.querySelector(".lead .go");

  wrap.querySelector(".title").textContent = TITLE;
  wrap.querySelector(".avatar").textContent = TITLE.charAt(0).toUpperCase();

  // ---------- Messages dikhana ----------
  function addBubble(kind, text) {
    var bubble = document.createElement("div");
    bubble.className = "msg " + kind;
    bubble.textContent = text; // textContent: customer ka likha HTML kabhi chalta nahi
    msgs.appendChild(bubble);
    msgs.scrollTop = msgs.scrollHeight;
    return bubble;
  }

  function showTyping() {
    var t = document.createElement("div");
    t.className = "typing";
    t.innerHTML = "<span></span><span></span><span></span>";
    msgs.appendChild(t);
    msgs.scrollTop = msgs.scrollHeight;
    return t;
  }

  function renderChips() {
    chips.innerHTML = "";
    if (history.length > 0) { chips.style.display = "none"; return; }
    SUGGESTIONS.forEach(function (text) {
      var chip = document.createElement("button");
      chip.type = "button";
      chip.className = "chip";
      chip.textContent = text;
      chip.addEventListener("click", function () { send(text); });
      chips.appendChild(chip);
    });
  }

  addBubble("bot", GREETING);
  history.forEach(function (turn) { addBubble(turn.role === "bot" ? "bot" : "user", turn.text); });
  renderChips();

  // ---------- Sawaal bhejna ----------
  function send(text) {
    text = (text || "").trim();
    if (!text || busy) return;

    busy = true;
    sendBtn.disabled = true;
    input.value = "";
    chips.style.display = "none";
    addBubble("user", text);
    var typing = showTyping();

    var pastTurns = history.slice(-10);

    fetch(SERVER + "/chat", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(
        COMPANY
          ? { message: text, history: pastTurns, company: COMPANY }
          : { message: text, history: pastTurns }
      )
    })
      .then(function (res) {
        return res.json().catch(function () { return {}; }).then(function (data) {
          if (!res.ok) throw new Error(data.detail || "Server error");
          return data;
        });
      })
      .then(function (data) {
        typing.remove();
        addBubble("bot", data.reply);
        history.push({ role: "user", text: text });
        history.push({ role: "bot", text: data.reply });
        saveHistory();
      })
      .catch(function (err) {
        typing.remove();
        var message = typeof err.message === "string" && err.message !== "Failed to fetch"
          ? err.message
          : tr("Server se sampark nahi ho paya. Thodi der baad try karein.", "Could not reach the server. Please try again in a moment.");
        addBubble("error", message);
      })
      .then(function () {
        busy = false;
        sendBtn.disabled = false;
        input.focus();
      });
  }

  form.addEventListener("submit", function (event) {
    event.preventDefault();
    send(input.value);
  });

  // ---------- Naam aur mobile number ka form ----------
  if (ASK_CONTACT && !contact) panel.classList.add("asking");

  function cleanPhone(text) {
    var digits = (text || "").replace(/\D/g, "");
    if (digits.length === 12 && digits.indexOf("91") === 0) digits = digits.slice(2);
    else if (digits.length === 11 && digits.charAt(0) === "0") digits = digits.slice(1);
    return /^[6-9]\d{9}$/.test(digits) ? digits : null;
  }

  leadForm.addEventListener("submit", function (event) {
    event.preventDefault();
    var name = leadName.value.trim().replace(/\s+/g, " ");
    var phone = cleanPhone(leadPhone.value);
    if (!name) { leadErr.textContent = tr("Kripya apna naam likhein.", "Please enter your name."); leadName.focus(); return; }
    if (!phone) { leadErr.textContent = tr("Kripya 10 ank ka sahi mobile number likhein.", "Please enter a valid 10-digit mobile number."); leadPhone.focus(); return; }

    leadErr.textContent = "";
    leadGo.disabled = true;
    leadGo.textContent = tr("Ek second...", "One moment...");

    var body = { name: name, phone: phone };
    if (COMPANY) body.company = COMPANY;

    fetch(SERVER + "/lead", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body)
    })
      .then(function (res) {
        return res.json().catch(function () { return {}; }).then(function (data) {
          if (!res.ok) throw new Error(typeof data.detail === "string" ? data.detail : tr("Save nahi ho paya. Dobara try karein.", "Could not save. Please try again."));
        });
      })
      .then(function () {
        contact = { name: name, phone: phone };
        saveContact(contact);
        panel.classList.remove("asking");
        addBubble("bot", tr("Shukriya, " + name + "! Ab aap apna sawaal pooch sakte hain.", "Thank you, " + name + "! You can ask your question now."));
        input.focus();
      })
      .catch(function (err) {
        leadErr.textContent = err.message === "Failed to fetch"
          ? tr("Server se sampark nahi ho paya. Thodi der baad try karein.", "Could not reach the server. Please try again in a moment.")
          : err.message;
      })
      .then(function () {
        leadGo.disabled = false;
        leadGo.textContent = tr("Chat shuru karein", "Start chat");
      });
  });

  // ---------- Kholna aur band karna ----------
  function toggle(open) {
    panel.classList.toggle("open", open);
    launcher.setAttribute("aria-label", open ? tr("Chat band karein", "Close chat") : tr("Chat kholein", "Open chat"));
    if (open) {
      if (panel.classList.contains("asking")) leadName.focus(); else input.focus();
      msgs.scrollTop = msgs.scrollHeight;
    }
  }
  launcher.addEventListener("click", function () { toggle(!panel.classList.contains("open")); });
  wrap.querySelector(".close").addEventListener("click", function () { toggle(false); launcher.focus(); });
  wrap.addEventListener("keydown", function (event) {
    if (event.key === "Escape" && panel.classList.contains("open")) { toggle(false); launcher.focus(); }
  });
})();
