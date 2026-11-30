"""Record a ~2-minute walkthrough of the running NewsCred web app with Playwright (system Chrome)."""
import sys, time
from pathlib import Path
from playwright.sync_api import sync_playwright

OUT = Path(sys.argv[1]); OUT.mkdir(parents=True, exist_ok=True)
BASE = "http://127.0.0.1:8000"
NC = "https://w3id.org/newscred/ontology#"; RES = "https://w3id.org/newscred/resource/"

def pause(s): time.sleep(s)

with sync_playwright() as p:
    browser = p.chromium.launch(channel="chrome", headless=True)
    ctx = browser.new_context(viewport={"width": 1440, "height": 900}, record_video_dir=str(OUT),
                              record_video_size={"width": 1440, "height": 900}, color_scheme="light")
    page = ctx.new_page()
    page.goto(BASE + "/#explore"); page.wait_for_load_state("networkidle"); pause(3)
    # 1. Ontology: a defined class and an article with inferred facts
    page.click(f'[data-class="{NC}FlaggedArticle"]'); pause(2.5)
    page.click(f'#instance-list [data-resource="{RES}article/a09"]'); page.wait_for_load_state("networkidle"); pause(4)
    page.mouse.wheel(0, 650); pause(4); page.mouse.wheel(0, 700); pause(3.5); page.mouse.wheel(0, -1350); pause(1.5)
    page.click(f'[data-class="{NC}TrustedSourceArticle"]'); pause(3.5)
    page.click(f'[data-class="{NC}ContestedClaim"]'); pause(3)
    # 2. SPARQL
    page.click("#tab-queries"); pause(2.5)
    def run(qid, wait=3.5, mode=None):
        page.click(f'[data-query="{qid}"]'); pause(1.5)
        page.click('#param-form button[type=submit]'); page.wait_for_load_state("networkidle"); pause(wait)
        if mode:
            page.click(f'#query-results [data-mode="{mode}"]'); pause(3.5)
    run("q01", 4)
    page.mouse.wheel(0, 500); pause(3); page.mouse.wheel(0, -500); pause(1)
    run("q06", 2.5, mode="chart")
    run("q11", 4)
    run("q16", 4)
    run("q14", 3)
    run("q09", 3)
    run("q08", 2, mode="graph"); pause(5)
    # 3. Recommend: reader profile -> ranked, explained recommendations
    page.click("#tab-recommend"); pause(2)
    page.click('#user-options label.reader >> nth=0'); page.wait_for_load_state("networkidle"); pause(4)
    page.mouse.wheel(0, 600); pause(3.5); page.mouse.wheel(0, 900); pause(3.5); page.mouse.wheel(0, -1500); pause(1)
    # 4. Arabic, right-to-left
    page.click("#lang-toggle"); pause(4)
    page.click("#tab-explore"); pause(3.5)
    page.click("#lang-toggle"); pause(2)
    # 5. Guide
    page.click("#tab-guide"); pause(3.5)
    ctx.close(); browser.close()
print("done", list(OUT.glob("*.webm")))
