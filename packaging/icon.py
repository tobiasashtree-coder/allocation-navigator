"""Erzeugt das Programmsymbol: vier Umfelder als Kreisviertel mit Kompassnadel."""

from pathlib import Path

from PIL import Image, ImageDraw

SIZE = 1024
COLORS = ("#257de0", "#f47230", "#f2a600", "#00b894")  # oben rechts, im Uhrzeigersinn

image = Image.new("RGBA", (SIZE, SIZE), (0, 0, 0, 0))
draw = ImageDraw.Draw(image)
for i, color in enumerate(COLORS):
    draw.pieslice((40, 40, SIZE - 40, SIZE - 40), -90 + 90 * i, 90 * i, fill=color)
c, gap = SIZE // 2, 14
draw.rectangle((c - gap, 0, c + gap, SIZE), fill=(0, 0, 0, 0))
draw.rectangle((0, c - gap, SIZE, c + gap), fill=(0, 0, 0, 0))
draw.ellipse((c - 250, c - 250, c + 250, c + 250), fill="#ffffff")
draw.polygon([(c + 165, c - 165), (c + 62, c + 62), (c - 62, c - 62)], fill="#1f2937")
draw.polygon([(c - 165, c + 165), (c + 62, c + 62), (c - 62, c - 62)], fill="#9ca3af")
image.resize((256, 256), Image.LANCZOS).save(
    Path(__file__).with_name("navigator.ico"),
    sizes=[(s, s) for s in (16, 24, 32, 48, 64, 128, 256)],
)
