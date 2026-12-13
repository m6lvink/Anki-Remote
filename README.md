# Anki Remote

Review your Anki cards from your phone while desktop Anki does the work. Built for people who use [Tailscale](https://tailscale.com), and it works on a normal home network too.

Use it in bed, on a treadmill, or anywhere away from the keyboard. The phone shows your deck, the card counts and the next interval on each answer button, and it follows whatever screen Anki is on.

**Guide:** setup and every setting, with screenshots, at <https://m6lvink.github.io/Anki-Remote/>.

A modern rewrite inspired by [AnkiMote](https://github.com/TheDabblingDuck/ankimote).

## Why another remote?

AnkiMote stopped working for Tailscale users and hasn't been updated since 2020:

| | AnkiMote | Anki Remote |
|---|---|---|
| Address | LAN IP only (via a lookup to 8.8.8.8) | Tailscale 100.x address, or LAN if you opt in |
| Link | New port and QR code every session | Fixed link: scan once, add to home screen |
| Server | Starts only when you open the menu | Starts with your profile and reconnects by itself |
| Security | Anyone on the network can control Anki | Pairing token required; tailnet only by default |
| HTTPS | No | One click via `tailscale serve` |
| Phone UI | jQuery + Bootstrap, alerts on disconnect | Small vanilla app, offline banner, auto-reconnect |
| Analytics | Google Analytics on every answer | None |
| Custom commands | Runs arbitrary Python from config | Fixed set of safe actions plus add-on hooks |

## Features

- **Pair once.** The QR code holds a stable link with a secret token. Bookmark it or add it to your home screen and you never scan again.
- **Follows Anki.** Start reviewing on the desktop and the phone switches to the review screen. Go back to the deck list and it shows your decks with due counts.
- **Your buttons.** Show all four answer buttons with their intervals (`<1m`, `6m`, `1d`, `4d`), or only the ones you use, like **Again + Good** for language decks. Or switch to swipe mode and map each swipe yourself.
- **Card tools.** Sync, undo, flags, mark, bury, suspend, replay audio, scroll, reveal hints, and the AMBOSS controls from AnkiMote.
- **Made for phones.** Thumb-zone layout, true-black dark mode (light and auto too), haptics on Android and iOS 18+, keep-screen-on, landscape layout, and a guard against double taps right after flipping.
- **Desktop niceties.** Toolbar badge (`Remote ✓` when a phone is connected), a small "Good" tooltip on the desktop when you answer from the phone, and the display stays awake while a phone is connected.

## Install

- **AnkiWeb:** **Tools › Add-ons › Get Add-ons…** and paste the code from the add-on's AnkiWeb page.
- **From a file:** download `anki_remote.ankiaddon` from the [Releases](https://github.com/m6lvink/Anki-Remote/releases) page (or build it, see [Development](#development)), then **Tools › Add-ons › Install from file…**.

Restart Anki afterwards.

Requires Anki 25.02 or newer (tested on 26.9.5).

## Pair your phone

1. Make sure Tailscale is running on the computer and on the phone, both signed in to the same tailnet.
2. In Anki, open **Tools › Anki Remote…** (or `Ctrl+Shift+R`, or click **Remote** in the toolbar).
3. Scan the QR code with your phone's camera and open the link.
4. Add it to your home screen:
   - **iPhone/iPad (Safari):** Share › Add to Home Screen.
   - **Android (Chrome):** ⋮ › Add to Home screen (or Install app).

That's it. Next time, open the home-screen icon. It connects as soon as Anki is open.

### HTTPS (optional, recommended)

Plain `http://100.x.y.z` works for everything except a few browser features: keeping the phone screen on, the full home-screen app experience, and offline caching. To turn those on:

1. In the [Tailscale admin console](https://login.tailscale.com/admin/dns), enable **MagicDNS** and **HTTPS Certificates**.
2. In Anki's **Anki Remote** window, click **Turn on HTTPS**, then scan the new QR code.

This runs `tailscale serve --bg --yes --https=61336 http://127.0.0.1:61335`. It uses its own port, so nothing else you serve on 443 or 8443 is touched. The link becomes `https://<your-computer>.<tailnet>.ts.net:61336/`.

### Without Tailscale

Set `listen_on_lan` to `true` in the add-on config (**Tools › Add-ons › Anki Remote › Config**) and restart Anki. The pairing token is still required, but leave this off on public Wi-Fi.

## Settings

Desktop (add-on config):

| Key | Default | What it does |
|---|---|---|
| `port` | `61335` | Port for the phone link. Fixed so saved links keep working. |
| `https_port` | `61336` | Port used when HTTPS is on. |
| `autostart` | `true` | Start with your profile. |
| `listen_on_lan` | `false` | Also accept connections from the local network. |
| `desktop_feedback` | `true` | Show a tooltip on the desktop when the phone answers. |
| `keep_desktop_awake` | `true` | Keep the display awake while a phone is connected. |
| `send_card_preview` | `false` | Show a short text preview of the question on the phone. |

Phone (**⋯ › Settings**, saved on each device):

- **Answer buttons:** which of Again, Hard, Good and Easy to show. **Just Again and Good** is one tap.
- **How to answer:** swipe (the default) or tap buttons. In swipe mode, **Change what each swipe does** remaps tap, long press and each direction.
- **Vibrate on tap**, **Keep screen on** (needs HTTPS), **Prevent double taps**, **Theme**, and **Forget this computer**.

Hiding a button only changes the phone. Anki still schedules each card exactly as you grade it. The [guide](https://m6lvink.github.io/Anki-Remote/#customize) walks through each setting.

To unpair every phone, click **Reset pairing** in the desktop window. This makes a new link.

### For other add-on authors

The phone's **Hook 1-3** actions call `anki.hooks.runHook("AnkiRemote.hook1")` (and `hook2`, `hook3`), so your add-on can react to them.

## Troubleshooting

- **The phone says "Looking for Anki…".** Check that Anki is open and that Tailscale shows *Connected* on both devices. The desktop window shows the address it's serving on.
- **"Tailscale isn't running" in the desktop window.** Start Tailscale. The add-on checks every 30 seconds and switches over by itself.
- **"Couldn't start the remote on port 61335".** Another program (or a second Anki window) is using the port. Change `port` in the config.
- **"This link has expired".** Someone clicked *Reset pairing*. Scan the new QR code.
- **HTTPS won't turn on.** Enable HTTPS Certificates in the Tailscale admin console. The error in the desktop window says what Tailscale reported.

## Development

```powershell
python -m unittest discover tests      # server, Tailscale, bridge (no Anki needed)
node --test tests/gestures.test.js     # phone gesture logic
python scripts/dev_server.py           # phone UI against a fake Anki, prints a link
python scripts/build.py                # -> dist/anki_remote.ankiaddon
```

The guide site is plain HTML in `docs/` (GitHub Pages: deploy from branch `main`, folder `/docs`). AnkiWeb upload values are in `ankiweb/listing.md`.

To work on the add-on inside Anki, copy (or link) the `addon` folder to `addons21/anki_remote` in your [Anki add-ons folder](https://addon-docs.ankiweb.net/addon-folders.html) and restart Anki.

Layout:

```
addon/
  __init__.py   lifecycle, toolbar, menu, hooks
  server.py     HTTP + WebSocket server (stdlib asyncio)
  bridge.py     Anki state and actions
  tailscale.py  address discovery and tailscale serve
  pairing.py    QR pairing window
  keepawake.py  keep the desktop display on
  web/          phone client (no build step)
  vendor/segno  QR encoder (BSD-3)
```

## License

MIT. See [LICENSE](LICENSE). Scrolling and hint behavior is adapted from AnkiMote (MIT, © 2020 TheDabblingDuck).
