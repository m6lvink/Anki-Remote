// Pure helpers shared by the app and the node tests. No DOM access here.
(function (root) {
  "use strict";

  // Turn a finished pointer movement into a gesture name, or null when it was
  // too short to be a swipe and too long to be a tap (treated as a cancel).
  function classify(dx, dy, ms, opts) {
    var o = opts || {};
    var threshold = o.threshold || 64;
    var slop = o.slop || 12;
    var longMs = o.longMs || 550;
    var dist = Math.hypot(dx, dy);
    if (dist < slop) return ms >= longMs ? "long" : "tap";
    if (dist < threshold) return null;
    var ax = Math.abs(dx), ay = Math.abs(dy);
    if (ax > ay * 1.2) return dx > 0 ? "right" : "left";
    if (ay > ax * 1.2) return dy > 0 ? "down" : "up";
    return null; // diagonal: ambiguous, ignore rather than guess
  }

  // Live preview while dragging: which way, and how far towards committing (0..1).
  function preview(dx, dy, opts) {
    var threshold = (opts && opts.threshold) || 64;
    var dist = Math.hypot(dx, dy);
    if (dist < 12) return null;
    var dir = Math.abs(dx) > Math.abs(dy) ? (dx > 0 ? "right" : "left") : (dy > 0 ? "down" : "up");
    return { dir: dir, progress: Math.min(dist / threshold, 1) };
  }

  // Reconnect delay: exponential from 500 ms, capped at 15 s, with +-20% jitter.
  function backoff(attempt, rand) {
    var r = rand === undefined ? Math.random() : rand;
    var base = Math.min(15000, 500 * Math.pow(2, Math.max(0, attempt)));
    return Math.round(base * (0.8 + 0.4 * r));
  }

  // Pairing token from a URL fragment like "#t=abc" (also accepts "#token=abc").
  function tokenFromHash(hash) {
    var m = /[#&](?:t|token)=([A-Za-z0-9_\-]+)/.exec(hash || "");
    return m ? m[1] : null;
  }

  // What a gesture should send given the card phase and which answer buttons
  // this phone shows. Answer gestures on the question side flip the card first,
  // like tapping Show Answer; gestures for a hidden button do nothing.
  var ALL_ANSWERS = ["again", "hard", "good", "easy"];
  function resolveAction(action, phase, shown) {
    var on = shown || ALL_ANSWERS;
    if (!action || action === "none") return null;
    if (action === "primary") {
      if (phase !== "answer") return "flip";
      return on.indexOf("good") >= 0 ? "good" : on[on.length - 1];
    }
    if (ALL_ANSWERS.indexOf(action) >= 0) {
      if (on.indexOf(action) < 0) return null;
      if (phase === "question") return "flip";
    }
    return action;
  }

  // Fill in saved per-phone settings: older versions stored a tap-guard
  // delay ("0".."400"), now it's a single on/off switch.
  function migrateSettings(saved) {
    var s = Object.assign({}, saved);
    if (s.guard !== undefined) {
      if (s.noDouble === undefined) s.noDouble = s.guard !== "0";
      delete s.guard;
    }
    // ponytail: one-time switch to the new Swipe default for anything saved before v2.
    if (!s.v) { s.mode = "gestures"; s.v = 2; }
    var buttons = Array.isArray(s.buttons) ? ALL_ANSWERS.filter(function (b) { return s.buttons.indexOf(b) >= 0; }) : [];
    s.buttons = buttons.length ? buttons : ALL_ANSWERS.slice();
    return s;
  }

  var api = { classify: classify, preview: preview, backoff: backoff, tokenFromHash: tokenFromHash, resolveAction: resolveAction, migrateSettings: migrateSettings };
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  else root.Gestures = api;
})(this);
