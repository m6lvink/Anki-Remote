import asyncio
import base64
import json
import os
import socket
import sys
import tempfile
import threading
import time
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "addon"))

import server  # noqa: E402

TOKEN = "s3cret-token"


class FrameTests(unittest.TestCase):
    def test_accept_key_matches_rfc6455_example(self):
        self.assertEqual(server.accept_key("dGhlIHNhbXBsZSBub25jZQ=="), "s3pPLMBiTxaQ9kYGzzhZRbK+xOo=")

    def roundtrip(self, payload: bytes):
        frame = server.encode_frame(server.OP_TEXT, payload, mask=b"\x01\x02\x03\x04")

        async def go():
            r = asyncio.StreamReader()
            r.feed_data(frame)
            r.feed_eof()
            return await server.read_frame(r)

        return asyncio.run(go())

    def test_roundtrip_small_medium_large(self):
        for n in (0, 5, 125, 126, 300, 65535, 65536):
            if n > server.MAX_MESSAGE_BYTES:
                continue
            fin, op, data = self.roundtrip(b"x" * n)
            self.assertTrue(fin)
            self.assertEqual(op, server.OP_TEXT)
            self.assertEqual(len(data), n)

    def test_oversize_rejected(self):
        with self.assertRaises(server.ProtocolError) as cm:
            self.roundtrip(b"x" * (server.MAX_MESSAGE_BYTES + 1))
        self.assertEqual(cm.exception.code, server.CLOSE_TOO_BIG)

    def test_unmasked_client_frame_rejected(self):
        async def go():
            r = asyncio.StreamReader()
            r.feed_data(server.encode_frame(server.OP_TEXT, b"hi"))
            r.feed_eof()
            return await server.read_frame(r)

        with self.assertRaises(server.ProtocolError):
            asyncio.run(go())


class StaticTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = os.path.join(self.tmp.name, "web")
        os.makedirs(self.root)
        with open(os.path.join(self.root, "index.html"), "w") as f:
            f.write("<h1>hi</h1>")
        with open(os.path.join(self.tmp.name, "secret.txt"), "w") as f:
            f.write("nope")

    def tearDown(self):
        self.tmp.cleanup()

    def test_root_maps_to_index(self):
        self.assertTrue(server.resolve_static(self.root, "/").endswith("index.html"))
        self.assertTrue(server.resolve_static(self.root, "/?x=1#t=abc").endswith("index.html"))

    def test_traversal_blocked(self):
        for p in ("/../secret.txt", "/..%2fsecret.txt", "/..\\secret.txt", "/web/../../secret.txt"):
            self.assertIsNone(server.resolve_static(self.root, p), p)

    def test_missing_is_none(self):
        self.assertIsNone(server.resolve_static(self.root, "/nope.js"))


class WsClient:
    """Minimal blocking WebSocket client for tests."""

    def __init__(self, port: int):
        self.sock = socket.create_connection(("127.0.0.1", port), timeout=5)
        key = base64.b64encode(os.urandom(16)).decode()
        self.sock.sendall(
            (
                "GET /ws HTTP/1.1\r\nHost: x\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
                f"Sec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\n\r\n"
            ).encode()
        )
        resp = b""
        while b"\r\n\r\n" not in resp:
            resp += self.sock.recv(1024)
        head, self.buf = resp.split(b"\r\n\r\n", 1)
        assert b"101" in head.split(b"\r\n")[0], head
        assert server.accept_key(key).encode() in head

    def send(self, obj):
        self.sock.sendall(server.encode_frame(server.OP_TEXT, json.dumps(obj).encode(), mask=os.urandom(4)))

    def _need(self, n):
        while len(self.buf) < n:
            chunk = self.sock.recv(4096)
            if not chunk:
                raise ConnectionError("closed")
            self.buf += chunk

    def recv(self):
        self._need(2)
        op, n = self.buf[0] & 0x0F, self.buf[1] & 0x7F
        off = 2
        if n == 126:
            self._need(4)
            n, off = int.from_bytes(self.buf[2:4], "big"), 4
        self._need(off + n)
        payload, self.buf = self.buf[off:off + n], self.buf[off + n:]
        if op == server.OP_CLOSE:
            return ("close", int.from_bytes(payload[:2], "big"))
        return json.loads(payload)

    def close(self):
        self.sock.close()


class LiveServerTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        with open(os.path.join(self.tmp.name, "index.html"), "w") as f:
            f.write("<h1>remote</h1>")
        self.messages = []
        self.authed = []
        self.peers = []
        self.srv = server.RemoteServer(
            self.tmp.name,
            lambda: TOKEN,
            ["127.0.0.1"],
            0,
            on_message=lambda cid, m: self.messages.append((cid, m)),
            on_authed=lambda cid: self.authed.append(cid),
            on_clients_changed=lambda peers: self.peers.append(list(peers)),
        )
        self.srv.start()
        self.port = self.srv.bound_port

    def tearDown(self):
        self.srv.stop()
        self.tmp.cleanup()

    def wait_for(self, cond, timeout=2.0):
        end = time.time() + timeout
        while time.time() < end:
            if cond():
                return True
            time.sleep(0.01)
        return False

    def test_http_index(self):
        s = socket.create_connection(("127.0.0.1", self.port))
        s.sendall(b"GET / HTTP/1.1\r\nHost: x\r\n\r\n")
        data = b""
        while True:
            chunk = s.recv(4096)
            if not chunk:
                break
            data += chunk
        s.close()
        self.assertIn(b"200 OK", data)
        self.assertIn(b"text/html", data)
        self.assertIn(b"<h1>remote</h1>", data)

    def test_bad_token_closed_4401(self):
        c = WsClient(self.port)
        c.send({"type": "auth", "token": "wrong"})
        self.assertEqual(c.recv(), ("close", server.CLOSE_UNAUTHORIZED))
        c.close()
        self.assertEqual(self.authed, [])

    def test_message_before_auth_rejected(self):
        c = WsClient(self.port)
        c.send({"type": "action", "action": "good"})
        self.assertEqual(c.recv(), ("close", server.CLOSE_UNAUTHORIZED))
        c.close()
        self.assertEqual(self.messages, [])

    def test_auth_then_messages_and_broadcast(self):
        c = WsClient(self.port)
        c.send({"type": "auth", "token": TOKEN})
        self.assertEqual(c.recv(), {"type": "hello"})
        self.assertTrue(self.wait_for(lambda: self.authed))
        self.assertEqual(self.peers[-1], ["127.0.0.1"])
        c.send({"type": "ping"})
        self.assertEqual(c.recv(), {"type": "pong"})
        c.send({"type": "action", "action": "good"})
        self.assertTrue(self.wait_for(lambda: self.messages))
        self.assertEqual(self.messages[0][1]["action"], "good")
        self.srv.broadcast({"type": "state", "screen": "review"})
        self.assertEqual(c.recv()["screen"], "review")
        self.srv.send(self.authed[0], {"type": "decks", "decks": []})
        self.assertEqual(c.recv()["type"], "decks")
        c.close()
        self.assertTrue(self.wait_for(lambda: self.peers[-1] == []))

    def test_bind_conflict_raises(self):
        other = server.RemoteServer(self.tmp.name, lambda: TOKEN, ["127.0.0.1"], self.port)
        with self.assertRaises(OSError):
            other.start()

    def test_stop_releases_port(self):
        self.srv.stop()
        again = server.RemoteServer(self.tmp.name, lambda: TOKEN, ["127.0.0.1"], self.port)
        again.start()
        again.stop()


if __name__ == "__main__":
    unittest.main()
