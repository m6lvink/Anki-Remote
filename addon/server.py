"""Small HTTP + WebSocket server for the phone client.

Runs an asyncio loop in a daemon thread. Static files come from ``web_root``;
``GET /ws`` upgrades to a WebSocket (RFC 6455). Every socket must send
``{"type": "auth", "token": ...}`` as its first message before anything else
is accepted. Only the standard library is used so it works inside Anki's
bundled Python without extra packages.

Callbacks (``on_message``, ``on_authed``, ``on_clients_changed``) run on the
server thread; the caller is responsible for hopping to the Qt main thread.
"""

from __future__ import annotations

import asyncio
import base64
import hashlib
import hmac
import json
import mimetypes
import os
import struct
import threading
from typing import Callable, Optional

WS_GUID = "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"
MAX_HEADER_BYTES = 16 * 1024
MAX_MESSAGE_BYTES = 64 * 1024
AUTH_TIMEOUT = 10.0

OP_CONT, OP_TEXT, OP_BINARY, OP_CLOSE, OP_PING, OP_PONG = 0x0, 0x1, 0x2, 0x8, 0x9, 0xA

CLOSE_PROTOCOL_ERROR = 1002
CLOSE_UNSUPPORTED = 1003
CLOSE_TOO_BIG = 1009
CLOSE_UNAUTHORIZED = 4401

mimetypes.add_type("application/manifest+json", ".webmanifest")
mimetypes.add_type("text/javascript", ".js")
mimetypes.add_type("image/svg+xml", ".svg")


class ProtocolError(Exception):
    def __init__(self, code: int, reason: str = "") -> None:
        super().__init__(reason)
        self.code = code
        self.reason = reason


def accept_key(client_key: str) -> str:
    digest = hashlib.sha1((client_key + WS_GUID).encode("ascii")).digest()
    return base64.b64encode(digest).decode("ascii")


def encode_frame(opcode: int, payload: bytes = b"", mask: Optional[bytes] = None) -> bytes:
    """Build one final frame. Servers send unmasked; ``mask`` exists for tests/clients."""
    head = bytearray([0x80 | opcode])
    mask_bit = 0x80 if mask else 0
    n = len(payload)
    if n < 126:
        head.append(mask_bit | n)
    elif n < 1 << 16:
        head.append(mask_bit | 126)
        head += struct.pack("!H", n)
    else:
        head.append(mask_bit | 127)
        head += struct.pack("!Q", n)
    if mask:
        head += mask
        payload = bytes(b ^ mask[i % 4] for i, b in enumerate(payload))
    return bytes(head) + payload


def close_frame(code: int, reason: str = "") -> bytes:
    return encode_frame(OP_CLOSE, struct.pack("!H", code) + reason.encode("utf-8")[:120])


async def read_frame(reader: asyncio.StreamReader, require_mask: bool = True):
    """Read one frame -> (fin, opcode, payload). Raises ProtocolError on bad input."""
    b1, b2 = await reader.readexactly(2)
    fin = bool(b1 & 0x80)
    if b1 & 0x70:
        raise ProtocolError(CLOSE_PROTOCOL_ERROR, "reserved bits set")
    opcode = b1 & 0x0F
    masked = bool(b2 & 0x80)
    n = b2 & 0x7F
    if n == 126:
        (n,) = struct.unpack("!H", await reader.readexactly(2))
    elif n == 127:
        (n,) = struct.unpack("!Q", await reader.readexactly(8))
    if opcode >= 0x8 and (n > 125 or not fin):
        raise ProtocolError(CLOSE_PROTOCOL_ERROR, "bad control frame")
    if n > MAX_MESSAGE_BYTES:
        raise ProtocolError(CLOSE_TOO_BIG, "message too big")
    if require_mask and not masked:
        raise ProtocolError(CLOSE_PROTOCOL_ERROR, "client frames must be masked")
    mask = await reader.readexactly(4) if masked else None
    payload = await reader.readexactly(n)
    if mask:
        payload = bytes(b ^ mask[i % 4] for i, b in enumerate(payload))
    return fin, opcode, payload


def resolve_static(web_root: str, url_path: str) -> Optional[str]:
    """Map a URL path to a file inside web_root, or None (missing / traversal)."""
    path = url_path.split("?", 1)[0].split("#", 1)[0]
    if path in ("", "/"):
        path = "/index.html"
    rel = path.lstrip("/").replace("\\", "/")
    if any(part in ("..",) for part in rel.split("/")):
        return None
    root = os.path.realpath(web_root)
    full = os.path.realpath(os.path.join(root, rel))
    if full != root and not full.startswith(root + os.sep):
        return None
    return full if os.path.isfile(full) else None


class Client:
    def __init__(self, cid: int, peer: str, writer: asyncio.StreamWriter) -> None:
        self.id = cid
        self.peer = peer
        self.writer = writer
        self.authed = False

    def send_raw(self, frame: bytes) -> None:
        if not self.writer.is_closing():
            self.writer.write(frame)


class RemoteServer:
    def __init__(
        self,
        web_root: str,
        get_token: Callable[[], str],
        hosts: list[str],
        port: int,
        on_message: Callable[[int, dict], None] = lambda cid, msg: None,
        on_authed: Callable[[int], None] = lambda cid: None,
        on_clients_changed: Callable[[list[str]], None] = lambda peers: None,
    ) -> None:
        self.web_root = web_root
        self.get_token = get_token
        self.hosts = hosts
        self.port = port
        self.on_message = on_message
        self.on_authed = on_authed
        self.on_clients_changed = on_clients_changed
        self._loop: Optional[asyncio.AbstractEventLoop] = None
        self._thread: Optional[threading.Thread] = None
        self._server: Optional[asyncio.base_events.Server] = None
        self._clients: dict[int, Client] = {}
        self._next_id = 1
        self.bound_port: Optional[int] = None

    # ---- lifecycle (any thread) -------------------------------------------------

    def start(self, timeout: float = 5.0) -> None:
        """Bind and serve in a background thread. Raises OSError if binding fails."""
        ready = threading.Event()
        error: list[BaseException] = []

        def run() -> None:
            loop = asyncio.new_event_loop()
            self._loop = loop
            try:
                self._server = loop.run_until_complete(
                    asyncio.start_server(self._handle_conn, host=self.hosts, port=self.port)
                )
                self.bound_port = self._server.sockets[0].getsockname()[1]
            except BaseException as e:  # report bind errors to the caller
                error.append(e)
                ready.set()
                loop.close()
                return
            ready.set()
            try:
                loop.run_forever()
            finally:
                loop.run_until_complete(self._shutdown())
                loop.close()

        self._thread = threading.Thread(target=run, name="anki-remote-server", daemon=True)
        self._thread.start()
        if not ready.wait(timeout):
            raise OSError("server did not start in time")
        if error:
            raise error[0]

    def stop(self, timeout: float = 3.0) -> None:
        if self._loop and self._loop.is_running():
            self._loop.call_soon_threadsafe(self._loop.stop)
        if self._thread:
            self._thread.join(timeout)
        self._thread = None
        self._loop = None

    @property
    def running(self) -> bool:
        return bool(self._thread and self._thread.is_alive())

    def send(self, cid: int, msg: dict) -> None:
        self._call(self._send_now, cid, json.dumps(msg))

    def broadcast(self, msg: dict) -> None:
        self._call(self._broadcast_now, json.dumps(msg))

    def disconnect_all(self) -> None:
        self._call(self._disconnect_all_now)

    def _call(self, fn, *args) -> None:
        loop = self._loop
        if loop and loop.is_running():
            loop.call_soon_threadsafe(fn, *args)

    # ---- loop thread ---------------------------------------------------------------

    def _send_now(self, cid: int, text: str) -> None:
        c = self._clients.get(cid)
        if c and c.authed:
            c.send_raw(encode_frame(OP_TEXT, text.encode("utf-8")))

    def _broadcast_now(self, text: str) -> None:
        frame = encode_frame(OP_TEXT, text.encode("utf-8"))
        for c in list(self._clients.values()):
            if c.authed:
                c.send_raw(frame)

    def _disconnect_all_now(self) -> None:
        for c in list(self._clients.values()):
            c.send_raw(close_frame(CLOSE_UNAUTHORIZED, "pairing reset"))
            c.writer.close()

    def _peers_changed(self) -> None:
        self.on_clients_changed([c.peer for c in self._clients.values() if c.authed])

    async def _shutdown(self) -> None:
        if self._server:
            self._server.close()
        for c in list(self._clients.values()):
            c.send_raw(close_frame(1001, "server shutting down"))
            c.writer.close()
        if self._server:
            try:
                await asyncio.wait_for(self._server.wait_closed(), 1.0)
            except (asyncio.TimeoutError, Exception):
                pass

