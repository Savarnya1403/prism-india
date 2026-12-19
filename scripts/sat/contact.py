"""Contact sheet: one clear dry-season scene per site, to verify each window contains its feature."""
import os, sys
sys.path.insert(0, os.path.dirname(__file__))
from concurrent.futures import ProcessPoolExecutor
from PIL import Image, ImageDraw
from sites import SITES
import engine
OUT = os.path.join(engine.ROOT, "data", "sources", "sat"); os.makedirs(OUT, exist_ok=True)
def one(s):
    sid, th, name, lat, lon, km = s
    b = engine.bbox(lat, lon, km)
    for f in engine.search(b, "2026-01-01", "2026-04-30")[:2]:
        try:
            r, rgb = engine.measure(sid, f, b, km, 300)
            if r and r["valid_share"] > 0.8:
                Image.fromarray(rgb).save(os.path.join(OUT, f"cs_{sid}.png")); return sid, True
        except Exception as e:
            print(sid, e)
    return sid, False
if __name__ == "__main__":
    with ProcessPoolExecutor(10) as ex:
        res = list(ex.map(one, SITES))
    print(res)
    ims = [(s, Image.open(os.path.join(OUT, f"cs_{s[0]}.png")).resize((240, 240))) for s in SITES if os.path.exists(os.path.join(OUT, f"cs_{s[0]}.png"))]
    cols = 6; W = Image.new("RGB", (cols * 245, ((len(ims) + cols - 1) // cols) * 262), "white"); d = ImageDraw.Draw(W)
    for i, (s, im) in enumerate(ims):
        x, y = (i % cols) * 245, (i // cols) * 262; W.paste(im, (x, y + 18)); d.text((x + 2, y + 3), s[0], fill="black")
    W.save(os.path.join(OUT, "contact_sheet.png")); print("sheet", len(ims))
