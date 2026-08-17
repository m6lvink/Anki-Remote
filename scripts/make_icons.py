"""Render the app icons (needs Pillow; only run when the icon design changes)."""

import os

from PIL import Image, ImageDraw

OUT = os.path.join(os.path.dirname(__file__), "..", "addon", "web", "icons")
BG, CARD, RULE, MARGIN = "#000000", "#1b2230", "#3a5272", "#e0574c"


def card(size: int, inset: float) -> Image.Image:
    img = Image.new("RGB", (size, size), BG)
    d = ImageDraw.Draw(img)
    s = size / 100
    x0, y0, x1, y1 = (inset * s, (inset + 8) * s, (100 - inset) * s, (100 - inset - 8) * s)
    d.rounded_rectangle((x0, y0, x1, y1), radius=7 * s, fill=CARD)
    head = y0 + (y1 - y0) * 0.27
    d.rectangle((x0, head, x1, head + 2.6 * s), fill=MARGIN)
    y = head + 11 * s
    while y < y1 - 6 * s:
        d.rectangle((x0 + 6 * s, y, x1 - 6 * s, y + 1.6 * s), fill=RULE)
        y += 10 * s
    return img


def svg() -> str:
    lines = "".join(
        f'<rect x="20" y="{y}" width="60" height="1.6" fill="{RULE}"/>' for y in (51, 61, 71)
    )
    return (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100">'
        f'<rect width="100" height="100" rx="22" fill="{BG}"/>'
        f'<rect x="14" y="22" width="72" height="56" rx="7" fill="{CARD}"/>'
        f'<rect x="14" y="37" width="72" height="2.6" fill="{MARGIN}"/>{lines}</svg>\n'
    )


if __name__ == "__main__":
    os.makedirs(OUT, exist_ok=True)
    for size in (180, 192, 512):
        card(size, 14).save(os.path.join(OUT, f"icon-{size}.png"))
    card(512, 24).save(os.path.join(OUT, "icon-maskable-512.png"))  # stays inside the safe zone
    with open(os.path.join(OUT, "icon.svg"), "w", newline="\n") as f:
        f.write(svg())
    print("icons written to", os.path.abspath(OUT))
