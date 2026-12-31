"""Draws the logo: logo.ico for the two programs and ams2tel/web/logo.svg for the pages.

Only needed to change the logo:  pip install pillow, then  python tools/make_logo.py
Everything is measured on a 64 x 64 grid.
"""
from pathlib import Path

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parent.parent
TILE, LINE, TRACE = "#0b4a6f", "#ffffff", "#6fd3ff"
SCREEN = (10, 14, 54, 42)
POINTS = [(17, 35), (27, 23), (36, 32), (47, 21)]
SIZES = [16, 20, 24, 32, 40, 48, 64, 128, 256]


def draw(size):
    """One icon, drawn 16 times too large and shrunk so the edges are smooth."""
    small = size < 32                      # too few pixels for the round points
    k = size * 16 / 64
    image = Image.new("RGBA", (size * 16, size * 16))
    d = ImageDraw.Draw(image)

    def box(x0, y0, x1, y1, radius, colour):
        d.rounded_rectangle((x0 * k, y0 * k, x1 * k - 1, y1 * k - 1), radius * k, fill=colour)

    def dot(x, y, r, colour):
        d.ellipse(((x - r) * k, (y - r) * k, (x + r) * k, (y + r) * k), fill=colour)

    box(0, 0, 64, 64, 14, TILE)
    x0, y0, x1, y1 = SCREEN
    box(x0 - 2, y0 - 2, x1 + 2, y1 + 2, 6, LINE)
    box(x0 + 2, y0 + 2, x1 - 2, y1 - 2, 2, TILE)
    box(28, 44, 36, 50, 0, LINE)
    box(20, 48, 44, 52, 2, LINE)
    width = 5 if small else 3.5
    d.line([(x * k, y * k) for x, y in POINTS], fill=TRACE, width=round(width * k))
    for x, y in POINTS:
        dot(x, y, width / 2 if small else 3.6, TRACE)
    return image.resize((size, size), Image.LANCZOS)


def svg():
    x0, y0, x1, y1 = SCREEN
    path = " ".join(f"{x},{y}" for x, y in POINTS)
    dots = "".join(f'<circle cx="{x}" cy="{y}" r="3.6"/>' for x, y in POINTS)
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64"><rect width="64" height="64" rx="14" fill="{TILE}"/>'
            f'<rect x="{x0}" y="{y0}" width="{x1 - x0}" height="{y1 - y0}" rx="4" fill="none" stroke="{LINE}" stroke-width="4"/>'
            f'<path d="M28 44h8v4h6a2 2 0 0 1 0 4H22a2 2 0 0 1 0-4h6z" fill="{LINE}"/>'
            f'<polyline points="{path}" fill="none" stroke="{TRACE}" stroke-width="3.5" stroke-linejoin="round"/>'
            f'<g fill="{TRACE}">{dots}</g></svg>\n')


if __name__ == "__main__":
    images = [draw(size) for size in SIZES]
    images[-1].save(ROOT / "logo.ico", sizes=[(s, s) for s in SIZES], append_images=images[:-1])
    (ROOT / "ams2tel/web/logo.svg").write_text(svg(), "utf-8", newline="\n")
