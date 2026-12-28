"""Erzeugt das Programmsymbol: vier Umfelder als Kacheln mit der aktuellen Lage in der Mitte."""

from pathlib import Path

from PIL import Image, ImageDraw

SIZE = 1024
TILES = (("#f2a600", 0, 0), ("#f47230", 1, 0), ("#00b894", 0, 1), ("#257de0", 1, 1))

image = Image.new("RGBA", (SIZE, SIZE), (0, 0, 0, 0))
draw = ImageDraw.Draw(image)
edge, gap = 24, 56
tile = (SIZE - 2 * edge - gap) // 2
for color, x, y in TILES:
    left, top = edge + x * (tile + gap), edge + y * (tile + gap)
    draw.rounded_rectangle((left, top, left + tile, top + tile), 92, fill=color)
c = SIZE // 2
draw.ellipse((c - 175, c - 175, c + 175, c + 175), fill="#ffffff")
draw.ellipse((c - 118, c - 118, c + 118, c + 118), fill="#17324d")
image.resize((256, 256), Image.LANCZOS).save(
    Path(__file__).with_name("navigator.ico"),
    sizes=[(s, s) for s in (16, 24, 32, 48, 64, 128, 256)],
)
