"""Print each research note to PDF (13.333 x 7.5 in) with headless Chromium."""
import glob, os
from playwright.sync_api import sync_playwright
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
with sync_playwright() as p:
    b = p.chromium.launch(); pg = b.new_page()
    for f in sorted(glob.glob(os.path.join(ROOT, "research", "india-*.html"))):
        pg.goto("file://" + f); pg.wait_for_load_state("networkidle")
        pg.add_style_tag(content=".page{margin:0!important}")
        pg.pdf(path=f[:-5] + ".pdf", width="13.333in", height="7.5in", print_background=True, margin={"top": "0", "right": "0", "bottom": "0", "left": "0"})
        print("pdf", os.path.basename(f[:-5]) + ".pdf")
    b.close()
