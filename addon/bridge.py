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
        state.update(
            phase=phase if phase in ("question", "answer") else "transition",
            counts=counts,
            active_queue=active,
            intervals=_intervals(mw) if phase == "answer" else [],
            flag=card.user_flag(),
            marked=card.note().has_tag("marked"),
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


