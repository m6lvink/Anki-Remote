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

  // What a gesture should send given the card phase. Answer gestures on the
  // question side flip the card first, like tapping Show Answer.
  var ANSWERS = { again: 1, hard: 1, good: 1, easy: 1 };
  function resolveAction(action, phase) {
    if (!action || action === "none") return null;
    if (action === "primary") return phase === "answer" ? "good" : "flip";
    if (phase === "question" && ANSWERS[action]) return "flip";
    return action;
  }

  var api = { classify: classify, preview: preview, backoff: backoff, tokenFromHash: tokenFromHash, resolveAction: resolveAction };
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  else root.Gestures = api;
})(this);
