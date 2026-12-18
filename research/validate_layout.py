#!/usr/bin/env python3
"""validate_layout.py - geometric QA gate for rendered HTML report pages.

Usage:  python3 validate_layout.py page1.html [page2.html ...] [--json report.json]
Exit 0 only if every page passes every assertion. Any failure exits 1.

Markup contract (enforced by the renderer, read here):
  .page                       one per page, fixed px size
  [data-zone="Z1".."Z6"]      zone rects (Z3 may hold [data-zone="Z3.*"] sub-slots)
  [data-el="<id>"]            every measurable element, with:
      data-kind = text | mark | plot | rule
      data-role = title | kicker | body | label | data-label | axis | legend |
                  source | footnote | footer | number | caption
  A mark is a data mark (bar, dot, line segment). A plot is the protected
  plot-area rect. Text = any element whose data-kind is text.
"""
import json, sys, itertools
from playwright.sync_api import sync_playwright

PX_PER_PT = 96 / 72
EDGE_PX = 0.25 * 96                       # 0.25in edge clearance
MIN_PT = {"body": 10, "kicker": 10, "title": 10, "number": 10, "caption": 9,
          "label": 9, "data-label": 9, "axis": 9, "legend": 9,
          "source": 8, "footnote": 8, "footer": 8}
LARGE_PT = 18                             # >=18pt (or >=14pt bold) is "large text"

JS = r"""
() => {
  const parseRGB = s => { const m = s.match(/[\d.]+/g); return m ? m.map(Number) : [255,255,255,1]; };
  const bgOf = el => {
    for (let n = el; n; n = n.parentElement) {
      const c = parseRGB(getComputedStyle(n).backgroundColor);
      if (c.length < 4 || c[3] > 0) return c.slice(0,3);
    }
    return [255,255,255];
  };
  const box = el => { const r = el.getBoundingClientRect(); return [r.left, r.top, r.right, r.bottom]; };
  return [...document.querySelectorAll('.page')].map((pg, i) => {
    const o = box(pg);
    const rel = b => [b[0]-o[0], b[1]-o[1], b[2]-o[0], b[3]-o[1]];
    const zones = {};
    pg.querySelectorAll('[data-zone]').forEach(z => zones[z.dataset.zone] = rel(box(z)));
    const els = [...pg.querySelectorAll('[data-el]')].map(el => {
      const cs = getComputedStyle(el);
      const zEl = el.closest('[data-zone]');
      let b = rel(box(el));
      if (el.dataset.kind === 'text') {             // measure the ink, not the box
        const rg = document.createRange(); rg.selectNodeContents(el);
        const rr = rg.getBoundingClientRect();
        if (rr.width > 0) b = rel([rr.left, rr.top, rr.right, rr.bottom]);
      }
      return { id: el.dataset.el, kind: el.dataset.kind, role: el.dataset.role || '',
               zone: zEl ? zEl.dataset.zone : null, bbox: b,
               text: (el.innerText || '').slice(0, 60),
               px: parseFloat(cs.fontSize), weight: parseInt(cs.fontWeight) || 400,
               color: parseRGB(cs.color).slice(0,3), bg: bgOf(el),
               overflow: el.scrollWidth > el.clientWidth + 1 || el.scrollHeight > el.clientHeight + 1,
               opacity: parseFloat(cs.opacity), shadow: cs.boxShadow !== 'none' || cs.textShadow !== 'none',
               gradient: /gradient/.test(cs.backgroundImage) };
    });
    return { page: i + 1, size: [o[2]-o[0], o[3]-o[1]], zones, els };
  });
}
"""

def lum(rgb):
    c = [x / 255 for x in rgb]
    c = [x / 12.92 if x <= 0.03928 else ((x + 0.055) / 1.055) ** 2.4 for x in c]
    return 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2]

def contrast(a, b):
    la, lb = lum(a), lum(b)
    return (max(la, lb) + 0.05) / (min(la, lb) + 0.05)

def inter(a, b):
    w = min(a[2], b[2]) - max(a[0], b[0]); h = min(a[3], b[3]) - max(a[1], b[1])
    return w * h if w > 0 and h > 0 else 0.0

def inside(a, b, tol=0.5):
    return a[0] >= b[0]-tol and a[1] >= b[1]-tol and a[2] <= b[2]+tol and a[3] <= b[3]+tol

def fmt(b): return "(%.1f,%.1f,%.1f,%.1f)" % tuple(b)

def check(page):
    errs, W, H = [], *page["size"]
    els, zones = page["els"], page["zones"]
    texts = [e for e in els if e["kind"] == "text"]
    plots = [e for e in els if e["kind"] == "plot"]
    # 1-2 pairwise: text/text and text/mark and text/rule must not intersect
    for a, b in itertools.combinations([e for e in els if e["kind"] in ("text", "mark", "rule")], 2):
        if "text" not in (a["kind"], b["kind"]): continue
        ar = inter(a["bbox"], b["bbox"])
        if ar > 0:
            errs.append(f"OVERLAP {a['id']}{fmt(a['bbox'])} x {b['id']}{fmt(b['bbox'])} area={ar:.1f}px2 text='{a['text'] or b['text']}'")
    # 3 + 7: no text and no legend/annotation box may touch a plot rect
    for t in texts:
        for p in plots:
            if inter(t["bbox"], p["bbox"]) > 0:
                errs.append(f"TEXT_ON_PLOT {t['id']} [{t['role']}] {fmt(t['bbox'])} intersects plot {p['id']} {fmt(p['bbox'])}")
    # 4 zone containment
    for e in els:
        z = e["zone"]
        if z is None or z not in zones:
            errs.append(f"NO_ZONE {e['id']} is not inside any declared zone"); continue
        if not inside(e["bbox"], zones[z]):
            errs.append(f"OUT_OF_ZONE {e['id']} {fmt(e['bbox'])} exceeds {z} {fmt(zones[z])}")
    # zones themselves must be disjoint (sub-slots of the same parent are checked too)
    for (za, ra), (zb, rb) in itertools.combinations(zones.items(), 2):
        if za.split('.')[0] == zb.split('.')[0] and ('.' not in za or '.' not in zb):
            continue  # parent vs its own child slot
        if inter(ra, rb) > 0:
            errs.append(f"ZONE_COLLISION {za}{fmt(ra)} x {zb}{fmt(rb)}")
    # 5 font size + contrast + forbidden effects + overflow
    for t in texts:
        pt = t["px"] / PX_PER_PT
        need = MIN_PT.get(t["role"], 9)
        if pt + 0.01 < need:
            errs.append(f"FONT_TOO_SMALL {t['id']} [{t['role']}] {pt:.1f}pt < {need}pt")
        large = pt >= LARGE_PT or (pt >= 14 and t["weight"] >= 700)
        cr = contrast(t["color"], t["bg"]); req = 3.0 if large else 4.5
        if cr + 1e-9 < req:
            errs.append(f"CONTRAST {t['id']} {cr:.2f}:1 < {req}:1 text='{t['text']}'")
        if t["overflow"]:
            errs.append(f"CLIPPED_OR_OVERFLOW {t['id']} content exceeds its box text='{t['text']}'")
    for e in els:
        if e["opacity"] < 1: errs.append(f"TRANSPARENCY {e['id']} opacity={e['opacity']}")
        if e["shadow"]: errs.append(f"SHADOW {e['id']}")
        if e["gradient"]: errs.append(f"GRADIENT {e['id']}")
    # 6 edge clearance
    for e in els:
        b = e["bbox"]
        if b[0] < EDGE_PX or b[1] < EDGE_PX or W - b[2] < EDGE_PX or H - b[3] < EDGE_PX:
            errs.append(f"EDGE {e['id']} {fmt(b)} within 0.25in of page edge")
    # 7 legend / annotation zones vs plot
    for e in els:
        if e["role"] in ("legend",) or (e["zone"] or "").endswith("annotation"):
            for p in plots:
                if inter(e["bbox"], p["bbox"]) > 0:
                    errs.append(f"LEGEND_ON_PLOT {e['id']} x {p['id']}")
    return errs

def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    out = sys.argv[sys.argv.index("--json") + 1] if "--json" in sys.argv else None
    if out in args: args.remove(out)
    report, failed = [], False
    with sync_playwright() as pw:
        br = pw.chromium.launch()
        pg = br.new_page(viewport={"width": 1400, "height": 900})
        for f in args:
            pg.goto("file://" + __import__("os").path.abspath(f)); pg.wait_for_load_state("networkidle")
            for page in pg.evaluate(JS):
                errs = check(page)
                failed |= bool(errs)
                print(f"{f} p{page['page']}: {'PASS' if not errs else 'FAIL'}  ({len(page['els'])} elements measured)")
                for e in errs: print("   -", e)
                report.append({"file": f, "page": page["page"], "pass": not errs, "errors": errs,
                               "elements": [{k: e[k] for k in ("id", "kind", "role", "zone", "bbox")} for e in page["els"]]})
        br.close()
    if out: json.dump(report, open(out, "w"), indent=1)
    sys.exit(1 if failed else 0)

if __name__ == "__main__":
    main()
