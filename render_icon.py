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
"""Draws the app icons in app.css's colours; `ios` writes only the iOS set.
The body is 824 of 1024, the proportion macOS expects."""
from __future__ import annotations

import math
import re
import shutil
import subprocess
from pathlib import Path

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parent
CSS = ROOT / "static" / "css" / "app.css"

OUT = 1024
SS = 4
W = OUT * SS
BODY = 824 / 1024              # Apple's grid


def palette() -> dict:
    """The light theme's tokens from app.css — the interface's colours."""
    light = CSS.read_text(encoding="utf-8").split('\n:root[data-theme="dark"]')[0]
    hexes = {m.group(1): m.group(2) for m in
             re.finditer(r"--([a-z0-9-]+):\s*(#[0-9A-Fa-f]{6})", light)}
    return {k: tuple(int(v[i:i + 2], 16) for i in (1, 3, 5)) + (255,) for k, v in hexes.items()}


def q(p0, p1, p2, steps=60):
    return [((1 - t) ** 2 * p0[0] + 2 * (1 - t) * t * p1[0] + t ** 2 * p2[0],
             (1 - t) ** 2 * p0[1] + 2 * (1 - t) * t * p1[1] + t ** 2 * p2[1])
            for t in (i / steps for i in range(steps + 1))]


def stroke(d, pts, fill, width, round_caps=True):
    """PIL draws no round joins or caps on its own."""
    d.line([(round(x), round(y)) for x, y in pts], fill=fill, width=width, joint="curve")
    if round_caps:
        for x, y in (pts[0], pts[-1]):
            d.ellipse([x - width / 2, y - width / 2, x + width / 2, y + width / 2], fill=fill)


def draw(c: dict, tile: bool = True, full: bool = False, size: int = OUT) -> Image.Image:
    """`tile`: on the sage tile or alone; `full`: no margin, no rounded corners (iOS)."""
    img = Image.new("RGBA", (W, W), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    u = W / 1024
    m = (1 - BODY) / 2 * W

    # ── ground ──
    if tile and full:
        d.rectangle([0, 0, W, W], fill=c["accent"])
    elif tile:
        d.rounded_rectangle([m, m, W - m, W - m], radius=int(0.225 * BODY * W), fill=c["accent"])

    # Ivory would vanish on a light ground.
    ivory, caramel = (c["bg"] if tile else c["accent"]), c["yellow"]
    line_w, thin_w = int(30 * u), int(22 * u)

    # ── book ──
    spine_top, spine_bot = (512 * u, 322 * u), (512 * u, 726 * u)
    for side in (-1, 1):
        outer_x = 512 * u + side * 262 * u
        top = q(spine_top, (512 * u + side * 150 * u, 286 * u), (outer_x, 306 * u))
        bot = q(spine_bot, (512 * u + side * 150 * u, 690 * u), (outer_x, 700 * u))
        stroke(d, top, ivory, line_w)
        stroke(d, bot, ivory, line_w)
        stroke(d, [(outer_x, 306 * u), (outer_x, 700 * u)], ivory, line_w)
    stroke(d, [spine_top, spine_bot], ivory, line_w)

    for i, length in enumerate((120, 120, 84)):
        y = (404 + i * 70) * u
        stroke(d, [(330 * u, y), ((330 + length) * u, y)], ivory, thin_w)

    # ── magnifier ──
    cx, cy, r = 648 * u, 520 * u, 96 * u
    ring = [(cx + r * math.cos(a), cy + r * math.sin(a))
            for a in (i / 120 * 2 * math.pi for i in range(121))]
    # A sage disc keeps the page's lines out of the lens; without the tile it stays open.
    if tile:
        d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=c["accent"])
    stroke(d, ring, caramel, int(34 * u), round_caps=False)
    handle_w = int(44 * u)
    a = math.pi / 4
    stroke(d, [(cx + r * math.cos(a), cy + r * math.sin(a)), (802 * u, 674 * u)],
           caramel, handle_w)
    if full:
        img = img.crop((int(m), int(m), int(W - m), int(W - m)))
    return img.resize((size, size), Image.LANCZOS)


def icns(png: Path) -> Path:
    iconset = ROOT / "icon.iconset"
    shutil.rmtree(iconset, ignore_errors=True)
    iconset.mkdir()
    master = Image.open(png)
    for size in (16, 32, 64, 128, 256, 512, 1024):
        for name, px in ((f"icon_{size}x{size}.png", size),
                         (f"icon_{size // 2}x{size // 2}@2x.png", size)):
            if name.startswith("icon_8x8"):
                continue
            master.resize((px, px), Image.LANCZOS).save(iconset / name)
    out = ROOT / "icon.icns"
    subprocess.run(["iconutil", "-c", "icns", str(iconset), "-o", str(out)], check=True)
    shutil.rmtree(iconset, ignore_errors=True)
    return out


ICO_SIZES = (16, 20, 24, 32, 40, 48, 64, 96, 128, 256)


def ico(png: Path) -> Path:
    master = Image.open(png).convert("RGBA")
    sizes = [master.resize((px, px), Image.LANCZOS) for px in ICO_SIZES]
    out = ROOT / "icon.ico"
    sizes[-1].save(out, format="ICO", sizes=[(px, px) for px in ICO_SIZES],
                   append_images=sizes[:-1])
    return out


#: The sizes Briefcase's iOS template lists.
IOS_DIR = ROOT / "ios" / "icons"
IOS_ICON_SIZES = (20, 29, 40, 58, 60, 76, 80, 87, 120, 152, 167, 180, 1024)
IOS_SPLASH_SIZES = (640, 1280, 1920)
SHELL_RES = ROOT / "ios" / "src" / "medsearch" / "resources"


def ios(c: dict) -> Path:
    """Opaque icons, because iOS allows no alpha; transparent launch drawings."""
    IOS_DIR.mkdir(parents=True, exist_ok=True)
    tile = draw(c, full=True).convert("RGB")
    for px in IOS_ICON_SIZES:
        tile.resize((px, px), Image.LANCZOS).save(IOS_DIR / f"medsearch-{px}.png")
    # Transparent: the ground is a named colour (patch_xcode.py), light or dark.
    art = draw(c, tile=False, size=max(IOS_SPLASH_SIZES))
    for px in IOS_SPLASH_SIZES:
        art.resize((px, px), Image.LANCZOS).save(IOS_DIR / f"medsearch-{px}.png")
    # The app's own splash (shell.py): 320 points at 3x.
    SHELL_RES.mkdir(parents=True, exist_ok=True)
    art.resize((960, 960), Image.LANCZOS).save(SHELL_RES / "opening.png")
    return IOS_DIR


def main() -> None:
    import sys
    c = palette()
    if sys.argv[1:] == ["ios"]:
        out = ios(c)
        print(f"✓ {out.relative_to(ROOT)}: {len(IOS_ICON_SIZES)} icon sizes, "
              f"{len(IOS_SPLASH_SIZES)} launch-screen sizes")
        return
    art = draw(c)
    preview = ROOT / "icon_preview.png"
    art.save(preview)
    out = icns(preview)
    win = ico(preview)
    ios(c)
    print(f"✓ {out.name}, {win.name} and {preview.name} ({OUT}px, {int(BODY * OUT)}px body); "
          f"ios/icons/ too")


if __name__ == "__main__":
    main()
