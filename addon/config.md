**port** (default `61335`): the port the remote is served on. It never changes between sessions, so a bookmarked or home-screen link keeps working. Change it only if something else already uses it.

**https_port** (default `61336`): the HTTPS port used when you turn on HTTPS from the pairing window (via `tailscale serve`). It is kept separate so it never replaces anything else you serve on 443 or 8443.

**autostart** (default `true`): start the remote server as soon as your profile opens. Your phone reconnects by itself, with no QR scan needed after the first pairing.

**listen_on_lan** (default `false`): also accept connections from your local Wi-Fi network, not just Tailscale. Turn this on if you don't use Tailscale. Connections still need the pairing token, but on public Wi-Fi you should leave this off.

**desktop_feedback** (default `true`): show a small tooltip on the desktop (for example "Good") when the phone answers a card.

**keep_desktop_awake** (default `true`): stop the computer's display from sleeping while a phone is connected.

**send_card_preview** (default `false`): send a short plain-text preview of the current card's question to the phone, so you can check you're on the right card without looking at the screen.

Restart Anki after changing these settings.
