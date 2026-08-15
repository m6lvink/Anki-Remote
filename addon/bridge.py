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


