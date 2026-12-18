"""Exhibit renderer: content JSON -> zoned 16:9 HTML pages (strategy-exhibit-reporting system).

Every element is absolutely placed inside one named zone and carries data-el / data-kind /
data-role so research/validate_layout.py can measure it. Charts are inline SVG whose marks,
labels and plot rect are individually measurable. Text never sits inside a plot rect:
value labels live in dedicated bands (right band for horizontal bars and line end-labels,
top data-label band for vertical bars).
"""
import html, itertools, math

E = lambda s: html.escape(str(s), quote=True)
PX = 96  # px per inch
PT = 96 / 72
W, H = 1280, 720
ML = 0.6 * PX
CW = 12.133 * PX
COL, GUT = 0.7823 * PX, 0.25 * PX
Z = {  # zone: (top_in, bottom_in)
    "Z1": (0.60, 1.35), "Z2": (1.46, 1.76), "Z3": (1.93, 5.83),
    "Z4": (6.00, 6.30), "Z5": (6.42, 6.77), "Z6": (6.90, 7.25)}
NAVY, NAVY2, BLUE, CER, CYAN = "#051C2C", "#0A2A43", "#2251FF", "#00A9F4", "#00E0FF"
POS, POS_T, NEG, BODY, MUTED, MUTED_P, CTX, RULE, PANEL = ("#00A88F", "#006F5F", "#E0002A", "#1A1A1A",
                                                         "#6B7280", "#5F6672", "#858C96", "#D9DDE2", "#F4F6F8")
FONT = '"Helvetica Neue", Helvetica, Arial, sans-serif'


def span(a, b):
    """x and width (px) of columns a..b (1-based, inclusive)."""
    n = b - a + 1
    return ML + (a - 1) * (COL + GUT), n * COL + (n - 1) * GUT


class Ids:
    def __init__(self, prefix):
        self.p, self.n = prefix, 0

    def __call__(self, tag=""):
        self.n += 1
        return f"{self.p}-{tag}{self.n}"


def fmt(v, f="0.0"):
    if v is None:
        return "–"
    d = len(f.split(".")[1]) if "." in f else 0
    s = f"{abs(v):,.{d}f}"
    return ("−" if v < 0 else "") + s


# ------------------------------------------------------------------ text blocks
def tdiv(ids, role, text, x, y, w, h, pt, weight=400, color=BODY, lh=1.25, extra="", kind="text"):
    return (f'<div data-el="{ids(role[:3])}" data-kind="{kind}" data-role="{role}" style="position:absolute;left:{x:.1f}px;top:{y:.1f}px;'
            f'width:{w:.1f}px;height:{h:.1f}px;font-size:{pt * PT:.2f}px;font-weight:{weight};line-height:{lh};color:{color};overflow:hidden;{extra}">{text}</div>')


def zone(name, inner, x=ML, w=CW):
    t, b = Z[name]
    return f'<div data-zone="{name}" style="position:absolute;left:{x:.1f}px;top:{t * PX:.1f}px;width:{w:.1f}px;height:{(b - t) * PX:.1f}px">{inner}</div>'


def zh(name):
    t, b = Z[name]
    return (b - t) * PX


LOGO = ('<svg width="27" height="24" viewBox="88 70 719 635" xmlns="http://www.w3.org/2000/svg" style="position:absolute;left:0;top:4.8px">'
        + "".join(f'<polygon data-el="{{p}}-m{i}" data-kind="mark" points="{pts}" fill="{c}"/>' for i, (pts, c) in enumerate([
            ("456,70 270,378 450,265", "#7BAEBF"), ("456,70 630,378 450,265", "#AEE0F5"), ("270,378 630,378 450,265", "#557886"),
            ("270,378 88,705 273,603", "#1B2D48"), ("270,378 447,705 273,603", "#243D63"), ("88,705 447,705 273,603", "#161E2B"),
            ("630,378 447,705 632,603", "#1F6AA5"), ("630,378 807,705 632,603", "#2E88CC"), ("447,705 807,705 632,603", "#134366"),
            ("270,378 630,378 456,488", "#E8F5FB"), ("270,378 447,705 456,488", "#6B7B7D"), ("630,378 447,705 456,488", "#B8CDD2")]))
        + "</svg>")


def footer(ids, pid, report_title, section, page_no):
    h = zh("Z6")
    mark = LOGO.replace("{p}", pid)
    # wordmark: 12px / lh 1.2 => 14.4px box; centre on mark centre (4.8 + 12 = 16.8) -> top 9.6
    inner = mark + (f'<div data-el="{pid}-wm" data-kind="text" data-role="footer" style="position:absolute;left:33px;top:9.6px;'
                    f'height:14.4px;font-size:12px;line-height:1.2;font-weight:700;letter-spacing:.12em;color:{NAVY}">PRISM</div>')
    inner += tdiv(ids, "footer", E(report_title), 130, 11, 520, 13.4, 8, color=MUTED)
    inner += tdiv(ids, "footer", E(section), 670, 11, 300, 13.4, 8, color=MUTED)
    inner += tdiv(ids, "footer", str(page_no), CW - 60, 11, 60, 13.4, 8, color=MUTED, extra="text-align:right")
    return zone("Z6", inner)


def title_band(ids, page):
    out, y = "", 3
    title = page["title"]
    if page.get("exhibit_number"):
        out += tdiv(ids, "label", f"Exhibit {page['exhibit_number']}", 0, 0, 300, 17, 10, color=BLUE)
        y = 19
    pt = 20 if len(title) <= 78 else 16
    out += tdiv(ids, "title", E(title), 0, y, CW, zh("Z1") - y, pt, weight=500, color=NAVY, lh=1.2)
    return zone("Z1", out)


def kicker_band(ids, page):
    return zone("Z2", tdiv(ids, "kicker", E(page.get("kicker", "")), 0, 2, CW, 22, 12, color=NAVY2, lh=1.3)) if page.get("kicker") else ""


def source_band(ids, page):
    notes = page.get("footnotes", [])
    sup = "¹²³⁴⁵⁶⁷⁸⁹"
    txt = "".join(f"{sup[i]}{E(n)} " for i, n in enumerate(notes))
    lines = []
    if txt:
        lines.append(txt)
    lines.append(E(page.get("source", "")))
    out = ""
    for i, l in enumerate(lines[-2:]):
        out += tdiv(ids, "footnote" if (len(lines) == 2 and i == 0) else "source", l, 0, i * 15, CW, 14, 8, color=MUTED, extra="white-space:nowrap;text-overflow:clip")
    return zone("Z5", out)


# ------------------------------------------------------------------ charts (SVG inside Z3)
def nice(lo, hi, n=4):
    if lo == hi:
        hi = lo + 1
    span_ = hi - lo
    raw = span_ / n
    mag = 10 ** math.floor(math.log10(raw))
    step = next(m * mag for m in (1, 2, 2.5, 5, 10) if m * mag >= raw)
    a, b = math.floor(lo / step) * step, math.ceil(hi / step) * step
    ticks, v = [], a
    while v <= b + 1e-9:
        ticks.append(round(v, 10)); v += step
    return a, b, ticks


def svg_text(ids, role, x, y, s, pt=9, anchor="start", color=MUTED, weight=400):
    return (f'<text data-el="{ids(role[:3])}" data-kind="text" data-role="{role}" x="{x:.1f}" y="{y:.1f}" font-size="{pt * PT:.2f}" '
            f'font-weight="{weight}" fill="{color}" text-anchor="{anchor}" dominant-baseline="middle">{E(s)}</text>')


def chart_frame(ids, ex, x, y, w, h):
    """Returns HTML for a chart frame (subtitle band + SVG) positioned in Z3 coords."""
    sub = ex.get("subtitle", {})
    head = tdiv(ids, "caption", f'<span style="font-weight:500">{E(sub.get("metric", ""))}</span><span style="font-weight:300">, {E(sub.get("unit", ""))}</span>',
                x, y, w, 20, 11, color=BODY, lh=1.3)
    gy = y + 0.30 * PX
    gh = h - 0.30 * PX
    t = ex["type"]
    body = {"bar-horizontal": bar_h, "bar-vertical": bar_v, "line": line, "grouped-bar-horizontal": grouped_h}[t](ids, ex, w, gh)
    return head + f'<svg width="{w:.1f}" height="{gh:.1f}" style="position:absolute;left:{x:.1f}px;top:{gy:.1f}px;overflow:visible">{body}</svg>'


def bar_h(ids, ex, w, h):
    cats, vals = ex["categories"], ex["series"][0]["values"]
    f = ex.get("value_format", "0.0")
    hl = set(ex.get("highlight", []) if isinstance(ex.get("highlight"), list) else [ex.get("highlight")])
    lab_w = ex.get("label_width", 230)
    val_w = 90
    px0, px1 = lab_w + 8, w - val_w - 8
    top, bot = 4, h - 4
    n = len(cats)
    rowh = (bot - top) / n
    bh = min(26, rowh * 0.6)
    lo, hi = min(0, min(vals)), max(0, max(vals))
    sx = lambda v: px0 + (v - lo) / ((hi - lo) or 1) * (px1 - px0)
    out = f'<rect data-el="{ids("plot")}" data-kind="plot" x="{px0}" y="{top}" width="{px1 - px0:.1f}" height="{bot - top:.1f}" fill="none"/>'
    if lo < 0:
        out += f'<line x1="{sx(0):.1f}" x2="{sx(0):.1f}" y1="{top}" y2="{bot}" stroke="{NAVY}" stroke-width="1"/>'
    for i, (c, v) in enumerate(zip(cats, vals)):
        cy = top + rowh * (i + 0.5)
        story = (not hl - {None}) or c in hl
        col = (NEG if v < 0 else (BLUE if (hl - {None}) and story else NAVY)) if (story or v < 0) else CTX
        x0, x1 = sorted((sx(0), sx(v)))
        out += f'<rect data-el="{ids("bar")}" data-kind="mark" x="{x0:.1f}" y="{cy - bh / 2:.1f}" width="{max(1, x1 - x0):.1f}" height="{bh:.1f}" fill="{col}"/>'
        out += svg_text(ids, "label", lab_w, cy, c, 9.5, "end", BODY if story else MUTED)
        out += svg_text(ids, "data-label", w - 4, cy, fmt(v, f) + ex.get("suffix", ""), 9.5, "end", BLUE if (hl - {None}) and story else BODY, 500 if story else 400)
    return out


def grouped_h(ids, ex, w, h):
    cats = ex["categories"]
    s0, s1 = ex["series"][0], ex["series"][1]
    f = ex.get("value_format", "0.0")
    lab_w, val_w = ex.get("label_width", 260), 150
    px0, px1 = lab_w + 8, w - val_w - 8
    top, bot = 4, h - 4
    n = len(cats)
    rowh = (bot - top) / n
    bh = min(12, rowh * 0.32)
    hi = max(max(s0["values"]), max(s1["values"]))
    sx = lambda v: px0 + v / hi * (px1 - px0)
    out = f'<rect data-el="{ids("plot")}" data-kind="plot" x="{px0}" y="{top}" width="{px1 - px0:.1f}" height="{bot - top:.1f}" fill="none"/>'
    for i, c in enumerate(cats):
        cy = top + rowh * (i + 0.5)
        for j, (s, col) in enumerate(((s0, CTX), (s1, BLUE))):
            yy = cy - bh - 1 if j == 0 else cy + 1
            out += f'<rect data-el="{ids("bar")}" data-kind="mark" x="{px0}" y="{yy:.1f}" width="{max(1, sx(s["values"][i]) - px0):.1f}" height="{bh:.1f}" fill="{col}"/>'
        out += svg_text(ids, "label", lab_w, cy, c, 9.5, "end", BODY)
        out += svg_text(ids, "data-label", w - 80, cy, fmt(s0["values"][i], f), 9.5, "end", MUTED)
        out += svg_text(ids, "data-label", w - 4, cy, fmt(s1["values"][i], f), 9.5, "end", BLUE, 500)
    return out


def bar_v(ids, ex, w, h):
    cats, vals = ex["categories"], ex["series"][0]["values"]
    f = ex.get("value_format", "0.0")
    yb, dl, xb = 0.55 * PX, 0.20 * PX, 0.30 * PX
    px0, px1 = yb, w - 8
    py0, py1 = dl + 6, h - xb
    lo, hi, ticks = nice(min(0, min(vals)), max(0, max(vals)))
    sy = lambda v: py1 - (v - lo) / ((hi - lo) or 1) * (py1 - py0)
    out = ""
    for t in ticks:
        out += f'<line x1="{px0}" x2="{px1}" y1="{sy(t):.1f}" y2="{sy(t):.1f}" stroke="{RULE}" stroke-width="0.67"/>'
        out += svg_text(ids, "axis", px0 - 8, sy(t), fmt(t, "0" if float(t).is_integer() else "0.0"), 9, "end")
    out += f'<line x1="{px0}" x2="{px1}" y1="{sy(0):.1f}" y2="{sy(0):.1f}" stroke="{NAVY}" stroke-width="1"/>'
    out += f'<rect data-el="{ids("plot")}" data-kind="plot" x="{px0}" y="{py0:.1f}" width="{px1 - px0:.1f}" height="{py1 - py0:.1f}" fill="none"/>'
    n = len(cats)
    slot = (px1 - px0) / n
    bw = slot * 0.6
    hl = ex.get("highlight")
    for i, (c, v) in enumerate(zip(cats, vals)):
        cx = px0 + slot * (i + 0.5)
        story = hl is None or c == hl
        col = (BLUE if hl and story else NAVY) if story else CTX
        y0, y1 = sorted((sy(0), sy(v)))
        out += f'<rect data-el="{ids("bar")}" data-kind="mark" x="{cx - bw / 2:.1f}" y="{y0:.1f}" width="{bw:.1f}" height="{max(1, y1 - y0):.1f}" fill="{col}"/>'
        out += svg_text(ids, "data-label", cx, dl / 2, fmt(v, f), 9, "middle", BLUE if hl and story else BODY, 500 if story and hl else 400)
        if n <= 16 or i % 2 == 0 or i == n - 1:
            out += svg_text(ids, "axis", cx, h - xb / 2, c, 9, "middle")
    return out


def line(ids, ex, w, h):
    cats = ex["categories"]
    series = ex["series"]
    f = ex.get("value_format", "0.0")
    yb, xb, rb = 0.55 * PX, 0.30 * PX, 1.7 * PX
    px0, px1 = yb, w - rb
    py0, py1 = 10, h - xb
    allv = [v for s in series for v in s["values"] if v is not None]
    lo, hi, ticks = nice(min(allv + ([0] if ex.get("zero", True) else [])), max(allv))
    sy = lambda v: py1 - (v - lo) / ((hi - lo) or 1) * (py1 - py0)
    n = len(cats)
    sx = lambda i: px0 + (i / (n - 1) if n > 1 else 0) * (px1 - px0)
    out = ""
    for t in ticks:
        out += f'<line x1="{px0}" x2="{px1}" y1="{sy(t):.1f}" y2="{sy(t):.1f}" stroke="{RULE}" stroke-width="0.67"/>'
        out += svg_text(ids, "axis", px0 - 8, sy(t), fmt(t, "0" if float(t).is_integer() else "0.0"), 9, "end")
    if lo < 0 < hi:
        out += f'<line x1="{px0}" x2="{px1}" y1="{sy(0):.1f}" y2="{sy(0):.1f}" stroke="{NAVY}" stroke-width="1"/>'
    out += f'<rect data-el="{ids("plot")}" data-kind="plot" x="{px0}" y="{py0}" width="{px1 - px0:.1f}" height="{py1 - py0:.1f}" fill="none"/>'
    lw = max(len(str(c)) for c in cats) * 9 * PT * 0.56 + 16   # estimated label width + gap
    step = max(1, math.ceil(n / 8), math.ceil(lw / ((px1 - px0) / max(1, n - 1))) + (1 if n > 1 else 0))
    for i, c in enumerate(cats):
        if i % step == 0 or i == n - 1:
            if i != n - 1 and n - 1 - i < step:  # keep last label clear of its neighbour
                continue
            out += svg_text(ids, "axis", sx(i), h - xb / 2, c, 9, "middle" if 0 < i < n - 1 else ("start" if i == 0 else "end"))
    ends = []
    for k, s in enumerate(series):
        col = s.get("color") or ([BLUE, CTX, NAVY][k] if len(series) > 1 else BLUE)
        pts = [(sx(i), sy(v)) for i, v in enumerate(s["values"]) if v is not None]
        d = " ".join(f"{'M' if j == 0 else 'L'}{x:.1f},{y:.1f}" for j, (x, y) in enumerate(pts))
        out += f'<path d="{d}" fill="none" stroke="{col}" stroke-width="{2.67 if k == 0 else 1.67}" stroke-linejoin="round"/>'
        lx, ly = pts[-1]
        out += f'<circle data-el="{ids("dot")}" data-kind="mark" cx="{lx:.1f}" cy="{ly:.1f}" r="4" fill="{col}"/>'
        last = [v for v in s["values"] if v is not None][-1]
        ends.append([ly, f"{s['name']}: {fmt(last, f)}{ex.get('suffix', '')}", col])
    ends.sort()
    for i in range(1, len(ends)):
        if ends[i][0] - ends[i - 1][0] < 18:
            ends[i][0] = ends[i - 1][0] + 18
    for ly, txt, col in ends:
        out += svg_text(ids, "data-label", px1 + 14, ly, txt, 9.5, "start", NAVY if col in (CTX,) else col if col != CTX else BODY, 500)
    return out


# ------------------------------------------------------------------ archetypes
def a1_cover(ids, page, rep):
    x, w = span(1, 10)
    inner = f'<div data-el="{ids("rule")}" data-kind="rule" style="position:absolute;left:0;top:30px;width:{w:.1f}px;height:1px;background:{NAVY}"></div>'
    inner += tdiv(ids, "label", E(page.get("eyebrow", "PRISM India Research")), 0, 48, w, 18, 10, color=BLUE)
    inner += tdiv(ids, "title", E(page["title"]), 0, 76, w, 130, 32, weight=300, color=NAVY, lh=1.1)
    inner += tdiv(ids, "kicker", E(page.get("subtitle", "")), 0, 220, w * 0.85, 64, 12, color=NAVY2, lh=1.35)
    inner += tdiv(ids, "body", E(page.get("byline", "")), 0, 300, w, 20, 10, color=MUTED)
    return zone("Z3", inner)


def a2_summary(ids, page, rep):
    inner = (f'<div style="position:absolute;left:0;top:0;width:{CW:.1f}px;height:{0.9 * PX:.1f}px;background:{PANEL}">'
             + tdiv(ids, "body", E(page["answer"]), 14, 12, CW - 28, 0.9 * PX - 24, 14, weight=500, color=NAVY, lh=1.3) + '</div>')
    rows = page["points"]
    y0 = 0.9 * PX + 16
    rh = (zh("Z3") - y0) / len(rows)
    lx, lw = span(1, 4)
    sx_, sw = span(5, 12)
    for i, (lead, sup) in enumerate(rows):
        y = y0 + i * rh
        if i:
            inner += f'<div data-el="{ids("rule")}" data-kind="rule" style="position:absolute;left:0;top:{y - 4:.1f}px;width:{CW:.1f}px;height:1px;background:{RULE}"></div>'
        inner += tdiv(ids, "body", E(lead), 0, y + 4, lw, rh - 12, 11, weight=700, color=NAVY, lh=1.3)
        inner += tdiv(ids, "body", E(sup), sx_ - ML, y + 4, sw, rh - 12, 11, color=BODY, lh=1.3)
    return zone("Z3", inner)


def a4_exhibit(ids, page, rep):
    return zone("Z3", chart_frame(ids, page["exhibit"], 0, 0, CW, zh("Z3")))


def a5_exhibit_commentary(ids, page, rep):
    cx, cw_ = span(1, 8)
    px_, pw = span(9, 12)
    inner = chart_frame(ids, page["exhibit"], 0, 0, cw_, zh("Z3"))
    pnl = ""
    y = 14
    for k, c in enumerate(page.get("commentary", [])):
        hgt = 19.07 * (math.ceil(len(c) / 40) + 0.5)
        pnl += tdiv(ids, "body", E(c), 14, y, pw - 28, hgt, 11, weight=500 if k == 0 else 400, color=NAVY if k == 0 else BODY, lh=1.3)
        y += hgt + 12
    inner += f'<div style="position:absolute;left:{px_ - ML:.1f}px;top:0;width:{pw:.1f}px;height:{zh("Z3"):.1f}px;background:{PANEL}">{pnl}</div>'
    return zone("Z3", inner)


def a7_twin(ids, page, rep):
    x1, w1 = span(1, 6)
    x2, w2 = span(7, 12)
    return zone("Z3", chart_frame(ids, page["exhibits"][0], 0, 0, w1, zh("Z3")) + chart_frame(ids, page["exhibits"][1], x2 - ML, 0, w2, zh("Z3")))


def a8_kpi(ids, page, rep):
    kpis = page["kpis"]
    n = len(kpis)
    cols = 12 // n
    inner = ""
    th = 1.12 * PX
    for i, k in enumerate(kpis):
        x, w = span(1 + i * cols, (i + 1) * cols)
        x -= ML
        inner += tdiv(ids, "number", E(k["value"]), x, 6, w, 42, 28, weight=300, color=BLUE if i == 0 else NAVY, lh=1.1)
        inner += tdiv(ids, "caption", E(k["unit"]), x, 52, w, 16, 9, color=MUTED)
        inner += tdiv(ids, "body", E(k["meaning"]), x, 72, w, 20, 10, color=BODY, lh=1.3)
    inner += f'<div data-el="{ids("rule")}" data-kind="rule" style="position:absolute;left:0;top:{th - 10:.1f}px;width:{CW:.1f}px;height:1px;background:{RULE}"></div>'
    if page.get("exhibit"):
        inner += chart_frame(ids, page["exhibit"], 0, th + 6, CW, zh("Z3") - th - 6)
    return zone("Z3", inner)


def a13_table(ids, page, rep):
    t = page["table"]
    cols, rows = t["columns"], t["rows"]
    widths = t.get("widths") or [CW / len(cols)] * len(cols)
    tot = sum(widths)
    widths = [w_ * CW / tot for w_ in widths]
    align = t.get("align") or ["left"] + ["right"] * (len(cols) - 1)
    rh = min(28, (zh("Z3") - 44) / max(1, len(rows)))
    pt = 10 if rh >= 24 else 9
    inner, x = "", 0
    for j, c in enumerate(cols):
        inner += tdiv(ids, "label", E(c), x + 4, 0, widths[j] - 8, 32, 9, weight=500, color=NAVY, lh=1.2, extra=f"text-align:{align[j]};display:flex;align-items:flex-end;justify-content:{'flex-end' if align[j] == 'right' else 'flex-start'}")
        x += widths[j]
    inner += f'<div data-el="{ids("rule")}" data-kind="rule" style="position:absolute;left:0;top:36px;width:{CW:.1f}px;height:1px;background:{NAVY}"></div>'
    for i, r in enumerate(rows):
        y = 40 + i * rh
        x = 0
        hl = t.get("highlight_rows") and i in t["highlight_rows"]
        for j, v in enumerate(r):
            inner += tdiv(ids, "body" if pt >= 10 else "label", E(v), x + 4, y + 3, widths[j] - 8, rh - 6, pt, weight=500 if hl else 400,
                          color=BLUE if (hl and j == 0) else BODY, lh=1.2, extra=f"text-align:{align[j]};white-space:nowrap;text-overflow:ellipsis")
            x += widths[j]
        if i < len(rows) - 1:
            inner += f'<div data-el="{ids("rule")}" data-kind="rule" style="position:absolute;left:0;top:{y + rh - 0.5:.1f}px;width:{CW:.1f}px;height:0.5px;background:{RULE}"></div>'
    return zone("Z3", inner)


def a14_sources(ids, page, rep):
    items = page["items"]
    half = math.ceil(len(items) / 2)
    inner = ""
    for c, chunk in enumerate((items[:half], items[half:])):
        x, w = span(1 if c == 0 else 7, 6 if c == 0 else 12)
        y = 0
        for it in chunk:
            hgt = 15.6 * math.ceil(max(1, len(it)) / 92) + 2
            inner += tdiv(ids, "body", E(it), x - ML, y, w, hgt, 10, color=BODY, lh=1.25)
            y += hgt + 8
    return zone("Z3", inner)


ARCH = {"A1": a1_cover, "A2": a2_summary, "A4": a4_exhibit, "A5": a5_exhibit_commentary, "A7": a7_twin,
        "A8": a8_kpi, "A13": a13_table, "A14": a14_sources}


def render_page(page, rep, page_no):
    pid = f"{rep['slug']}-p{page_no}"
    ids = Ids(pid)
    parts = []
    if page["archetype"] != "A1":
        parts += [title_band(ids, page), kicker_band(ids, page)]
    parts.append(ARCH[page["archetype"]](ids, page, rep))
    if page.get("legend"):
        lg = ""
        x = 0
        for name, col in page["legend"]:
            lg += f'<div data-el="{ids("lgm")}" data-kind="mark" style="position:absolute;left:{x}px;top:10px;width:14px;height:8px;background:{col}"></div>'
            lg += tdiv(ids, "legend", E(name), x + 20, 6, 240, 16, 9, color=BODY)
            x += 280
        parts.append(zone("Z4", lg))
    if page.get("source"):
        parts.append(source_band(ids, page))
    parts.append(footer(ids, pid, rep["short_title"], page.get("section", ""), page_no))
    return f'<div class="page" id="{pid}">{"".join(parts)}</div>'


PAGE_CSS = f"""
.page{{position:relative;width:{W}px;height:{H}px;background:#FFFFFF;font-family:{FONT};
  font-variant-numeric:tabular-nums lining-nums;color:{BODY};overflow:hidden;break-after:page;box-sizing:border-box}}
.page *{{box-sizing:border-box}}
.page sup{{font-size:.75em;line-height:0}}
"""


def render_report(rep):
    pages = "".join(render_page(p, rep, i + 1) for i, p in enumerate(rep["pages"]))
    return pages


def standalone(rep):
    body = render_report(rep)
    return (f'<!doctype html><html><head><meta charset="utf-8"><title>{E(rep["title"])}</title>'
            f'<style>@page{{size:13.333in 7.5in;margin:0}} body{{margin:0;background:#FFFFFF}} .page{{margin:0 0 24px 0}}{PAGE_CSS}</style>'
            f'</head><body>{body}</body></html>')
