"""Pairing window: QR code, link, HTTPS toggle and connected devices."""

from __future__ import annotations

import io
from typing import TYPE_CHECKING

from aqt import mw
from aqt.qt import (
    QApplication,
    QDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPixmap,
    QPushButton,
    Qt,
    QVBoxLayout,
)
from aqt.utils import askUser, disable_help_button, tooltip

from . import tailscale
from .vendor import segno

if TYPE_CHECKING:
    from . import Remote


def qr_pixmap(text: str) -> QPixmap:
    buf = io.BytesIO()
    segno.make(text, error="m").save(buf, kind="png", scale=7, border=3, dark="#111111", light="#ffffff")
    pix = QPixmap()
    pix.loadFromData(buf.getvalue(), "PNG")
    return pix


class PairingDialog(QDialog):
    def __init__(self, remote: "Remote") -> None:
        super().__init__(mw)
        self.remote = remote
        self.setWindowTitle("Anki Remote")
        disable_help_button(self)
        self.setMinimumWidth(420)

        self.qr = QLabel(alignment=Qt.AlignmentFlag.AlignCenter)
        self.hint = QLabel(wordWrap=True, alignment=Qt.AlignmentFlag.AlignCenter)
        self.url = QLineEdit(readOnly=True)
        copy = QPushButton("Copy link")
        copy.clicked.connect(self.copy_link)
        url_row = QHBoxLayout()
        url_row.addWidget(self.url, 1)
        url_row.addWidget(copy)

        self.network = QLabel(wordWrap=True, textFormat=Qt.TextFormat.RichText)
        self.network.setOpenExternalLinks(True)
        self.devices = QLabel(wordWrap=True)

        self.https_btn = QPushButton()
        self.https_btn.clicked.connect(self.toggle_https)
        self.server_btn = QPushButton()
        self.server_btn.clicked.connect(self.toggle_server)
        reset = QPushButton("Reset pairing")
        reset.setToolTip("Make a new link. Phones paired with the old link are disconnected.")
        reset.clicked.connect(self.reset_pairing)
        close = QPushButton("Close")
        close.clicked.connect(self.accept)
        buttons = QHBoxLayout()
        for b in (self.https_btn, self.server_btn, reset):
            buttons.addWidget(b)
        buttons.addStretch(1)
        buttons.addWidget(close)

        layout = QVBoxLayout(self)
        layout.addWidget(self.qr)
        layout.addWidget(self.hint)
        layout.addLayout(url_row)
        layout.addWidget(self.network)
        layout.addWidget(self.devices)
        layout.addLayout(buttons)

        self.remote.dialog = self
        self.finished.connect(lambda _: setattr(self.remote, "dialog", None))
        self.refresh()
        self.remote.check_https(self.refresh)

    def refresh(self) -> None:
        r = self.remote
        running = r.running
        link = r.pair_url()
        self.url.setText(link if running else "")
        if running:
            self.qr.setPixmap(qr_pixmap(link))
            self.hint.setText(
                "Scan with your phone's camera, then use <b>Add to Home Screen</b>. "
                "You only need to do this once; the link keeps working."
            )
        else:
            self.qr.setPixmap(QPixmap())
            self.hint.setText(r.last_error or "The remote server is stopped.")

        cfg = r.config()
        if r.ts:
            name = r.ts.dns_name or r.ts.ip
            net = f"Tailscale: <b>{name}</b> ({r.ts.ip})"
        elif cfg.get("listen_on_lan"):
            net = f"Tailscale not found. Serving on your local network ({tailscale.lan_ip()})."
        else:
            net = (
                "<b>Tailscale isn't running</b>, so phones can't reach this computer yet. "
                "Start Tailscale (this window updates when it's up), or set "
                "<code>listen_on_lan</code> to true in the add-on config."
            )
        if r.https:
            net += "<br>HTTPS: on (screen wake lock and home-screen app enabled)"
        elif r.https_error:
            net += f"<br><span style='color:#c0392b'>HTTPS: {r.https_error}</span>"
            if "admin" in r.https_error.lower() or "enable" in r.https_error.lower():
                net += f" <a href='{tailscale.ADMIN_DNS_URL}'>Open Tailscale DNS settings</a>"
        self.network.setText(net)

        if r.peers:
            self.devices.setText("Connected: " + ", ".join(r.peer_label(p) for p in r.peers))
        else:
            self.devices.setText("No phone connected.")

        self.https_btn.setText("Turn HTTPS off" if r.https else "Turn on HTTPS")
        self.https_btn.setEnabled(bool(r.ts and r.ts.dns_name and running))
        self.server_btn.setText("Stop server" if running else "Start server")

    def copy_link(self) -> None:
        if self.url.text():
            QApplication.clipboard().setText(self.url.text())
            tooltip("Link copied", parent=self)

    def toggle_https(self) -> None:
        self.https_btn.setEnabled(False)
        self.https_btn.setText("Working…")
        self.remote.set_https(not self.remote.https, self.refresh)

    def toggle_server(self) -> None:
        if self.remote.running:
            self.remote.stop()
        else:
            self.remote.start()
        self.refresh()

    def reset_pairing(self) -> None:
        if askUser("Make a new pairing link? Phones using the current link will need to scan again.", parent=self):
            self.remote.reset_token()
            self.refresh()
