"""Serve the phone UI against a fake Anki, for working on the web client without Anki.

    python scripts/dev_server.py [--host 127.0.0.1] [--port 61399]

Prints a pairing link. Studying a deck walks through a few fake cards.
"""

import argparse
import os
import sys
import threading

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "addon")
sys.path.insert(0, ROOT)

import server  # noqa: E402

TOKEN = "dev-token-0123456789abcdef0123456789"
DECKS = [
    {"id": 1, "name": "Japanese", "depth": 0, "counts": [5, 2, 31]},
    {"id": 2, "name": "Kanji", "depth": 1, "counts": [5, 0, 12]},
    {"id": 3, "name": "Vocabulary", "depth": 1, "counts": [0, 2, 19]},
    {"id": 4, "name": "Pharmacology", "depth": 0, "counts": [0, 0, 0]},
]


class FakeAnki:
    def __init__(self):
        self.lock = threading.Lock()
        self.screen, self.phase, self.deck = "deckBrowser", None, "Japanese"
        self.counts, self.history = [5, 2, 31], []

    def state(self):
        s = {"type": "state", "screen": self.screen, "deck": self.deck, "can_undo": bool(self.history)}
        if self.screen == "review":
            s.update(phase=self.phase, counts=self.counts, active_queue=2, flag=0, marked=False,
                     intervals=["<1m", "6m", "1d", "4d"] if self.phase == "answer" else [],
                     preview="食べる - to eat")
        return s

    def handle(self, msg):
        a, arg = msg.get("action"), msg.get("arg")
        with self.lock:
            if a == "study_deck":
                self.deck = next((d["name"] for d in DECKS if d["id"] == arg), self.deck)
                self.screen, self.phase = "review", "question"
            elif a == "flip" and self.phase == "question":
                self.phase = "answer"
            elif a in ("again", "hard", "good", "easy") and self.phase == "answer":
                self.history.append(list(self.counts))
                self.counts[2] = max(0, self.counts[2] - 1)
                self.phase = "question"
            elif a == "undo" and self.history:
                self.counts, self.phase = self.history.pop(), "answer"
            elif a == "go_decks":
                self.screen, self.phase = "deckBrowser", None
            return self.state()


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--host", default="127.0.0.1")
    p.add_argument("--port", type=int, default=61399)
    args = p.parse_args()
    anki = FakeAnki()
    srv = None

    def on_message(cid, msg):
        if msg.get("type") == "get_decks":
            srv.send(cid, {"type": "decks", "decks": DECKS})
        elif msg.get("type") == "action":
            srv.broadcast(anki.handle(msg))

    def on_authed(cid):
        srv.send(cid, anki.state())
        srv.send(cid, {"type": "decks", "decks": DECKS})

    srv = server.RemoteServer(os.path.join(ROOT, "web"), lambda: TOKEN, [args.host], args.port,
                              on_message=on_message, on_authed=on_authed)
    srv.start()
    print(f"http://{args.host}:{srv.bound_port}/#t={TOKEN}", flush=True)
    try:
        threading.Event().wait()
    except KeyboardInterrupt:
        srv.stop()


if __name__ == "__main__":
    main()
