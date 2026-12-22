"""Checks the four pages on five screen sizes. Run from the repository root.
    pip install playwright && playwright install chromium
    python check_pages.py
Exit code 1 means something is broken: do not publish.
"""
import json, re, subprocess, sys
from pathlib import Path
from playwright.sync_api import sync_playwright

PAGES = ["obgyn-quiz", "anesthesiology-quiz", "obgyn-oral", "anesthesiology-oral"]
SIZES = [(320, 640), (390, 844), (844, 390), (1024, 768), (1920, 1080)]
BASE = "8bd658a"          # the live version these fixes start from
bad = []


def block(html):
    m = re.search(r"window\.HN_DATA\s*=\s*", html)
    return json.JSONDecoder().raw_decode(html[m.end():])[0]


APPROVED_TYPO_FIXES = {
    ("anesthesiology-quiz", "group_c_21_22_23"),
    ("obgyn-oral", "ob_gyn_oral_bank_84"),
}
for f in PAGES:
    new = block(Path(f"{f}.html").read_text(encoding="utf-8"))
    old = block(subprocess.run(["git", "show", f"{BASE}:{f}.html"], capture_output=True, check=True).stdout.decode("utf-8"))
    for a, b in zip(old["questions"], new["questions"]):
        for k in ("id", "q", "options", "correctAnswer"):
            if k == "q" and (f, a["id"]) in APPROVED_TYPO_FIXES:
                continue
            if a.get(k) != b.get(k):
                bad.append(f"{f} {a['id']}: '{k}' was changed. Past-paper text must stay as it is.")
    if len(old["questions"]) != len(new["questions"]):
        bad.append(f"{f}: number of questions changed")

with sync_playwright() as p:
    try:
        b = p.chromium.launch()
    except Exception:
        b = p.chromium.launch(channel="chrome")
    for f in PAGES:
        for w, h in SIZES:
            pg = b.new_page(viewport={"width": w, "height": h})
            errors = []
            pg.on("pageerror", lambda e: errors.append(str(e)))
            pg.goto(Path(f"{f}.html").resolve().as_uri())
            miss = pg.evaluate("""()=>{const A=window.HN_ASSETS||{},s=JSON.stringify(window.HN_DATA);
              return [...new Set([...s.matchAll(/"\\w*asset":\\s*"(\\w+)"/g)].map(m=>m[1]))].filter(k=>!A[k])}""")
            pg.click("#btnStart")
            for step in range(4):
                if "oral" in f:
                    pg.evaluate("[...document.querySelectorAll('button')].find(b=>/Reveal/i.test(b.innerText))?.click()")
                else:
                    pg.click(".opt-wrap .opt-btn >> nth=0")
                    pg.evaluate("document.querySelector('[data-confirm-q]')?.click()")
                pg.wait_for_timeout(120)
                r = pg.evaluate("""()=>({side:document.documentElement.scrollWidth-innerWidth,
                  cut:[...document.querySelectorAll('button')].filter(e=>e.offsetParent).filter(e=>{const r=e.getBoundingClientRect();
                    return r.width&&(r.right>innerWidth+1||r.left<-1)}).map(e=>e.innerText.trim().slice(0,30)),
                  tables:[...document.querySelectorAll('.cmp-wrap')].filter(e=>e.scrollHeight>e.clientHeight+2).length,
                  narrow:(()=>{const sc=document.querySelector('.study-col');if(!sc)return [];const sw=sc.getBoundingClientRect().width;return [...sc.children].filter(e=>e.offsetParent).map(e=>({c:e.className,w:Math.round(e.getBoundingClientRect().width)})).filter(x=>x.w<sw*0.5&&!/all-q-divider|post-twig/.test(x.c)).map(x=>x.c);})()})""")
                where = f"{f} {w}x{h} item {step + 1}"
                if r["side"] > 1: bad.append(f"{where}: page scrolls sideways by {r['side']} px")
                if r["cut"]: bad.append(f"{where}: cut buttons {r['cut']}")
                if r["tables"]: bad.append(f"{where}: {r['tables']} table(s) with hidden rows")
                if r["narrow"]: bad.append(f"{where}: squeezed grid children {r['narrow']}")
                pg.evaluate("document.querySelector('#topNext')?.click()")
                pg.wait_for_timeout(80)
            if miss: bad.append(f"{f}: missing pictures {miss}")
            if errors: bad.append(f"{f} {w}x{h}: {errors[:2]}")
            pg.close()
        print(f, "checked")
    b.close()

print("\n".join(dict.fromkeys(bad)) or "ALL CHECKS PASS")
sys.exit(bool(bad))
