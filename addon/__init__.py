"""Anki Remote: control desktop Anki from a phone browser over Tailscale or LAN."""

from __future__ import annotations

import os
import secrets
from typing import Any, Callable, Optional

from anki.hooks import runHook
from aqt import gui_hooks, mw
from aqt.qt import QAction, QKeySequence, QTimer
from aqt.utils import tooltip

from . import bridge, server, tailscale
from .keepawake import KeepAwake

ADDON_DIR = os.path.dirname(__file__)
WEB_ROOT = os.path.join(ADDON_DIR, "web")
USER_FILES = os.path.join(ADDON_DIR, "user_files")  # kept by Anki across add-on updates
TOKEN_FILE = os.path.join(USER_FILES, "token")
WATCH_INTERVAL_MS = 30_000


class Remote:
    def __init__(self) -> None:
        self.srv: Optional[server.RemoteServer] = None
        self.ts: Optional[tailscale.TailscaleInfo] = None
        self.peers: list[str] = []
        self.names: dict[str, str] = {}
        self.https = False
        self.https_error = ""
        self.last_error = ""
        self.dialog = None
        self.awake = KeepAwake()
        self._token = self._load_token()
        self._bound_ip: Optional[str] = None
        self._push_pending = False
        self.timer = QTimer(mw)
        self.timer.timeout.connect(self.watch)

    # ---- config / token ---------------------------------------------------------

    def config(self) -> dict[str, Any]:
        return mw.addonManager.getConfig(__name__) or {}

    def port(self) -> int:
        return int(self.config().get("port", 61335))

    def https_port(self) -> int:
        return int(self.config().get("https_port", 61336))

    @staticmethod
    def _load_token() -> str:
        try:
            with open(TOKEN_FILE, encoding="utf-8") as f:
                token = f.read().strip()
            if len(token) >= 32:
                return token
        except OSError:
            pass
        return Remote._write_token()

    @staticmethod
    def _write_token() -> str:
        token = secrets.token_urlsafe(32)
        os.makedirs(USER_FILES, exist_ok=True)
        with open(TOKEN_FILE, "w", encoding="utf-8") as f:
            f.write(token)
        return token

    def reset_token(self) -> None:
        self._token = self._write_token()
        if self.srv:
            self.srv.disconnect_all()

    # ---- server lifecycle ---------------------------------------------------------

    @property
    def running(self) -> bool:
        return bool(self.srv and self.srv.running)

    def start(self) -> None:
        self.stop()
        cfg = self.config()
        self.ts = tailscale.get_info()
        if cfg.get("listen_on_lan"):
            hosts = ["0.0.0.0"]
        else:
            hosts = ([self.ts.ip] if self.ts else []) + ["127.0.0.1"]
        srv = server.RemoteServer(
            WEB_ROOT,
            lambda: self._token,
            hosts,
            self.port(),
            on_message=lambda cid, msg: mw.taskman.run_on_main(lambda: self.on_message(cid, msg)),
            on_authed=lambda cid: mw.taskman.run_on_main(lambda: self.send_initial(cid)),
            on_clients_changed=lambda peers: mw.taskman.run_on_main(lambda: self.on_peers(peers)),
        )
        try:
            srv.start()
        except OSError as e:
            self.last_error = (
                f"Couldn't start the remote on port {self.port()} ({e}). Another program or another "
                "Anki window may be using it; change \"port\" in the add-on config."
            )
            print("Anki Remote:", self.last_error)
        else:
            self.srv = srv
            self.last_error = ""
            self._bound_ip = self.ts.ip if self.ts else None
        self.timer.start(WATCH_INTERVAL_MS)
        self.redraw()

    def stop(self) -> None:
        self.timer.stop()
        if self.srv:
            self.srv.stop()
        self.srv = None
        self.on_peers([])

    def watch(self) -> None:
        """Rebind when Tailscale comes up, goes down or changes address."""

        def done(fut) -> None:
            info = fut.result()
            if not self.config().get("listen_on_lan") and (info.ip if info else None) != self._bound_ip:
                self.start()
            else:
                self.ts = info
            self.refresh_dialog()

        mw.taskman.run_in_background(tailscale.get_info, done, uses_collection=False)

    # ---- HTTPS via tailscale serve -----------------------------------------------

    def check_https(self, callback: Callable[[], None]) -> None:
        def done(fut) -> None:
            self.https = bool(fut.result())
            callback()

        mw.taskman.run_in_background(lambda: tailscale.serve_status(self.https_port(), self.port()), done, uses_collection=False)

    def set_https(self, on: bool, callback: Callable[[], None]) -> None:
        def task():
            if on:
                return tailscale.enable_serve(self.https_port(), self.port())
            return tailscale.disable_serve(self.https_port())

        def done(fut) -> None:
            ok, msg = fut.result()
            if ok:
                self.https = on
            self.https_error = "" if ok else msg
            callback()

        mw.taskman.run_in_background(task, done, uses_collection=False)

    def pair_url(self) -> str:
        cfg = self.config()
        if self.https and self.ts and self.ts.dns_name:
            return f"https://{self.ts.dns_name}:{self.https_port()}/#t={self._token}"
        if self.ts:
            host = self.ts.ip
        elif cfg.get("listen_on_lan"):
            host = tailscale.lan_ip()
        else:
            host = "127.0.0.1"
        return f"http://{host}:{self.port()}/#t={self._token}"

    # ---- messages from phones (main thread) ----------------------------------------

    def send_initial(self, cid: int) -> None:
        if self.srv and mw.col:
            self.srv.send(cid, bridge.snapshot(mw, self.config().get("send_card_preview", False)))
            self.srv.send(cid, {"type": "decks", "decks": bridge.deck_list(mw)})

    def on_message(self, cid: int, msg: dict) -> None:
        if not self.srv or not mw.col:
            return
        kind = msg.get("type")
        if kind == "action":
            action = msg.get("action")
            try:
                if not isinstance(action, str):
                    raise bridge.ActionError("missing action")
                label = bridge.perform(mw, action, msg.get("arg"), run_hook=runHook)
            except bridge.ActionError as e:
                self.srv.send(cid, {"type": "error", "message": str(e)})
                return
            except Exception as e:  # never let a phone tap crash Anki
                print("Anki Remote action failed:", action, repr(e))
                self.srv.send(cid, {"type": "error", "message": f"{action} failed"})
                return
            if label and self.config().get("desktop_feedback", True):
                tooltip(label, period=700)
            self.push_state()
        elif kind == "get_decks":
            self.srv.send(cid, {"type": "decks", "decks": bridge.deck_list(mw)})
        elif kind == "get_state":
            self.srv.send(cid, bridge.snapshot(mw, self.config().get("send_card_preview", False)))

    def push_state(self, *_args: Any, **_kwargs: Any) -> None:
        """Coalesce bursts of hook calls into one state broadcast."""
        if not self.srv or not self.peers or self._push_pending:
            return
        self._push_pending = True
        QTimer.singleShot(60, self._flush_state)

    def on_op(self, *_args: Any, **_kwargs: Any) -> None:
        self.push_state()
        if self.peers:
            # Run after Anki's own handler has marked the screen as needing a redraw.
            QTimer.singleShot(0, self._refresh_screen)

    def _refresh_screen(self) -> None:
        """Anki postpones redrawing after changes like undo until its window is focused
        again, which is never while you're on the phone, so redraw now."""
        screen = {"review": mw.reviewer, "overview": mw.overview, "deckBrowser": mw.deckBrowser}.get(mw.state)
        if not screen or not getattr(screen, "_refresh_needed", None):
            return
        try:
            screen.refresh_if_needed()
            if hasattr(mw, "fade_in_webview"):
                mw.fade_in_webview()
        except Exception as e:
            print("Anki Remote: redraw failed", repr(e))
        self.push_state()

    def _flush_state(self) -> None:
        self._push_pending = False
        if self.srv and mw.col:
            self.srv.broadcast(bridge.snapshot(mw, self.config().get("send_card_preview", False)))

    def on_peers(self, peers: list[str]) -> None:
        self.peers = peers
        self.awake.set(bool(peers) and self.config().get("keep_desktop_awake", True))
        if peers and any(p not in self.names for p in peers):

            def done(fut) -> None:
                self.names = fut.result()
                self.refresh_dialog()

            mw.taskman.run_in_background(tailscale.device_names, done, uses_collection=False)
        self.redraw()
        self.refresh_dialog()

    def peer_label(self, ip: str) -> str:
        if ip == "127.0.0.1":
            return "phone via HTTPS"
        return self.names.get(ip, ip)

    # ---- UI ---------------------------------------------------------------------

    def refresh_dialog(self) -> None:
        if self.dialog:
            self.dialog.refresh()

    def redraw(self) -> None:
        if getattr(mw, "toolbar", None) and mw.col:
            mw.toolbar.draw()

    def toolbar_label(self) -> str:
        if not self.running:
            return "Remote ✕"
        return "Remote ✓" if self.peers else "Remote"

    def open_dialog(self) -> None:
        from .pairing import PairingDialog

        if self.dialog:
            self.dialog.raise_()
            self.dialog.activateWindow()
            return
        if not self.running:
            self.start()
        PairingDialog(self).show()


remote = Remote()


def on_profile_open() -> None:
    if remote.config().get("autostart", True):
        remote.start()


def add_toolbar_link(links: list[str], toolbar) -> None:
    links.append(
        toolbar.create_link(
            "anki-remote",
            remote.toolbar_label(),
            remote.open_dialog,
            tip="Anki Remote: pair your phone (Ctrl+Shift+R)",
            id="anki-remote",
        )
    )


gui_hooks.profile_did_open.append(on_profile_open)
gui_hooks.profile_will_close.append(remote.stop)
gui_hooks.top_toolbar_did_init_links.append(add_toolbar_link)
for hook in (
    gui_hooks.state_did_change,
    gui_hooks.reviewer_did_show_question,
    gui_hooks.reviewer_did_show_answer,
    gui_hooks.reviewer_will_end,
    gui_hooks.undo_state_did_change,
    gui_hooks.sync_did_finish,
):
    hook.append(remote.push_state)
gui_hooks.operation_did_execute.append(remote.on_op)

_action = QAction("Anki Remote…", mw)
_action.setShortcut(QKeySequence("Ctrl+Shift+R"))
_action.triggered.connect(remote.open_dialog)
mw.form.menuTools.addAction(_action)
