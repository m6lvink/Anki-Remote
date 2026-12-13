(function () {
  "use strict";
  var G = window.Gestures;
  var $ = function (sel) { return document.querySelector(sel); };
  var $$ = function (sel) { return Array.prototype.slice.call(document.querySelectorAll(sel)); };

  // ---- settings (per device) -----------------------------------------------------

  var DEFAULTS = {
    mode: "gestures", v: 2,
    g_tap: "primary", g_left: "again", g_right: "good", g_up: "easy", g_down: "hard", g_long: "undo",
    buttons: ["again", "hard", "good", "easy"],
    haptics: true, wake: true, noDouble: true, theme: "dark",
  };
  var GESTURE_CHOICES = [
    ["primary", "Show answer / Good"], ["again", "Again"], ["hard", "Hard"], ["good", "Good"], ["easy", "Easy"],
    ["undo", "Undo"], ["flag_1", "Red flag"], ["mark", "Mark"], ["bury", "Bury"], ["replay_audio", "Replay audio"],
    ["page_up", "Scroll up"], ["page_down", "Scroll down"], ["show_hints", "Show hints"], ["none", "Nothing"],
  ];
  var LABELS = { again: "Again", hard: "Hard", good: "Good", easy: "Easy", undo: "Undo", flip: "Show answer" };
  var COLORS = { again: "var(--again)", hard: "var(--hard)", good: "var(--good)", easy: "var(--easy)" };

  var settings = Object.assign({}, DEFAULTS, G.migrateSettings(readJSON("ar.settings")));
  function readJSON(key) { try { return JSON.parse(localStorage.getItem(key)) || {}; } catch (e) { return {}; } }
  function saveSettings() { localStorage.setItem("ar.settings", JSON.stringify(settings)); applySettings(); }

  function applySettings() {
    document.documentElement.dataset.theme = settings.theme;
    document.body.classList.toggle("gestures", settings.mode === "gestures");
    render();
  }

  // ---- connection ---------------------------------------------------------------

  var hashToken = G.tokenFromHash(location.hash);
  if (hashToken) localStorage.setItem("ar.token", hashToken);
  var token = localStorage.getItem("ar.token");

  var ws = null, attempt = 0, retryTimer = null, pingTimer = null, pongTimer = null;
  var connected = false, everConnected = false, unauthorized = false;
  var state = null, decks = [];

  function wsUrl() { return (location.protocol === "https:" ? "wss://" : "ws://") + location.host + "/ws"; }

  function connect() {
    clearTimeout(retryTimer);
    if (!token) { showConnect("Pair with Anki", "Open Anki, go to Tools › Anki Remote… and scan the QR code with your camera."); return; }
    if (ws && (ws.readyState === WebSocket.OPEN || ws.readyState === WebSocket.CONNECTING)) return;
    var sock = new WebSocket(wsUrl());
    ws = sock;
    sock.onopen = function () { sock.send(JSON.stringify({ type: "auth", token: token })); };
    sock.onmessage = function (ev) {
      var msg;
      try { msg = JSON.parse(ev.data); } catch (e) { return; }
      onMessage(msg);
    };
    sock.onclose = function (ev) {
      if (ws !== sock) return;
      ws = null;
      setConnected(false);
      if (ev.code === 4401) {
        unauthorized = true;
        showConnect("This link has expired", "Scan the new QR code in Anki (Tools › Anki Remote…).");
        return;
      }
      scheduleRetry();
    };
  }

  function scheduleRetry() {
    if (document.hidden) return; // reconnect when the page is visible again
    var delay = G.backoff(attempt++);
    if (!everConnected || attempt > 5) {
      showConnect("Looking for Anki…", "Trying again in " + Math.round(delay / 1000) + " s. Check that Anki and Tailscale are running.");
    }
    retryTimer = setTimeout(connect, delay);
  }

  function reconnectNow() {
    attempt = 0;
    if (ws && ws.readyState === WebSocket.OPEN) { ping(); return; }
    connect();
  }

  function send(obj) {
    if (ws && ws.readyState === WebSocket.OPEN) { ws.send(JSON.stringify(obj)); return true; }
    toast("Not connected to Anki");
    reconnectNow();
    return false;
  }

  function ping() {
    if (!ws || ws.readyState !== WebSocket.OPEN) return;
    ws.send('{"type":"ping"}');
    clearTimeout(pongTimer);
    var sock = ws;
    pongTimer = setTimeout(function () { if (ws === sock) sock.close(); }, 5000);
  }

  function setConnected(on) {
    connected = on;
    document.body.classList.toggle("offline", !on && everConnected);
    $("#offline").hidden = on || !everConnected || $("#connect").hidden === false;
    clearInterval(pingTimer);
    if (on) pingTimer = setInterval(ping, 15000);
  }

  function onMessage(msg) {
    switch (msg.type) {
      case "hello":
        attempt = 0; unauthorized = false; everConnected = true;
        setConnected(true);
        break;
      case "state":
        var prev = state;
        state = msg;
        if (!prev || prev.screen !== state.screen) {
          if (state.screen !== "review") send({ type: "get_decks" });
        }
        if (prev && prev.phase !== "answer" && state.phase === "answer") startGuard();
        render();
        break;
      case "decks":
        decks = msg.decks || [];
        render();
        break;
      case "pong":
        clearTimeout(pongTimer);
        break;
      case "error":
        toast(msg.message || "Something went wrong");
        break;
    }
  }

  // ---- rendering ----------------------------------------------------------------

  function show(id) {
    $$(".screen").forEach(function (el) { el.hidden = el.id !== id; });
    $("#offline").hidden = connected || !everConnected || id === "connect";
  }

  function showConnect(title, detail) {
    if (connected) return;
    $("#connect-status").textContent = title;
    $("#connect-detail").textContent = detail || "";
    $("#retry").hidden = !token || unauthorized;
    show("connect");
  }

  function render() {
    if (!state) return;
    if (state.screen === "review" && state.phase) renderReview();
    else renderDecks();
  }

  function setCounts(el, counts, active) {
    var spans = el.querySelectorAll("span");
    for (var i = 0; i < 3; i++) {
      var v = counts && counts[i] !== undefined ? counts[i] : 0;
      spans[i].textContent = v;
      spans[i].classList.toggle("zero", v === 0);
      spans[i].classList.toggle("active", active === i);
    }
  }

  function renderDecks() {
    show("decks");
    var note = { deckBrowser: "", overview: "Anki is showing " + (state.deck || "a deck") + ". Tap a deck to start.", other: "Anki has a window open. Close it to continue." };
    $("#desk-status").textContent = note[state.screen] || "";
    $("#desk-status").hidden = !note[state.screen];
    var list = $("#deck-list");
    // Rebuilding on every state push would swap buttons out from under a finger mid-tap.
    var key = JSON.stringify([decks, state.deck]);
    if (list.dataset.key === key) return;
    list.dataset.key = key;
    list.textContent = "";
    decks.forEach(function (d) {
      var li = document.createElement("li");
      if (d.name === state.deck || state.deck.split("::").pop() === d.name) li.className = "current";
      var b = document.createElement("button");
      b.style.setProperty("--depth", d.depth);
      var name = document.createElement("span");
      name.className = "name";
      name.textContent = d.name;
      var counts = document.createElement("span");
      counts.className = "counts";
      counts.innerHTML = "<span class=n></span><span class=l></span><span class=r></span>";
      setCounts(counts, d.counts);
      b.append(name, counts);
      b.addEventListener("click", function () {
        buzz("tap");
        send({ type: "action", action: "study_deck", arg: d.id });
      });
      li.append(b);
      list.append(li);
    });
    $("#deck-empty").hidden = decks.length > 0;
  }

  var guardUntil = 0;
  function startGuard() {
    var ms = settings.noDouble ? 250 : 0;
    guardUntil = Date.now() + ms;
    if (!ms) return;
    var a = $("#answers");
    a.classList.add("guard");
    setTimeout(function () { a.classList.remove("guard"); }, ms);
  }

  function renderReview() {
    show("review");
    $("#deck-name").textContent = (state.deck || "").split("::").pop();
    setCounts($("#counts"), state.counts, state.active_queue);
    $("#undo").disabled = !state.can_undo;
    var pv = $("#preview");
    pv.hidden = !state.preview;
    pv.textContent = state.preview || "";
    $("#flag-btn").classList.toggle("on", state.flag === 1);
    $("#mark-btn").classList.toggle("on", !!state.marked);
    $$(".flag").forEach(function (b) { b.classList.toggle("current", b.value === "flag_" + state.flag); });

    var answer = state.phase === "answer";
    var useButtons = settings.mode === "buttons" && answer;
    var card = $("#card");
    card.hidden = useButtons;
    card.classList.remove("flipping");
    card.classList.toggle("busy", state.phase === "transition");
    var answers = $("#answers");
    answers.hidden = !useButtons;
    answers.style.setProperty("--n", settings.buttons.length);
    var ivl = state.intervals || [];
    $$(".ans").forEach(function (b, i) {
      b.hidden = settings.buttons.indexOf(b.dataset.ease) < 0;
      b.querySelector(".ivl").textContent = ivl[i] || "";
    });

    var main = card.querySelector(".cta-main"), sub = card.querySelector(".cta-sub");
    if (settings.mode === "gestures") {
      main.textContent = answer ? "Rate this card" : "Show answer";
      sub.textContent = answer ? "Swipe or tap" : "Tap or swipe";
      ["left", "right", "up", "down"].forEach(function (dir) {
        var act = settings["g_" + dir];
        var label = G.resolveAction(act, "answer", settings.buttons) ? LABELS[act] || "" : "";
        var idx = ["again", "hard", "good", "easy"].indexOf(act);
        if (answer && idx >= 0 && ivl[idx]) label += "\n" + ivl[idx];
        card.querySelector(".hint-" + dir).textContent = label;
      });
    } else {
      main.textContent = "Show answer";
      sub.textContent = "Tap the card";
    }
  }

  // ---- actions --------------------------------------------------------------------

  function act(action) {
    if (!action || !state) return;
    if (["again", "hard", "good", "easy"].indexOf(action) >= 0) {
      if (Date.now() < guardUntil) return;
      if (state.phase !== "answer") return;
      buzz(action);
      state.phase = "transition";
    } else if (action === "flip") {
      if (state.phase !== "question") return;
      buzz("tap");
      state.phase = "transition";
      var card = $("#card");
      card.classList.add("flipping");
    } else {
      buzz("tap");
      if (action === "undo") toast("Undo");
      if (action === "sync") toast("Syncing…");
    }
    if (send({ type: "action", action: action })) render();
  }

  // Card: tap to flip (buttons mode) or full gesture pad (gestures mode).
  (function bindCard() {
    var card = $("#card");
    var start = null;
    // ponytail: a fingertip aimed at the tool bar often lands on the card's edge, so taps
    // that start this close to the bar are ignored; swipes from there still count.
    function nearTools(x, y) {
      var r = $(".tools").getBoundingClientRect(), m = 32;
      return x > r.left - m && x < r.right + m && y > r.top - m && y < r.bottom + m;
    }
    card.addEventListener("pointerdown", function (e) {
      start = { x: e.clientX, y: e.clientY, t: Date.now(), id: e.pointerId, edge: nearTools(e.clientX, e.clientY) };
      card.setPointerCapture(e.pointerId);
      acquireWakeLock();
    });
    card.addEventListener("pointermove", function (e) {
      if (!start || settings.mode !== "gestures") return;
      var p = G.preview(e.clientX - start.x, e.clientY - start.y);
      $$(".hint").forEach(function (h) { h.classList.remove("lit"); });
      if (!p) { delete card.dataset.drag; return; }
      card.dataset.drag = p.dir;
      card.style.setProperty("--p", p.progress);
      var target = G.resolveAction(settings["g_" + p.dir], "answer", settings.buttons);
      card.style.setProperty("--drag-color", COLORS[target] || "var(--muted)");
      if (p.progress >= 1) card.querySelector(".hint-" + p.dir).classList.add("lit");
    });
    function end(e, cancelled) {
      if (!start) return;
      var g = cancelled ? null : G.classify(e.clientX - start.x, e.clientY - start.y, Date.now() - start.t);
      if (start.edge && (g === "tap" || g === "long")) g = null;
      start = null;
      delete card.dataset.drag;
      $$(".hint").forEach(function (h) { h.classList.remove("lit"); });
      if (!g || !state) return;
      if (settings.mode !== "gestures") { if (g === "tap") act("flip"); return; }
      act(G.resolveAction(settings["g_" + g], state.phase, settings.buttons));
    }
    card.addEventListener("pointerup", function (e) { end(e, false); });
    card.addEventListener("pointercancel", function (e) { end(e, true); });
  })();

  $$(".ans").forEach(function (b) {
    b.addEventListener("click", function () { act(b.dataset.ease); });
  });
  $$(".tools [data-action]").forEach(function (b) {
    b.addEventListener("click", function () { act(b.dataset.action); });
  });
  $("#undo").addEventListener("click", function () { act("undo"); });
  $$("[data-sync]").forEach(function (b) { b.addEventListener("click", function () { act("sync"); }); });
  $("#more-btn").addEventListener("click", function () { buzz("tap"); $("#more").showModal(); });
  $("#more").addEventListener("close", function () {
    var v = $("#more").returnValue;
    $("#more").returnValue = "";
    if (v === "settings") { fillForm(); $("#settings").showModal(); }
    else if (v) act(v);
  });

  // ---- settings sheet -------------------------------------------------------------

  var form = $("#settings-form");
  // Swipe choices leave out answer buttons this phone hides.
  function fillSwipeChoices() {
    form.querySelectorAll("#gesture-map select").forEach(function (sel) {
      sel.textContent = "";
      GESTURE_CHOICES.forEach(function (c) {
        if (COLORS[c[0]] && settings.buttons.indexOf(c[0]) < 0) return;
        var o = document.createElement("option");
        o.value = c[0]; o.textContent = c[1];
        sel.append(o);
      });
      var want = settings[sel.name];
      sel.value = G.resolveAction(want, "answer", settings.buttons) || want === "none" ? want : "none";
    });
  }
  function fillForm() {
    Object.keys(DEFAULTS).forEach(function (k) {
      var el = form.elements[k];
      if (!el) return;
      if (el instanceof RadioNodeList) el.value = settings[k];
      else if (el.type === "checkbox") el.checked = !!settings[k];
      else el.value = settings[k];
    });
    form.querySelectorAll("[name=btn]").forEach(function (c) { c.checked = settings.buttons.indexOf(c.value) >= 0; });
    fillSwipeChoices();
    $("#gesture-map").hidden = settings.mode !== "gestures";
    $("#wake-note").hidden = !!(window.isSecureContext && navigator.wakeLock);
  }
  form.addEventListener("change", function (e) {
    var el = e.target;
    if (el.name === "btn") {
      var picked = [];
      form.querySelectorAll("[name=btn]").forEach(function (c) { if (c.checked) picked.push(c.value); });
      if (!picked.length) { el.checked = true; toast("Keep at least one button"); return; }
      settings.buttons = picked;
      fillSwipeChoices();
      saveSettings();
      return;
    }
    settings[el.name] = el.type === "checkbox" ? el.checked : el.value;
    $("#gesture-map").hidden = settings.mode !== "gestures";
    saveSettings();
    if (el.name === "wake") settings.wake ? acquireWakeLock() : releaseWakeLock();
  });
  $("#preset-ag").addEventListener("click", function () {
    settings.buttons = ["again", "good"];
    saveSettings();
    fillForm();
  });
  $$("[data-open-settings]").forEach(function (b) {
    b.addEventListener("click", function () { fillForm(); $("#settings").showModal(); });
  });
  // Tapping the dimmed area around a sheet closes it.
  $$(".sheet").forEach(function (d) {
    d.addEventListener("click", function (e) { if (e.target === d) d.close(""); });
  });
  $("#forget").addEventListener("click", function () {
    if (!confirm("Forget this computer? You'll need to scan the QR code in Anki again.")) return;
    localStorage.removeItem("ar.token");
    token = null;
    if (ws) ws.close();
    $("#settings").close();
    history.replaceState(null, "", location.pathname);
    showConnect("Pair with Anki", "Open Anki, go to Tools › Anki Remote… and scan the QR code with your camera.");
  });

  // ---- connect screen ---------------------------------------------------------------

  $("#retry").addEventListener("click", reconnectNow);
  $("#paste-form").addEventListener("submit", function (e) {
    e.preventDefault();
    var raw = $("#paste").value.trim();
    try {
      var u = new URL(raw);
      var t = G.tokenFromHash(u.hash);
      if (!t) throw new Error("no token");
      location.href = u.href; // same origin: picked up by the hashchange handler
    } catch (err) {
      toast("That doesn't look like an Anki Remote link");
    }
  });

  // ---- feedback: toast, haptics, wake lock -----------------------------------------

  var toastTimer = null;
  function toast(text) {
    var el = $("#toast");
    el.textContent = text;
    el.hidden = false;
    clearTimeout(toastTimer);
    toastTimer = setTimeout(function () { el.hidden = true; }, 1800);
  }

  var PATTERNS = { tap: 10, again: [12, 40, 12], hard: 18, good: 14, easy: [8, 30, 8] };
  function buzz(kind) {
    if (!settings.haptics) return;
    if (navigator.vibrate) { navigator.vibrate(PATTERNS[kind] || 10); return; }
    // iOS 18+ plays a system haptic when a switch control toggles; no vibrate API there.
    $("#haptic").click();
  }

  var wakeLock = null;
  function acquireWakeLock() {
    if (!settings.wake || wakeLock || !window.isSecureContext || !navigator.wakeLock) return;
    navigator.wakeLock.request("screen").then(function (lock) {
      wakeLock = lock;
      lock.addEventListener("release", function () { wakeLock = null; });
    }).catch(function () {});
  }
  function releaseWakeLock() { if (wakeLock) wakeLock.release(); }
  document.addEventListener("pointerdown", acquireWakeLock, { passive: true });

  // ---- lifecycle ---------------------------------------------------------------------

  document.addEventListener("visibilitychange", function () {
    if (!document.hidden) { reconnectNow(); acquireWakeLock(); }
  });
  window.addEventListener("pageshow", reconnectNow);
  window.addEventListener("online", reconnectNow);
  window.addEventListener("hashchange", function () {
    var t = G.tokenFromHash(location.hash);
    if (!t || t === token) return;
    token = t;
    localStorage.setItem("ar.token", t);
    unauthorized = false;
    if (ws) ws.close();
    reconnectNow();
  });

  if ("serviceWorker" in navigator && window.isSecureContext && location.protocol === "https:") {
    navigator.serviceWorker.register("sw.js").catch(function () {});
  }

  applySettings();
  showConnect("Looking for Anki…", "");
  connect();
})();
