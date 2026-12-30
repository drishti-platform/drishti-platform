# Copyright (c) 2026 Ashutosh Sinha <ajsinha@gmail.com>. All rights reserved.
# Drishti platform. Proprietary: see LICENSE.
"""Headless: sign in to the console as the administrator and open /var?scope=BANK; PASS when both figures are on the page (compared as numbers), no 'no node' refusal, and the What-if control opens."""
import sys, re
from playwright.sync_api import sync_playwright
import os
console, user, out = sys.argv[1], sys.argv[2], sys.argv[3]
pw = os.environ.get("DRISHTI_SEED_PASSWORD") or "drishti-dev-admin123"
with sync_playwright() as p:
    b = p.chromium.launch()
    pg = b.new_page(viewport={"width": 1600, "height": 1000})
    pg.goto(console + "/login", timeout=120000)
    pg.fill("input[name=user]", user); pg.fill("input[name=password]", pw)
    pg.click("button[type=submit], input[type=submit]")
    pg.wait_for_url(lambda u: "/login" not in u, timeout=120000)   # the console keeps a live stream open: never network-idle
    pg.goto(console + "/var?scope=BANK", timeout=180000)
    ok = False
    # the page prints a headline figure in full or abbreviated to millions (167.37m): read every figure as a number, within half a unit of its last digit
    def has(t, want):
        return any(abs(float(f.replace(",", "")) - want) < 1 for f in re.findall(r"\d{1,3}(?:,\d{3})+(?:\.\d+)?", t)) or \
               any(abs(float(f) * 1e6 - want) <= 5000 for f in re.findall(r"(?<![\d,.])(\d+\.\d\d)m\b", t))
    for _ in range(60):                                                  # wait for the cards, not for the network
        t = pg.inner_text("body")
        if has(t, 167372692) and has(t, 210131972):
            ok = True; break
        if re.search(r"no node", t, re.I):
            break
        pg.wait_for_timeout(3000)
    t = pg.inner_text("body")
    pg.screenshot(path=out, full_page=False)
    figures = (has(t, 167372692), has(t, 210131972))
    whatif, why = False, ""
    try:
        pg.click("[data-vx-whatif]", timeout=60000)
        pg.wait_for_selector("[data-vb-whatif] [data-vb-whatif-factor]", state="visible", timeout=60000); whatif = True
        pg.screenshot(path=out.replace(".png", "-whatif.png"), full_page=False)
    except Exception as e:                                               # reported as a FAIL line, not a traceback
        why = str(e).splitlines()[0][:200]
    print(("PASS" if whatif else "FAIL") + " the What-if control on the VaR page opens the what-if card " + why)
    bad = re.search(r"VaR shows you no node|no node", t, re.I)
    print(("PASS" if ok and not bad else "FAIL") + " the VaR page signed in as " + user + ": VaR 167,372,692 " + str(figures[0]) + ", ES 210,131,972 " + str(figures[1]) + ", 'no node' " + str(bool(bad)) + "; " + pg.url)
    b.close()
    sys.exit(0 if ok and not bad and whatif else 1)
