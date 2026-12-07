"""Draw the program icon (installer/app.ico) once; the .ico file is kept in git.

    python installer/make_icon.py        (needs Pillow, a developer-only tool)
"""
from pathlib import Path

from PIL import Image, ImageDraw

SIZE = 256
img = Image.new("RGBA", (SIZE, SIZE), (0, 0, 0, 0))
d = ImageDraw.Draw(img)
d.rounded_rectangle((8, 8, SIZE - 8, SIZE - 8), radius=48, fill="#1757ac")
# three bars of a cost comparison: one up (red), one down (blue), one level (white)
d.rounded_rectangle((52, 120, 92, 200), radius=8, fill="#ffffff")
d.rounded_rectangle((108, 60, 148, 200), radius=8, fill="#ec4647")
d.rounded_rectangle((164, 150, 204, 200), radius=8, fill="#7fb6f5")
img.save(Path(__file__).with_name("app.ico"), sizes=[(16, 16), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
print("written installer/app.ico")
