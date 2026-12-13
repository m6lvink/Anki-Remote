import os
import sys
import unittest
from types import SimpleNamespace as NS

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "addon"))

import bridge  # noqa: E402


class FakeReviewer:
    def __init__(self, state="question"):
        self.state = state
        self.card = NS(
            id=7,
            user_flag=lambda: 2,
            note=lambda: NS(has_tag=lambda t: t == "marked"),
            question=lambda: "<style>.x{}</style><div>What is <b>ATP</b>?</div><br>Hint",
        )
        self._v3 = NS(counts=lambda: (1, [5, 3, 40]), states="STATES")
        self.calls = []
        self.web = NS(eval=lambda js: self.calls.append(("eval", js)))

    def _getTypedAnswer(self):
        self.calls.append("flip")
        self.state = "answer"

    def _answerCard(self, ease):
        self.calls.append(("answer", ease))

    def set_flag_on_current_card(self, n):
        self.calls.append(("flag", n))

    def toggle_mark_on_current_note(self):
        self.calls.append("mark")

    def bury_current_card(self):
        self.calls.append("bury")

    def suspend_current_card(self):
        self.calls.append("suspend")

    def replayAudio(self):
        self.calls.append("replay")


def node(did, name, counts, children=()):
    return NS(deck_id=did, name=name, new_count=counts[0], learn_count=counts[1],
              review_count=counts[2], children=list(children))


class FakeMW:
    def __init__(self, state="review", phase="question"):
        self.state = state
        self.reviewer = FakeReviewer(phase)
        self.moves = []
        self.undone = False
        self.synced = False
        self.selected = None
        decks = {1: {"name": "Default"}, 10: {"name": "Japanese"}}
        self.col = NS(
            get_card=lambda cid: self.reviewer.card,
            decks=NS(
                current=lambda: {"name": "Japanese"},
                get=lambda did, default=False: decks.get(did, default),
                select=lambda did: setattr(self, "selected", did),
            ),
            sched=NS(
                describe_next_states=lambda s: ["1m", "6m", "1d", "4d"] if s == "STATES" else [],
                counts=lambda: (1, 2, 3),
                deck_due_tree=lambda: node(0, "", (0, 0, 0), [
                    node(10, "Japanese", (5, 3, 40), [node(11, "Kanji", (1, 0, 9))]),
                    node(12, "Chinese", (0, 0, 0)),
                ]),
            ),
        )

    def on_sync_button_clicked(self):
        self.synced = True

    def undo_actions_info(self):
        return NS(can_undo=True)

    def undo(self):
        self.undone = True

    def moveToState(self, s):
        self.moves.append(s)


class SnapshotTests(unittest.TestCase):
    def test_review_question(self):
        s = bridge.snapshot(FakeMW())
        self.assertEqual(s["screen"], "review")
        self.assertEqual(s["phase"], "question")
        self.assertEqual(s["counts"], [5, 3, 40])
        self.assertEqual(s["active_queue"], 1)
        self.assertEqual(s["intervals"], [])
        self.assertEqual(s["deck"], "Japanese")
        self.assertEqual(s["flag"], 2)
        self.assertTrue(s["marked"])
        self.assertNotIn("preview", s)

    def test_review_answer_has_intervals_and_preview(self):
        s = bridge.snapshot(FakeMW(phase="answer"), include_preview=True)
        self.assertEqual(s["intervals"], ["1m", "6m", "1d", "4d"])
        self.assertEqual(s["preview"], "What is ATP?\nHint")

    def test_other_screens(self):
        self.assertEqual(bridge.snapshot(FakeMW(state="deckBrowser"))["screen"], "deckBrowser")
        self.assertEqual(bridge.snapshot(FakeMW(state="overview"))["counts"], [1, 2, 3])
        self.assertEqual(bridge.snapshot(FakeMW(state="startup"))["screen"], "other")

    def test_no_collection(self):
        mw = FakeMW(state="profileManager")
        mw.col = None
        self.assertEqual(bridge.snapshot(mw)["screen"], "other")

    def test_deck_list_flattens(self):
        decks = bridge.deck_list(FakeMW())
        self.assertEqual([(d["id"], d["depth"]) for d in decks], [(10, 0), (11, 1), (12, 0)])
        self.assertEqual(decks[0]["counts"], [5, 3, 40])


class PerformTests(unittest.TestCase):
    def test_answer_ignored_on_question(self):
        mw = FakeMW(phase="question")
        self.assertIsNone(bridge.perform(mw, "good"))
        self.assertEqual(mw.reviewer.calls, [])

    def test_flip_then_answer(self):
        mw = FakeMW(phase="question")
        bridge.perform(mw, "flip")
        self.assertEqual(bridge.perform(mw, "easy"), "Easy")
        self.assertEqual(mw.reviewer.calls, ["flip", ("answer", 4)])

    def test_flip_ignored_on_answer(self):
        mw = FakeMW(phase="answer")
        bridge.perform(mw, "flip")
        self.assertEqual(mw.reviewer.calls, [])

    def test_all_eases(self):
        for action, ease in bridge.ANSWERS.items():
            mw = FakeMW(phase="answer")
            bridge.perform(mw, action)
            self.assertEqual(mw.reviewer.calls, [("answer", ease)])

    def test_undo(self):
        mw = FakeMW()
        self.assertEqual(bridge.perform(mw, "undo"), "Undo")
        self.assertTrue(mw.undone)

    def test_study_deck(self):
        mw = FakeMW(state="deckBrowser")
        bridge.perform(mw, "study_deck", 10)
        self.assertEqual(mw.selected, 10)
        self.assertEqual(mw.moves, ["review"])
        with self.assertRaises(bridge.ActionError):
            bridge.perform(mw, "study_deck", 999)
        with self.assertRaises(bridge.ActionError):
            bridge.perform(mw, "study_deck", "abc")

    def test_card_actions_need_review(self):
        mw = FakeMW(state="deckBrowser")
        self.assertIsNone(bridge.perform(mw, "bury"))
        self.assertEqual(mw.reviewer.calls, [])

    def test_card_actions(self):
        mw = FakeMW(phase="answer")
        for a in ("flag_3", "mark", "bury", "suspend", "replay_audio", "page_down", "show_hints"):
            bridge.perform(mw, a)
        calls = mw.reviewer.calls
        self.assertEqual(calls[:5], [("flag", 3), "mark", "bury", "suspend", "replay"])
        self.assertIn("0.75", calls[5][1])
        self.assertIn("hint", calls[6][1])

    def test_hooks(self):
        ran = []
        bridge.perform(FakeMW(state="deckBrowser"), "hook_2", run_hook=ran.append)
        self.assertEqual(ran, ["AnkiRemote.hook2"])

    def test_sync_works_from_any_screen(self):
        mw = FakeMW(state="deckBrowser")
        bridge.perform(mw, "sync")
        self.assertTrue(mw.synced)

    def test_unknown_action_rejected_everywhere(self):
        for state in ("review", "deckBrowser"):
            with self.assertRaises(bridge.ActionError):
                bridge.perform(FakeMW(state=state), "__import__('os')")


if __name__ == "__main__":
    unittest.main()
