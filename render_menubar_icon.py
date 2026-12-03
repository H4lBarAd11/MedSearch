# Copyright 2026 Riccardo Nevoso
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.
"""Draws the menu bar glyph (menubar_icon.png).
A template image: solid black on transparent, because macOS tints it."""
from __future__ import annotations

import math
from pathlib import Path

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parent
TARGET = 36                 # 18 pt at 2x
SS = 8
W = TARGET * SS
BLACK = (0, 0, 0, 255)


def u(v):                   # the drawing is laid out on 36
    return v * SS


def stroke(d, pts, width, round_caps=True):
    d.line([(round(x), round(y)) for x, y in pts], fill=BLACK, width=width, joint="curve")
    if round_caps:
        for x, y in (pts[0], pts[-1]):
            d.ellipse([x - width / 2, y - width / 2, x + width / 2, y + width / 2], fill=BLACK)


def draw() -> Image.Image:
    img = Image.new("RGBA", (W, W), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    line_w = max(1, int(u(2.0)))
    thin_w = max(1, int(u(1.6)))

    spine_top, spine_bot = (u(18), u(10.5)), (u(18), u(26.5))
    for side in (-1, 1):
        outer = u(18 + side * 12)
        stroke(d, [spine_top, (outer, u(9))], line_w)
        stroke(d, [spine_bot, (outer, u(25))], line_w)
        stroke(d, [(outer, u(9)), (outer, u(25))], line_w)
    stroke(d, [spine_top, spine_bot], line_w)

    for y in (u(15), u(19)):
        stroke(d, [(u(9.5), y), (u(15), y)], thin_w)

    cx, cy, r = u(24), u(18), u(5)
    ring = [(cx + r * math.cos(a), cy + r * math.sin(a))
            for a in (i / 90 * 2 * math.pi for i in range(91))]
    # Clear the page lines behind the lens.
    d.ellipse([cx - r - line_w, cy - r - line_w, cx + r + line_w, cy + r + line_w],
              fill=(0, 0, 0, 0))
    stroke(d, ring, line_w, round_caps=False)
    a = math.pi / 4
    stroke(d, [(cx + r * math.cos(a), cy + r * math.sin(a)), (u(31), u(25))],
           max(1, int(u(2.4))))
    return img.resize((TARGET, TARGET), Image.LANCZOS)


if __name__ == "__main__":
    out = ROOT / "menubar_icon.png"
    draw().save(out)
    print(f"✓ {out.name} ({TARGET}px template: black on transparent)")
