"""Generate original SVG cover art for the demo books:  python scripts/make_covers.py

One 400x600 cover per book in demo_data.RESOURCES, written to app/static/covers/.
The artwork is drawn from simple geometric motifs chosen by genre (circuits for
computing, waves for electronics, gears for mechanics, ...). It is generated, not
copied from any publisher, and is deterministic: the same title always gives the
same cover.
"""
import math
import os
import random
import sys
from xml.sax.saxutils import escape

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from demo_data import GENRES, RESOURCES, cover_slug  # noqa: E402

OUT = os.path.join(ROOT, "app", "static", "covers")
W, H = 400, 600
GENRE_HUE = {name: hue for name, _bn, hue in GENRES}
GOLD = "#f6c667"
LATIN = "Georgia, 'Times New Roman', 'Noto Serif', serif"
BENGALI = "'Noto Serif Bengali', 'Nirmala UI', 'Kalpurush', 'Shonar Bangla', Vrinda, FreeSerif, serif"


# ---------------------------------------------------------------- text layout
def _is_mark(ch):
    return "া" <= ch <= "্" or ch in "ঁংঃ়‌‍"


def text_width(text, size):
    total = 0.0
    for ch in text:
        if _is_mark(ch):
            total += 0.12
        elif "ঀ" <= ch <= "৿":
            total += 0.62
        elif ch == " ":
            total += 0.28
        elif ch.isupper():
            total += 0.68
        else:
            total += 0.54
    return total * size


def wrap(text, size, max_w):
    lines, cur = [], ""
    for word in text.split():
        trial = (cur + " " + word).strip()
        if cur and text_width(trial, size) > max_w:
            lines.append(cur)
            cur = word
        else:
            cur = trial
    if cur:
        lines.append(cur)
    return lines


def fit_title(text, max_w, sizes, max_lines):
    for size in sizes:
        lines = wrap(text, size, max_w)
        if len(lines) <= max_lines and all(text_width(l, size) <= max_w for l in lines):
            return size, lines
    size = sizes[-1]
    return size, wrap(text, size, max_w)[:max_lines]


# --------------------------------------------------------------------- motifs
def m_circuit(r, c, acc):
    out, grid = [], 20
    for _ in range(15):
        x, y = 60 + grid * r.randrange(0, 15), 80 + grid * r.randrange(0, 12)
        pts = [(x, y)]
        horiz = r.random() < 0.5
        for _ in range(r.randrange(3, 6)):
            step = grid * r.randrange(1, 5) * r.choice((-1, 1))
            x, y = (x + step, y) if horiz else (x, y + step)
            x, y = max(48, min(372, x)), max(76, min(330, y))
            pts.append((x, y))
            if r.random() < 0.25:
                d = grid * r.randrange(1, 3)
                x, y = x + d, y + d * r.choice((-1, 1))
                x, y = max(48, min(372, x)), max(76, min(330, y))
                pts.append((x, y))
            horiz = not horiz
        d = "M" + " L".join("%d %d" % p for p in pts)
        out.append('<path d="%s" fill="none" stroke="%s" stroke-width="2" opacity=".55" stroke-linejoin="round"/>' % (d, acc))
        out.append('<circle cx="%d" cy="%d" r="5" fill="%s"/><circle cx="%d" cy="%d" r="2.5" fill="%s" opacity=".7"/>'
                   % (pts[-1][0], pts[-1][1], acc, pts[0][0], pts[0][1], "#fff"))
    for row in range(5):
        bits = "".join(r.choice("01") for _ in range(22))
        out.append('<text x="52" y="%d" font-family="monospace" font-size="11" fill="#fff" opacity=".14" letter-spacing="3">%s</text>'
                   % (108 + row * 52, bits))
    return "".join(out)


def m_blocks(r, c, acc):
    out, y = [], 92
    for i in range(6):
        w = r.randrange(130, 290)
        x = 200 - w / 2 + r.randrange(-14, 15)
        fill = acc if i % 2 == 0 else "#ffffff"
        out.append('<rect x="%.0f" y="%d" width="%d" height="30" rx="6" fill="%s" opacity="%s"/>' % (x, y, w, fill, ".85" if i % 2 == 0 else ".22"))
        out.append('<rect x="%.0f" y="%d" width="%d" height="30" rx="6" fill="none" stroke="#fff" stroke-opacity=".3"/>' % (x, y, w))
        for k in range(r.randrange(1, 4)):
            out.append('<circle cx="%.0f" cy="%d" r="3.5" fill="#fff" opacity=".7"/>' % (x + 16 + k * 14, y + 15))
        y += 42
    out.append('<path d="M70 330 l-22 -16 22 -16 M330 330 l22 -16 -22 -16 M222 292 l-44 44" fill="none" stroke="%s" stroke-width="5" stroke-linecap="round" stroke-linejoin="round" opacity=".9"/>' % acc)
    return "".join(out)


def m_network(r, c, acc):
    pts = []
    while len(pts) < 12:
        p = (r.randrange(60, 350), r.randrange(84, 320))
        if all((p[0] - q[0]) ** 2 + (p[1] - q[1]) ** 2 > 52 ** 2 for q in pts):
            pts.append(p)
    out, seen = [], set()
    for i, p in enumerate(pts):
        near = sorted(range(len(pts)), key=lambda j: (pts[j][0] - p[0]) ** 2 + (pts[j][1] - p[1]) ** 2)[1:3]
        for j in near:
            key = tuple(sorted((i, j)))
            if key not in seen:
                seen.add(key)
                out.append('<line x1="%d" y1="%d" x2="%d" y2="%d" stroke="%s" stroke-width="1.8" opacity=".5"/>' % (p[0], p[1], pts[j][0], pts[j][1], acc))
    for i, p in enumerate(pts):
        big = i % 4 == 0
        out.append('<circle cx="%d" cy="%d" r="%d" fill="%s" opacity=".18"/>' % (p[0], p[1], 18 if big else 11, acc))
        out.append('<circle cx="%d" cy="%d" r="%d" fill="%s"/>' % (p[0], p[1], 8 if big else 5, acc if big else "#fff"))
    return "".join(out)


def m_neural(r, c, acc):
    layers = [r.randrange(3, 6) for _ in range(5)]
    xs = [70 + i * 65 for i in range(5)]
    nodes = []
    for x, n in zip(xs, layers):
        gap = 220 / (n + 1)
        nodes.append([(x, 96 + gap * (k + 1)) for k in range(n)])
    out = ['<circle cx="200" cy="205" r="130" fill="%s" opacity=".07"/>' % acc]
    for a, b in zip(nodes, nodes[1:]):
        for p in a:
            for q in b:
                out.append('<line x1="%.0f" y1="%.0f" x2="%.0f" y2="%.0f" stroke="#fff" stroke-width="1" opacity=".2"/>' % (p[0], p[1], q[0], q[1]))
    for layer in nodes:
        for p in layer:
            on = r.random() < 0.45
            out.append('<circle cx="%.0f" cy="%.0f" r="9" fill="%s" opacity="%s"/>' % (p[0], p[1], acc if on else "#fff", "1" if on else ".35"))
    return "".join(out)


def m_waves(r, c, acc):
    out = []
    for i in range(5):
        amp, freq, ph = r.randrange(14, 46), r.uniform(1.2, 3.2), r.uniform(0, 6.28)
        y0 = 110 + i * 46
        pts = " ".join("%.1f,%.1f" % (48 + t * 3.2, y0 + amp * math.sin(t / 100 * freq * 6.283 + ph)) for t in range(0, 101))
        out.append('<polyline points="%s" fill="none" stroke="%s" stroke-width="%s" opacity="%s" stroke-linejoin="round"/>'
                   % (pts, acc if i % 2 == 0 else "#fff", 3 if i % 2 == 0 else 1.6, ".9" if i % 2 == 0 else ".4"))
    sq = "M48 318"
    x = 48
    for k in range(10):
        sq += " L%d %d L%d %d" % (x, 304 if k % 2 == 0 else 330, x + 32, 304 if k % 2 == 0 else 330)
        x += 32
    out.append('<path d="%s" fill="none" stroke="%s" stroke-width="2" opacity=".6"/>' % (sq, acc))
    return "".join(out)


def gear_path(cx, cy, rad, teeth, rot):
    pts = []
    for i in range(teeth * 4):
        ang = rot + i * (math.pi * 2 / (teeth * 4))
        rr = rad if (i % 4) in (0, 1) else rad * 0.8
        pts.append("%.1f,%.1f" % (cx + rr * math.cos(ang), cy + rr * math.sin(ang)))
    return "M" + " L".join(pts) + "Z"


def m_gears(r, c, acc):
    out = []
    specs = [(150, 190, 82, 12, acc, ".9"), (280, 138, 52, 8, "#fff", ".35"), (290, 262, 62, 10, acc, ".5")]
    for cx, cy, rad, teeth, col, op in specs:
        out.append('<path d="%s" fill="%s" fill-opacity="%s" stroke="#fff" stroke-opacity=".45" stroke-width="1.5"/>' % (gear_path(cx, cy, rad, teeth, r.uniform(0, 1)), col, ".12" if col == "#fff" else ".22"))
        out.append('<circle cx="%d" cy="%d" r="%d" fill="none" stroke="%s" stroke-width="3" opacity="%s"/>' % (cx, cy, rad * 0.45, col, op))
        out.append('<circle cx="%d" cy="%d" r="%d" fill="%s" opacity="%s"/>' % (cx, cy, rad * 0.14, col, op))
    out.append('<path d="M48 330 L130 330 L90 296 Z M130 330 L210 330 L170 296 Z" fill="none" stroke="#fff" stroke-opacity=".35" stroke-width="2"/>')
    return "".join(out)


def m_orbits(r, c, acc):
    out = ['<g transform="translate(205 205)">']
    for i, (rx, ry, rot) in enumerate(((120, 46, 20), (120, 46, 80), (120, 46, 140), (60, 22, 50))):
        out.append('<ellipse rx="%d" ry="%d" transform="rotate(%d)" fill="none" stroke="%s" stroke-width="%s" opacity="%s"/>'
                   % (rx, ry, rot, acc if i < 3 else "#fff", 2 if i < 3 else 1.2, ".7" if i < 3 else ".4"))
        a = r.uniform(0, 6.28)
        px, py = rx * math.cos(a), ry * math.sin(a)
        rr = math.radians(rot)
        out.append('<circle cx="%.1f" cy="%.1f" r="6" fill="%s"/>' % (px * math.cos(rr) - py * math.sin(rr), px * math.sin(rr) + py * math.cos(rr), "#fff"))
    out.append('<circle r="20" fill="%s"/><circle r="34" fill="%s" opacity=".18"/></g>' % (acc, acc))
    out.append('<path d="M48 330 H360 M60 90 V330" stroke="#fff" stroke-opacity=".3" stroke-width="1.5"/>')
    return "".join(out)


def m_river(r, c, acc):
    out = ['<circle cx="255" cy="170" r="104" fill="%s" opacity=".12"/>' % acc,
           '<circle cx="255" cy="170" r="70" fill="%s" opacity=".95"/>' % acc]
    for i in range(7):
        a = i * math.pi / 3.5
        out.append('<line x1="%.0f" y1="%.0f" x2="%.0f" y2="%.0f" stroke="%s" stroke-width="3" stroke-linecap="round" opacity=".6"/>'
                   % (255 + 84 * math.cos(a), 170 + 84 * math.sin(a), 255 + 100 * math.cos(a), 170 + 100 * math.sin(a), acc))
    for i in range(5):
        y = 226 + i * 20
        amp = 6 + i
        d = "M40 %d " % y + " ".join("Q%d %d %d %d" % (40 + k * 40 + 20, y + (amp if k % 2 == 0 else -amp), 40 + (k + 1) * 40, y) for k in range(8))
        out.append('<path d="%s" fill="none" stroke="#fff" stroke-width="2" opacity="%.2f"/>' % (d, .55 - i * .07))
    for i in range(10):  # kaash reeds
        x = 56 + i * 32 + r.randrange(-6, 7)
        lean = r.randrange(-22, 23)
        top = 300 - r.randrange(40, 100)
        out.append('<path d="M%d 336 Q%d %d %d %d" fill="none" stroke="#fff" stroke-width="2" opacity=".7"/>' % (x, x + lean / 3, (336 + top) // 2, x + lean, top))
        out.append('<ellipse cx="%d" cy="%d" rx="6" ry="15" transform="rotate(%d %d %d)" fill="#fff" opacity=".85"/>' % (x + lean, top - 8, lean, x + lean, top - 8))
    return "".join(out)


def m_mortar(r, c, acc):
    out = ['<circle cx="200" cy="200" r="118" fill="none" stroke="%s" stroke-width="2" opacity=".5"/>' % acc,
           '<circle cx="200" cy="200" r="104" fill="none" stroke="#fff" stroke-width="1" opacity=".3" stroke-dasharray="3 6"/>',
           '<path d="M200 128 L300 172 L200 216 L100 172 Z" fill="%s"/>' % acc,
           '<path d="M140 200 V240 Q200 272 260 240 V200 L200 226 Z" fill="#fff" opacity=".35"/>',
           '<path d="M290 178 V250" stroke="%s" stroke-width="3"/><circle cx="290" cy="256" r="7" fill="%s"/>' % (acc, acc)]
    for i in range(4):
        out.append('<rect x="130" y="%d" width="%d" height="5" rx="2.5" fill="#fff" opacity=".28"/>' % (276 + i * 14, r.randrange(80, 140)))
    return "".join(out)


def m_bars(r, c, acc):
    out = []
    for i in range(5):
        out.append('<line x1="48" y1="%d" x2="360" y2="%d" stroke="#fff" stroke-opacity=".14"/>' % (110 + i * 50, 110 + i * 50))
    heights = [r.randrange(50, 200) for _ in range(8)]
    pts = []
    for i, h in enumerate(heights):
        x = 60 + i * 38
        out.append('<rect x="%d" y="%d" width="24" height="%d" rx="4" fill="%s" opacity="%s"/>' % (x, 310 - h, h, acc if i % 3 == 0 else "#fff", ".9" if i % 3 == 0 else ".3"))
        pts.append("%d,%d" % (x + 12, 290 - h * 0.8))
    out.append('<polyline points="%s" fill="none" stroke="#fff" stroke-width="2.5" opacity=".85"/>' % " ".join(pts))
    for p in pts:
        x, y = p.split(",")
        out.append('<circle cx="%s" cy="%s" r="4.5" fill="%s"/>' % (x, y, acc))
    return "".join(out)


MOTIFS = {
    "Computer Science": m_circuit, "Software Engineering": m_blocks, "Networks & Security": m_network,
    "AI & Data": m_neural, "Electrical & Electronics": m_waves, "Mechanical & Civil": m_gears,
    "Mathematics & Physics": m_orbits, "Bangla Literature": m_river, "Theses": m_mortar,
    "Journals & Reports": m_bars,
}


# ----------------------------------------------------------------- composition
def cover_svg(title, author, genre, title_bn):
    slug = cover_slug(title)
    r = random.Random(slug)
    hue = (GENRE_HUE[genre] + r.randrange(-12, 13)) % 360
    dark, mid = "hsl(%d,46%%,17%%)" % hue, "hsl(%d,50%%,31%%)" % ((hue + 10) % 360)
    acc = GOLD if r.random() < 0.7 else "hsl(%d,78%%,72%%)" % ((hue + 150) % 360)
    motif = MOTIFS[genre](r, hue, acc)

    parts = [
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 %d %d" width="%d" height="%d" role="img" aria-label="%s">' % (W, H, W, H, escape(title, {'"': "&quot;"})),
        '<defs><linearGradient id="bg" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="%s"/><stop offset="1" stop-color="%s"/></linearGradient>'
        '<linearGradient id="sp" x1="0" x2="1"><stop offset="0" stop-color="#000" stop-opacity=".35"/><stop offset="1" stop-color="#fff" stop-opacity=".08"/></linearGradient>'
        '<linearGradient id="fade" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#000" stop-opacity="0"/><stop offset="1" stop-color="#000" stop-opacity=".72"/></linearGradient></defs>' % (dark, mid),
        '<rect width="%d" height="%d" fill="url(#bg)"/>' % (W, H),
        motif,
        '<rect y="240" width="%d" height="%d" fill="url(#fade)"/>' % (W, H - 240),
        '<rect width="22" height="%d" fill="url(#sp)"/><rect x="22" width="2" height="%d" fill="#fff" opacity=".18"/>' % (H, H),
        '<text x="48" y="48" font-family="%s" font-size="12" letter-spacing="3.2" fill="%s" font-weight="700">%s</text>' % (LATIN, acc, escape(genre.upper())),
        '<rect x="48" y="58" width="36" height="3" rx="1.5" fill="%s"/>' % acc,
    ]
    y = 372
    if title_bn:
        size, lines = fit_title(title_bn, 316, (58, 50, 44, 38), 2)
        for line in lines:
            parts.append('<text x="48" y="%d" font-family="%s" font-size="%d" font-weight="700" fill="#fff">%s</text>' % (y + size * 0.8, BENGALI, size, escape(line)))
            y += size * 1.3
        parts.append('<text x="48" y="%d" font-family="%s" font-size="19" font-style="italic" fill="#fff" opacity=".85">%s</text>' % (y + 4, LATIN, escape(title)))
        y += 30
    else:
        size, lines = fit_title(title, 316, (40, 36, 32, 28, 25), 5)
        # keep title + author clear of the imprint line: start higher for long titles
        y = min(y, 536 - len(lines) * size * 1.17 - 56)
        for line in lines:
            parts.append('<text x="48" y="%d" font-family="%s" font-size="%d" font-weight="700" fill="#fff">%s</text>' % (y + size * 0.8, LATIN, size, escape(line)))
            y += size * 1.17
    parts.append('<rect x="48" y="%d" width="64" height="3" rx="1.5" fill="%s"/>' % (y + 12, acc))
    parts.append('<text x="48" y="%d" font-family="%s" font-size="17" fill="#fff" opacity=".92">%s</text>' % (y + 44, LATIN, escape(author if text_width(author, 17) < 316 else author[:34] + "…")))
    parts.append('<text x="48" y="574" font-family="%s" font-size="10.5" letter-spacing="2.4" fill="#fff" opacity=".5">PATHAGAR · RUET CENTRAL LIBRARY</text>' % LATIN)
    parts.append('<rect x="0.5" y="0.5" width="%d" height="%d" fill="none" stroke="#000" stroke-opacity=".35"/></svg>' % (W - 1, H - 1))
    return "".join(parts)


def main():
    os.makedirs(OUT, exist_ok=True)
    for old in os.listdir(OUT):
        if old.endswith(".svg"):
            os.remove(os.path.join(OUT, old))
    for t, a, _ty, _i, _y, _d, _k, _desc, _c, genre, title_bn in RESOURCES:
        with open(os.path.join(OUT, cover_slug(t) + ".svg"), "w", encoding="utf-8") as fh:
            fh.write(cover_svg(t, a, genre, title_bn))
    print("Wrote %d covers to %s" % (len(RESOURCES), OUT))


if __name__ == "__main__":
    main()
