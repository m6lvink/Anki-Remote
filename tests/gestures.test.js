const test = require("node:test");
const assert = require("node:assert/strict");
const G = require("../addon/web/gestures.js");

test("taps and long presses", () => {
  assert.equal(G.classify(0, 0, 80), "tap");
  assert.equal(G.classify(5, -4, 200), "tap");
  assert.equal(G.classify(3, 3, 700), "long");
});

test("swipes in four directions", () => {
  assert.equal(G.classify(120, 10, 150), "right");
  assert.equal(G.classify(-120, 10, 150), "left");
  assert.equal(G.classify(5, 120, 150), "down");
  assert.equal(G.classify(5, -120, 150), "up");
});

test("short drags and diagonals are ignored", () => {
  assert.equal(G.classify(40, 0, 150), null);
  assert.equal(G.classify(100, 95, 150), null);
});

test("custom threshold", () => {
  assert.equal(G.classify(40, 0, 150, { threshold: 30 }), "right");
});

test("drag preview", () => {
  assert.equal(G.preview(4, 2), null);
  assert.deepEqual(G.preview(32, 0), { dir: "right", progress: 0.5 });
  assert.equal(G.preview(0, -200).progress, 1);
});

test("backoff grows, caps and jitters within 20%", () => {
  assert.equal(G.backoff(0, 0.5), 500);
  assert.equal(G.backoff(3, 0.5), 4000);
  assert.equal(G.backoff(30, 0.5), 15000);
  assert.equal(G.backoff(30, 0), 12000);
  assert.equal(G.backoff(30, 1), 18000);
});

test("token from hash", () => {
  assert.equal(G.tokenFromHash("#t=abc-DEF_123"), "abc-DEF_123");
  assert.equal(G.tokenFromHash("#x=1&token=zz"), "zz");
  assert.equal(G.tokenFromHash(""), null);
  assert.equal(G.tokenFromHash("#t=<script>"), null);
});

test("gesture actions respect card phase", () => {
  assert.equal(G.resolveAction("primary", "question"), "flip");
  assert.equal(G.resolveAction("primary", "answer"), "good");
  assert.equal(G.resolveAction("again", "question"), "flip");
  assert.equal(G.resolveAction("again", "answer"), "again");
  assert.equal(G.resolveAction("undo", "question"), "undo");
  assert.equal(G.resolveAction("none", "answer"), null);
});

test("hidden answer buttons are skipped", () => {
  const ag = ["again", "good"];
  assert.equal(G.resolveAction("primary", "answer", ag), "good");
  assert.equal(G.resolveAction("primary", "answer", ["again", "hard"]), "hard");
  assert.equal(G.resolveAction("primary", "question", ag), "flip");
  assert.equal(G.resolveAction("easy", "answer", ag), null);
  assert.equal(G.resolveAction("easy", "question", ag), null);
  assert.equal(G.resolveAction("good", "question", ag), "flip");
  assert.equal(G.resolveAction("undo", "answer", ag), "undo");
});

test("old settings migrate", () => {
  assert.deepEqual(G.migrateSettings({ guard: "0" }), { noDouble: false, mode: "gestures", v: 2, buttons: ["again", "hard", "good", "easy"] });
  assert.equal(G.migrateSettings({ guard: "250" }).noDouble, true);
  assert.equal(G.migrateSettings({ guard: "250", noDouble: false }).noDouble, false);
  assert.deepEqual(G.migrateSettings({ buttons: ["good", "again", "bogus"] }).buttons, ["again", "good"]);
  assert.deepEqual(G.migrateSettings({ buttons: [] }).buttons, ["again", "hard", "good", "easy"]);
});

test("swipe becomes the default once, later choices stick", () => {
  assert.equal(G.migrateSettings({ mode: "buttons" }).mode, "gestures");
  assert.equal(G.migrateSettings({ mode: "buttons", v: 2 }).mode, "buttons");
  assert.equal(G.migrateSettings({}).v, 2);
});
