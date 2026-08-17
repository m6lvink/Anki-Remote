import json
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "addon"))

import tailscale  # noqa: E402

STATUS = {
    "BackendState": "Running",
    "Self": {
        "DNSName": "desktop-abc.tail1234.ts.net.",
        "TailscaleIPs": ["fd7a:115c:a1e0::1", "100.100.119.65"],
    },
}

SERVE = {
    "TCP": {"443": {"HTTPS": True}, "61336": {"HTTPS": True}},
    "Web": {
        "desktop-abc.tail1234.ts.net:443": {"Handlers": {"/": {"Proxy": "http://127.0.0.1:11471"}}},
        "desktop-abc.tail1234.ts.net:61336": {"Handlers": {"/": {"Proxy": "http://127.0.0.1:61335"}}},
    },
}


class ParseStatusTests(unittest.TestCase):
    def test_picks_ipv4_and_strips_dns_dot(self):
        info = tailscale.parse_status(json.dumps(STATUS))
        self.assertEqual(info.ip, "100.100.119.65")
        self.assertEqual(info.dns_name, "desktop-abc.tail1234.ts.net")
        self.assertTrue(info.running)

    def test_stopped_backend_not_running(self):
        info = tailscale.parse_status(json.dumps(dict(STATUS, BackendState="Stopped")))
        self.assertFalse(info.running)

    def test_garbage_and_missing_ip(self):
        self.assertIsNone(tailscale.parse_status("not json"))
        self.assertIsNone(tailscale.parse_status(json.dumps({"Self": {"TailscaleIPs": []}})))

    def test_missing_cli_returns_none(self):
        self.assertIsNone(tailscale.get_info(cli=os.path.join("no", "such", "tailscale.exe")))


class PeerNameTests(unittest.TestCase):
    def test_maps_peer_ips_to_hostnames(self):
        data = dict(STATUS, Peer={"k1": {"HostName": "iphone-13", "TailscaleIPs": ["100.91.187.24"]}})
        names = tailscale.peer_names(json.dumps(data))
        self.assertEqual(names["100.91.187.24"], "iphone-13")
        self.assertEqual(names["100.100.119.65"], "desktop-abc")
        self.assertEqual(tailscale.peer_names("nope"), {})


class ServeTests(unittest.TestCase):
    def test_detects_our_proxy_only(self):
        text = json.dumps(SERVE)
        self.assertTrue(tailscale.serve_is_ours(text, 61336, 61335))
        self.assertFalse(tailscale.serve_is_ours(text, 443, 61335))
        self.assertFalse(tailscale.serve_is_ours(text, 8443, 61335))
        self.assertFalse(tailscale.serve_is_ours("{}", 61336, 61335))
        self.assertFalse(tailscale.serve_is_ours("", 61336, 61335))

    def test_command_text(self):
        self.assertEqual(
            tailscale.serve_command(61336, 61335),
            "tailscale serve --bg --yes --https=61336 http://127.0.0.1:61335",
        )


class LanIpTests(unittest.TestCase):
    def test_returns_dotted_quad(self):
        self.assertRegex(tailscale.lan_ip(), r"^\d+\.\d+\.\d+\.\d+$")


if __name__ == "__main__":
    unittest.main()
