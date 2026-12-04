"""Writes the brain and the head with a brain as custom SF symbols, from the web app's icons.

Needs skia-python. Run: python native/icons/symbols.py <Symbols.xcassets folder>
"""
import json, pathlib, re, sys
import skia

HTML = pathlib.Path(__file__).resolve().parents[2] / "templates" / "index.html"
BASELINE, CAPLINE = 1126.0, 1055.54
SCALE = 5.6  # symbol units per web-icon unit
WEIGHT = 1.3  # the web lines are lighter than the system symbols beside them
PAD = 6.0


def parse(d):
    """The SVG path commands the icons use: M L H V C Q A Z, absolute and relative."""
    path, x, y, sx, sy = skia.Path(), 0.0, 0.0, 0.0, 0.0
    tokens = re.findall(r"[MLHVCQAZmlhvcqaz]|-?(?:\d+\.?\d*|\.\d+)", d)
    i, cmd = 0, None
    def num():
        nonlocal i
        i += 1
        return float(tokens[i - 1])
    while i < len(tokens):
        if tokens[i].isalpha():
            cmd = tokens[i]; i += 1
        rel = cmd.islower()
        ox, oy = (x, y) if rel else (0.0, 0.0)
        c = cmd.upper()
        if c == "Z":
            path.close(); x, y = sx, sy; continue
        if c == "M":
            x, y = ox + num(), oy + num(); path.moveTo(x, y); sx, sy = x, y
            cmd = "l" if rel else "L"
        elif c == "L":
            x, y = ox + num(), oy + num(); path.lineTo(x, y)
        elif c == "H":
            x = ox + num(); path.lineTo(x, y)
        elif c == "V":
            y = oy + num(); path.lineTo(x, y)
        elif c == "C":
            p = [num() for _ in range(6)]
            path.cubicTo(ox + p[0], oy + p[1], ox + p[2], oy + p[3], ox + p[4], oy + p[5]); x, y = ox + p[4], oy + p[5]
        elif c == "Q":
            p = [num() for _ in range(4)]
            path.quadTo(ox + p[0], oy + p[1], ox + p[2], oy + p[3]); x, y = ox + p[2], oy + p[3]
        elif c == "A":
            rx, ry, rot, large, sweep, ex, ey = (num() for _ in range(7))
            x, y = ox + ex, oy + ey
            path.arcTo(rx, ry, rot, skia.Path.kLarge_ArcSize if large else skia.Path.kSmall_ArcSize,
                       skia.PathDirection.kCW if sweep else skia.PathDirection.kCCW, x, y)
    return path


def svg_of(path):
    out, it = [], skia.Path.Iter(path, False)
    f = lambda *pts: " ".join(f"{p.x():.2f} {p.y():.2f}" for p in pts)
    while True:
        verb, pts = it.next()
        if verb == skia.Path.kDone_Verb:
            return " ".join(out)
        if verb == skia.Path.kMove_Verb: out.append("M" + f(pts[0]))
        elif verb == skia.Path.kLine_Verb: out.append("L" + f(pts[1]))
        elif verb == skia.Path.kQuad_Verb: out.append("Q" + f(*pts[1:3]))
        elif verb == skia.Path.kCubic_Verb: out.append("C" + f(*pts[1:4]))
        elif verb == skia.Path.kConic_Verb:
            quads = skia.Path.ConvertConicToQuads(pts[0], pts[1], pts[2], it.conicWeight(), 2)
            for k in range(1, len(quads), 2):
                out.append("Q" + f(quads[k], quads[k + 1]))
        elif verb == skia.Path.kClose_Verb: out.append("Z")


def strokes(d, width, matrix=None):
    """Outlined at full symbol size: at the icon's 24 units the small brain inside the head loses its holes."""
    path = parse(d)
    if matrix is not None:
        path.transform(matrix)
        width *= matrix.getScaleX()
    path.transform(skia.Matrix.Scale(SCALE, SCALE))
    paint = skia.Paint(Style=skia.Paint.kStroke_Style, StrokeWidth=width * SCALE * WEIGHT,
                       StrokeCap=skia.Paint.kRound_Cap, StrokeJoin=skia.Paint.kRound_Join)
    out = skia.Path()
    paint.getFillPath(path, out)
    return out


def union(paths):
    b = skia.OpBuilder()
    for p in paths:
        b.add(p, skia.PathOp.kUnion_PathOp)
    # Merging leaves even-odd holes; a symbol fills by winding, which would fill the small brain's holes in.
    return skia.AsWinding(b.resolve())


def symbol(name, shape):
    shape = skia.Path(shape)
    r = shape.computeTightBounds()
    middle = (BASELINE + CAPLINE) / 2
    left = 1400 - r.width() / 2 - PAD
    shape.offset(left + PAD - r.left(), middle - (r.top() + r.bottom()) / 2)
    right = left + r.width() + 2 * PAD
    d = svg_of(shape)
    svg = f'''<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE svg PUBLIC "-//W3C//DTD SVG 1.1//EN" "http://www.w3.org/Graphics/SVG/1.1/DTD/svg11.dtd">
<svg version="1.1" xmlns="http://www.w3.org/2000/svg" width="3300" height="2200">
 <g id="Notes"><text id="template-version">Template v.3.0</text></g>
 <g id="Guides">
  <path id="Baseline-S" d="M263.3 696H3036.7"/><path id="Capline-S" d="M263.3 625.541H3036.7"/>
  <path id="Baseline-M" d="M263.3 {BASELINE}H3036.7"/><path id="Capline-M" d="M263.3 {CAPLINE}H3036.7"/>
  <path id="Baseline-L" d="M263.3 1556H3036.7"/><path id="Capline-L" d="M263.3 1485.54H3036.7"/>
  <path id="left-margin-Regular-M" d="M{left:.2f} 1030V1150"/><path id="right-margin-Regular-M" d="M{right:.2f} 1030V1150"/>
 </g>
 <g id="Symbols"><g id="Regular-M"><path d="{d}"/></g></g>
</svg>
'''
    folder = OUT / f"{name}.symbolset"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / f"{name}.svg").write_text(svg)
    (folder / "Contents.json").write_text(json.dumps(
        {"info": {"author": "xcode", "version": 1}, "symbols": [{"filename": f"{name}.svg", "idiom": "universal"}]}, indent=2) + "\n")


def web(name):
    return re.search(rf'<symbol id="i-{name}".*?</symbol>', HTML.read_text(), re.S).group(0)


OUT = pathlib.Path(sys.argv[1])
OUT.mkdir(parents=True, exist_ok=True)
(OUT / "Contents.json").write_text('{\n  "info" : {\n    "author" : "xcode",\n    "version" : 1\n  }\n}\n')

brain = web("brain")
width = float(re.search(r'stroke-width="([\d.]+)"', brain).group(1))
symbol("medsearch.brain", union([strokes(re.search(r' d="([^"]+)"', brain).group(1), width)]))

head = web("assistant")
outer, inner = re.findall(r' d="([^"]+)"', head)
hw, iw = (float(x) for x in re.findall(r'stroke-width="([\d.]+)"', head))
tx, ty, s = (float(x) for x in re.search(r'translate\(([\d.]+) ([\d.]+)\) scale\(([\d.]+)\)', head).groups())
m = skia.Matrix.Translate(tx, ty); m.preScale(s, s)
symbol("medsearch.assistant", union([strokes(outer, hw), strokes(inner, iw, m)]))
