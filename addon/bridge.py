"""Read Anki's state and perform remote actions.

Every function here must run on the Qt main thread and receives the main
window ``mw`` explicitly, which keeps the module importable (and testable)
without Anki.
"""

from __future__ import annotations

import html
import re
from typing import Any, Callable, Optional

ANSWERS = {"again": 1, "hard": 2, "good": 3, "easy": 4}
SCREENS = ("deckBrowser", "overview", "review")
FLAG_ACTIONS = {f"flag_{i}": i for i in range(1, 8)}
HOOK_ACTIONS = {f"hook_{i}": f"AnkiRemote.hook{i}" for i in range(1, 4)}

# Page scrolling and hint reveal behave like AnkiMote's, done in the page instead
# of round-tripping the scroll offset through Python.
SCROLL_JS = "window.scrollBy({top: window.innerHeight * %s, behavior: '%s'});"
SHOW_HINTS_JS = """
document.querySelectorAll('a.hint').forEach(function (a) { if (a.onclick) a.onclick(); });
var io = document.getElementById('io-revl-btn'); if (io && io.onclick) io.onclick();
"""
AMBOSS_JS = {
    "amboss_next": "ambossAddon.tooltip.tooltips.rotateTooltips();",
    "amboss_prev": "ambossAddon.tooltip.tooltips.rotateTooltips(true);",
    "amboss_close": "ambossAddon.tooltip.tooltips.hideAll();",
}
WEB_ACTIONS = {
    "scroll_up": SCROLL_JS % ("-0.15", "auto"),
    "scroll_down": SCROLL_JS % ("0.15", "auto"),
    "page_up": SCROLL_JS % ("-0.75", "smooth"),
    "page_down": SCROLL_JS % ("0.75", "smooth"),
    "show_hints": SHOW_HINTS_JS,
    **{k: "try { %s } catch (e) {}" % v for k, v in AMBOSS_JS.items()},
}


class ActionError(Exception):
    pass


def _reviewing(mw) -> bool:
    return mw.state == "review" and getattr(mw.reviewer, "card", None) is not None


def plain_text(fragment: str, limit: int = 280) -> str:
    text = re.sub(r"(?is)<(style|script)\b.*?</\1>", " ", fragment or "")
    text = re.sub(r"(?i)<br\s*/?>|</(div|p|li)>", "\n", text)
    text = html.unescape(re.sub(r"<[^>]+>", "", text))
    text = re.sub(r"[ \t\r\f\v]+", " ", text)
    text = re.sub(r"\n\s*\n+", "\n", text).strip()
    return text[: limit - 1] + "…" if len(text) > limit else text


def _counts(mw) -> tuple[Optional[int], list[int]]:
    v3 = getattr(mw.reviewer, "_v3", None)
    if v3 is not None:
        try:
            idx, counts = v3.counts()
            return idx, list(counts)
        except Exception:
            pass
    try:
        return None, list(mw.col.sched.counts())
    except Exception:
        return None, []


def _intervals(mw) -> list[str]:
    v3 = getattr(mw.reviewer, "_v3", None)
    if v3 is None:
        return []
    try:
        return list(mw.col.sched.describe_next_states(v3.states))
    except Exception:
        return []


def snapshot(mw, include_preview: bool = False) -> dict[str, Any]:
    state: dict[str, Any] = {
        "type": "state",
        "screen": mw.state if mw.state in SCREENS else "other",
        "deck": "",
        "can_undo": False,
    }
    col = getattr(mw, "col", None)
    if col is None:
        return state
    try:
        state["deck"] = col.decks.current()["name"]
    except Exception:
        pass
    try:
        state["can_undo"] = bool(mw.undo_actions_info().can_undo)
    except Exception:
        pass
    if state["screen"] == "review" and _reviewing(mw):
        card = mw.reviewer.card
        active, counts = _counts(mw)
        phase = mw.reviewer.state
        # The reviewer's card object isn't reloaded when a flag/mark op lands, so read the DB.
        fresh = col.get_card(card.id)
        state.update(
            phase=phase if phase in ("question", "answer") else "transition",
            counts=counts,
            active_queue=active,
            intervals=_intervals(mw) if phase == "answer" else [],
            flag=fresh.user_flag(),
            marked=fresh.note().has_tag("marked"),
        )
        if include_preview:
            state["preview"] = plain_text(card.question())
    elif state["screen"] == "overview":
        try:
            state["counts"] = list(col.sched.counts())
        except Exception:
            pass
    return state


def deck_list(mw) -> list[dict[str, Any]]:
    """Flattened deck tree with due counts, in Anki's display order."""
    out: list[dict[str, Any]] = []

    def walk(node, depth: int) -> None:
        for child in node.children:
            out.append(
                {
                    "id": child.deck_id,
                    "name": child.name,
                    "depth": depth,
                    "counts": [child.new_count, child.learn_count, child.review_count],
                }
            )
            walk(child, depth + 1)

    walk(mw.col.sched.deck_due_tree(), 0)
    return out


def perform(mw, action: str, arg: Any = None, run_hook: Optional[Callable[[str], None]] = None) -> Optional[str]:
    """Run one remote action. Returns a short label for desktop feedback, or None.

    Actions that don't fit the current screen (e.g. answering while the question
    is showing) are ignored rather than guessed at, so a stale phone state can
    never rate the wrong card.
    """
    if action not in KNOWN_ACTIONS:
        raise ActionError(f"unknown action: {action}")
    reviewer = mw.reviewer

    if action == "flip":
        if _reviewing(mw) and reviewer.state == "question":
            reviewer._getTypedAnswer()
        return None
    if action in ANSWERS:
        if _reviewing(mw) and reviewer.state == "answer":
            reviewer._answerCard(ANSWERS[action])
            return action.capitalize()
        return None
    if action == "undo":
        if mw.undo_actions_info().can_undo:
            mw.undo()
            return "Undo"
        return None
    if action == "study_deck":
        try:
            did = int(arg)
        except (TypeError, ValueError):
            raise ActionError("study_deck needs a deck id")
        if not mw.col.decks.get(did, default=False):
            raise ActionError("unknown deck")
        mw.col.decks.select(did)
        mw.moveToState("review")
        return None
    if action == "go_decks":
        mw.moveToState("deckBrowser")
        return None
    if action == "sync":
        mw.on_sync_button_clicked()  # same as the Sync button in Anki's toolbar
        return None
    if action in HOOK_ACTIONS:
        if run_hook:
            run_hook(HOOK_ACTIONS[action])
        return None

    if not _reviewing(mw):
        return None
    if action in FLAG_ACTIONS:
        reviewer.set_flag_on_current_card(FLAG_ACTIONS[action])
        return "Flag"
    if action == "mark":
        reviewer.toggle_mark_on_current_note()
        return "Mark"
    if action == "bury":
        reviewer.bury_current_card()
        return "Buried"
    if action == "suspend":
        reviewer.suspend_current_card()
        return "Suspended"
    if action == "replay_audio":
        reviewer.replayAudio()
        return None
    if action in WEB_ACTIONS:
        reviewer.web.eval(WEB_ACTIONS[action])
        return None
    raise ActionError(f"unknown action: {action}")


KNOWN_ACTIONS = frozenset(
    ["flip", "undo", "study_deck", "go_decks", "sync", "mark", "bury", "suspend", "replay_audio"]
    + list(ANSWERS) + list(FLAG_ACTIONS) + list(HOOK_ACTIONS) + list(WEB_ACTIONS)
)
