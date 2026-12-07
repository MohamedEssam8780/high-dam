#!/usr/bin/env python3
"""MVP13 — UI interaction + regression smoke test (Playwright / headless Chromium).

Needs a running dashboard (it only reads; it never launches attacks):
    venv/bin/python dashboard/app.py --port 8091 &
    venv/bin/python tests/ui/ui_smoke.py --url http://127.0.0.1:8091
Not part of tests/run_all.py (CI has no browser). Prints PASS/FAIL per check and a count.
"""
import argparse
import json
import sys
import urllib.request

from playwright.sync_api import sync_playwright

VIEWS = ["overview", "xzone", "redblue", "ops", "arch", "grid"]
SCEN = ["S1", "S4", "S2", "S5", "S3", "P1", "P2", "N1"]
results = []


def check(name, ok, detail=""):
    results.append((name, bool(ok)))
    print(("  PASS " if ok else "  FAIL ") + name + (("  [" + detail + "]") if detail and not ok else ""))


def page(browser, url, w, dark=False):
    ctx = browser.new_context(viewport={"width": w, "height": 900})
    if dark:   # a fresh context has empty storage, i.e. the light default
        ctx.add_init_script("localStorage.setItem('hd-theme','dark')")
    pg = ctx.new_page()
    errs = []
    pg.on("console", lambda m: errs.append(m.text) if m.type == "error" else None)
    pg.on("pageerror", lambda e: errs.append(str(e)))
    return ctx, pg, errs


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", default="http://127.0.0.1:8091")
    a = ap.parse_args()
    base = a.url.rstrip("/")
    m12 = json.loads(urllib.request.urlopen(base + "/api/mvp12").read())
    m8 = json.loads(urllib.request.urlopen(base + "/api/mvp8").read())

    with sync_playwright() as p:
        b = p.chromium.launch()

        # 1) every view, light + dark, desktop + phone: renders, 0 console errors, no horizontal overflow
        for dark in (False, True):
            for w in (1440, 390):
                for v in VIEWS:
                    ctx, pg, errs = page(b, base, w, dark)
                    pg.goto(base + "/#" + v)
                    pg.wait_for_timeout(1800)
                    tag = "%s %d %s" % (v, w, "dark" if dark else "light")
                    visible = pg.evaluate("!document.getElementById('view-%s').classList.contains('hidden')" % v)
                    check("view visible: " + tag, visible)
                    check("0 console errors: " + tag, not errs, "; ".join(errs[:2]))
                    sw = pg.evaluate("document.documentElement.scrollWidth")
                    check("no horizontal overflow: " + tag, sw <= w + 1, "scrollWidth %s" % sw)
                    if dark:
                        check("dark theme applied: " + tag, pg.evaluate("document.documentElement.dataset.theme") == "dark")
                    ctx.close()

        ctx, pg, errs = page(b, base, 1440)
        # 2) navigation: default landing, every tab, deep links
        pg.goto(base + "/")
        pg.wait_for_timeout(1500)
        check("default landing is Overview", pg.evaluate("!document.getElementById('view-overview').classList.contains('hidden')"))
        for v in VIEWS:
            pg.click('#tabs .tab[data-view="%s"]' % v)
            pg.wait_for_timeout(300)
            check("tab click shows " + v, pg.evaluate("!document.getElementById('view-%s').classList.contains('hidden')" % v))
        pg.goto(base + "/#gridc")
        pg.wait_for_timeout(1500)
        check("#gridc alias opens experiment on P1",
              pg.evaluate("!document.getElementById('view-xzone').classList.contains('hidden')") and
              pg.get_attribute('#view-xzone .mz-scen button[data-sid="P1"]', "aria-checked") == "true")
        pg.goto(base + "/#xzone/S2")
        pg.reload()
        pg.wait_for_timeout(1500)
        check("#xzone/S2 deep link selects S2", pg.get_attribute('#view-xzone .mz-scen button[data-sid="S2"]', "aria-checked") == "true")

        # 3) live/recorded chrome: attack strip hidden on recorded pages, shown on live ones
        for v, want in (("overview", "recorded"), ("xzone", "recorded"), ("ops", "live"), ("redblue", "live")):
            pg.click('#tabs .tab[data-view="%s"]' % v)
            pg.wait_for_timeout(200)
            check("page kind %s = %s" % (v, want), pg.evaluate("document.body.dataset.page") == want)

        # 4) Overview content is computed from the APIs
        pg.click('#tabs .tab[data-view="overview"]')
        pg.wait_for_timeout(1200)
        rows = pg.locator("#ovLedger li").count()
        check("findings ledger has 6 rows", rows == 6, str(rows))
        P1 = next(r for r in m12["metrics"] if r["scenario_id"] == "P1")
        led = pg.inner_text("#ovLedger")
        check("ledger P1 shutdowns match /api/mvp12",
              "%d/%d" % (round(P1["consumer_shutdown_rate"] * P1["n"]), P1["n"]) in led)
        g4 = next(r for r in m8 if r["cell"] == "grand:a4")
        check("ledger GRAND A4 spills match /api/mvp8", "%d/%d" % (round(g4["spill_rate"] * g4["n"]), g4["n"]) in led)
        check("roles matrix has 8 controls", pg.locator("#ovRoles tbody tr").count() == 8)
        check("overview site drawing rendered", pg.locator("#ovSite text").count() > 40)

        # 5) experiment interactions
        pg.click('#tabs .tab[data-view="xzone"]')
        pg.wait_for_timeout(1200)
        for sid in SCEN:
            pg.click('#view-xzone .mz-scen button[data-sid="%s"]' % sid)
            pg.wait_for_timeout(250)
            ok = pg.get_attribute('#view-xzone .mz-scen button[data-sid="%s"]' % sid, "aria-checked") == "true"
            run = m12["runs"][sid][0]
            step = int(pg.input_value("#xpStep"))
            want_state = {"NORMAL": "Running", "PROTECTIVE_SHUTDOWN": "Simulated protective shutdown",
                          "RESTART_PENDING": "Restart pending"}[run["consumer_states"][step]]
            shown = pg.inner_text("#xpNow")
            check("scenario %s: selected and Lowmarsh state matches the record at step %d" % (sid, step),
                  ok and want_state in shown, shown.replace("\n", " ")[:80])
            delivered = "%.1f" % run["steps"][step]["delivered"]
            check("scenario %s: delivered MW shown = record (%s)" % (sid, delivered), delivered in shown)
        pg.click('#view-xzone .mz-scen button[data-sid="P1"]')
        pg.wait_for_timeout(200)
        pg.focus("#xpStep")
        pg.keyboard.press("Home")
        pg.wait_for_timeout(150)
        check("scrubber Home key goes to first step", pg.inner_text("#xpT").startswith("t 10 s"))
        pg.keyboard.press("End")
        pg.wait_for_timeout(150)
        check("scrubber End key goes to last step", pg.inner_text("#xpT").startswith("t 300 s"))
        pg.keyboard.press("Home")
        pg.click("#xpPlay")
        pg.wait_for_timeout(1400)
        t_after = pg.inner_text("#xpT")
        pg.click("#xpPlay")
        check("Play advances the run", not t_after.startswith("t 10 s"), t_after)
        check("Play button toggles back to Play", pg.inner_text("#xpPlay") == "Play")
        box = pg.locator("#gcChart svg").bounding_box()
        pg.mouse.click(box["x"] + box["width"] * 0.1, box["y"] + box["height"] * 0.5)
        pg.wait_for_timeout(200)
        check("clicking the chart moves the step", pg.inner_text("#gcAt") != "")
        pg.locator("#mzReach .hit").nth(3).click()
        pg.wait_for_timeout(300)
        check("clicking a reach row opens that setup", "#xzone/" in pg.url)
        pg.click(".mz-tablebtn")
        check("reach table view toggles", pg.is_visible("#mzReachTable table"))
        n_rows = pg.locator("#mzReachTable tbody tr").count()
        check("reach table has 8 setups", n_rows == 8, str(n_rows))
        pg.click('#view-xzone .mz-scen button[data-sid="S2"]')
        pg.wait_for_timeout(300)
        check("S2 drawing shows the segmentation block", "Blocked by" in (pg.text_content("#xpSite") or ""))
        pg.click('#view-xzone .mz-scen button[data-sid="S4"]')
        pg.wait_for_timeout(300)
        check("S4 drawing marks the PLC write as denied", "PLC write denied" in (pg.text_content("#xpSite") or ""))
        check("S4 drawing never marks the PLC as reached",
              "access granted" not in (pg.text_content("#xpSite") or "").split("Dam PLC")[1][:40])
        pg.click('#view-xzone .mz-scen button[data-sid="P1"]')
        pg.wait_for_timeout(300)
        check("P1 timeline shows no cyber events", "No cyber events" in pg.inner_text("#mzEvents"))

        # 5b) MVP13.1 clarity: verdict, cause chain, reach vs reachable, SIS presence, humanized codes
        import re
        for sid in SCEN:
            pg.click('#view-xzone .mz-scen button[data-sid="%s"]' % sid)
            pg.wait_for_timeout(250)
            th = pg.inner_text("#xpThesis")
            r0 = m12["runs"][sid][0]
            if r0["physical"]["consumer_shutdown"]:
                check("verdict %s states cyber reach to Lowmarsh = %d" % (sid, r0["cyber_transitions_to_consumer_allowed"]),
                      ("cyber reach to it = %d" % r0["cyber_transitions_to_consumer_allowed"]) in th and "lost grid power" in th, th[:90])
            else:
                check("verdict %s does not claim a shutdown" % sid, "shut down" not in th, th[:90])
            check("cause chain %s has 6 links" % sid, pg.locator("#xpChain li").count() == 6)
            site = pg.text_content("#xpSite") or ""
            is_high = m12["scenarios"][sid]["dam"] == "HIGH"
            check("SIS state follows the dam in %s" % sid, ("Active" in site) if is_high else ("Not present" in site))
            body = pg.inner_text("#view-xzone") + site
            bare = [m.start() for m in re.finditer(r"\bA4\b(?! \(|, T0836)", body)]
            check("no bare attack code on the page in %s" % sid, not bare, body[bare[0]-30:bare[0]+30] if bare else "")
        pg.click('#view-xzone .mz-scen button[data-sid="S1"]')
        pg.wait_for_timeout(250)
        check("S1: HMI-01 shown as allowed, not attempted", "allowed, not attempted" in (pg.text_content("#xpSite") or ""))
        check("S1: verdict derived from run (mentions vendor reach)", "vendor reached" in pg.inner_text("#xpThesis"))
        pg.click('#view-xzone .mz-scen button[data-sid="S2"]')
        pg.wait_for_timeout(250)
        check("S2: verdict says blocked at segmentation", "segmentation boundary" in pg.inner_text("#xpThesis"))
        check("S2: no asset shown as allowed-not-attempted behind a blocked conduit", "allowed, not attempted" not in (pg.text_content("#xpSite") or ""))
        pg.click('#view-xzone .mz-scen button[data-sid="P2"]')
        pg.wait_for_timeout(250)
        n2 = m12["runs"]["P2"][0]["dam_result"]["sis_trips"]
        check("P2: SIS trip count explained on screen", pg.is_visible("#xpSisNote") and
              ("Why %d SIS trips" % n2) in pg.inner_text("#xpSisNote"))
        pg.click('#view-xzone .mz-scen button[data-sid="P1"]')
        pg.wait_for_timeout(250)
        check("P1 (GRAND): no SIS trip note", not pg.is_visible("#xpSisNote"))
        check("reach definition shown under the drawing", "not every asset the policy would" in pg.inner_text("#view-xzone"))

        # 5c) MVP14 Architecture & attack visibility: everything drawn is in the model or the recorded run
        topo = json.loads(urllib.request.urlopen(base + "/api/topology").read())
        api_conduits = {c["id"] for c in topo["conduits"]}
        api_assets = {a["id"] for a in topo["assets"]}
        for sid in ("S1", "S4", "S2", "P1", "P2", "N1"):
            pg.goto(base + "/#arch/" + sid)
            pg.reload()
            pg.wait_for_timeout(1500)
            r0 = m12["runs"][sid][0]
            evs = [e for e in r0["events"] if e["type"] != "MONITOR_ALERT"]
            drawn_c = set(pg.eval_on_selector_all("#avCyber [data-conduit].av-conduit", "els => els.map(e => e.dataset.conduit)"))
            check("arch %s: conduits drawn == model conduits" % sid, drawn_c == api_conduits, str(drawn_c))
            drawn_a = set(pg.eval_on_selector_all("#avCyber [data-asset]", "els => els.map(e => e.dataset.asset)"))
            check("arch %s: every drawn asset exists in the model" % sid, drawn_a <= api_assets, str(drawn_a - api_assets))
            edges = pg.eval_on_selector_all("#avCyber [data-edge]", "els => els.map(e => [e.dataset.edge, e.dataset.kind || '', e.dataset.conduit || ''])")
            check("arch %s: one edge per recorded event, none invented" % sid,
                  sorted(e[0] for e in edges) == sorted(e["src_asset"] + ">" + e["dst_asset"] for e in evs), str(edges)[:120])
            to_low = [e for e in edges if e[0].endswith(">LOW-PCS-01")]
            check("arch %s: any edge toward Lowmarsh is only the recorded no-path attempt" % sid,
                  all(e[1] == "probe" and e[2] == "" for e in to_low))
            check("arch %s: no drawn edge uses a conduit outside the model" % sid,
                  all(e[2] in api_conduits or e[2] == "" for e in edges))
            body = pg.inner_text("#avPage") + (pg.text_content("#avCyber") or "")
            check("arch %s: 'No configured cyber path to Lowmarsh' shown" % sid, "No configured cyber path to Lowmarsh" in body)
            check("arch %s: Lowmarsh vendor path only as 'Not modeled (proposed only)'" % sid, "Not modeled (proposed only)" in body)
            check("arch %s: walkthrough has 9 steps" % sid, pg.locator("#avWalk li").count() == 9)
            check("arch %s: six answers" % sid, pg.locator("#avAnswers dt").count() == 6)
            check("arch %s: answer 6 says no petroleum cyber path" % sid, "No. The model has 0 conduits into the Lowmarsh zone" in pg.inner_text("#avAnswers"))
            step = int(pg.input_value("#avStep"))
            low = r0["steps"][step]["loads"].get("CON-LOWMARSH")
            flows = pg.eval_on_selector_all('#avEnergy [data-node="CON-LOWMARSH-feeder"] .en-flow', "els => els.length")
            check("arch %s: Lowmarsh feeder animates only when the run delivers power" % sid,
                  (flows > 0) == (low is not None and low > 1e-6), "flows %s delivered %s" % (flows, low))
            gen_txt = "%.1f MW" % r0["steps"][step]["gen"]
            check("arch %s: generator MW = recorded step value (%s)" % (sid, gen_txt), gen_txt in (pg.text_content("#avEnergy") or ""))
        pg.goto(base + "/#arch/S1"); pg.reload(); pg.wait_for_timeout(1500)
        site = pg.text_content("#avCyber") or ""
        # MVP14.1: Lowmarsh fuel-plant illustration is inert and LOW-PCS-01 stays its only cyber asset
        check("arch: Lowmarsh fuel-plant illustration present", pg.locator('#avCyber [data-illustration="fuel-plant"]').count() == 1)
        check("arch: illustration is not an asset, not clickable, no lines into it",
              pg.eval_on_selector('#avCyber [data-illustration="fuel-plant"]',
                                  "g => !g.querySelector('[data-asset],[data-pick],[data-edge]') && getComputedStyle(g).pointerEvents === 'none' && g.getAttribute('aria-hidden') === 'true'"))
        low_assets = pg.eval_on_selector_all("#avCyber [data-asset]", "els => els.map(e => e.dataset.asset).filter(a => a.startsWith('LOW'))")
        check("arch: LOW-PCS-01 is the only labelled Lowmarsh cyber asset", low_assets == ["LOW-PCS-01"], str(low_assets))
        check("arch: Lowmarsh notes unchanged", "Only its process" in site and "Not modeled (proposed only)" in site and "No configured cyber path to Lowmarsh" in site)
        ill_txt = pg.eval_on_selector('#avCyber [data-illustration="fuel-plant"]', "g => g.textContent")
        check("arch: cyber-view plant is the full shared component (TK-101, TK-102, C-101, P-101)",
              all(k in ill_txt for k in ("TK-101", "TK-102", "C-101", "P-101")), ill_txt[:80])
        st_txt = {"NORMAL": "Running", "PROTECTIVE_SHUTDOWN": "Simulated protective shutdown", "RESTART_PENDING": "Restart pending"}
        r_s1 = m12["runs"]["S1"][0]
        check("arch: plant state plate follows the recorded run",
              st_txt[r_s1["consumer_states"][int(pg.input_value("#avStep"))]] in ill_txt)
        check("arch: no second process controller drawn in the cyber view",
              "LOW-PCS-01, 0 network conduits" not in site and "PCS" not in ill_txt)
        # MVP14.3: substation/transformer symbols are visual only: no new nodes, values or lines
        nodes = set(pg.eval_on_selector_all("#avEnergy [data-node]", "els => els.map(e => e.dataset.node)"))
        loads = {l["id"] for l in topo["grid"]["loads"]}
        subs = {l["substation"] for l in topo["grid"]["loads"]}
        expected = {"G1", "TL-W1-stub", topo["grid"]["dam_line"]["id"], topo["grid"]["reserve_line"]["id"]} | subs | loads | {l + "-feeder" for l in loads}
        check("arch: energy view nodes are exactly the model's (no node added)", nodes == expected, str(nodes ^ expected))
        for ss in sorted(subs):
            n = pg.eval_on_selector('#avEnergy [data-node="%s"]' % ss, "g => [g.querySelectorAll('.av-xfmr').length, g.querySelectorAll('.av-yard').length, g.textContent]")
            check("arch: substation %s drawn as a yard with a transformer, label kept" % ss, n[0] == 2 and n[1] == 1 and ss in n[2], str(n))
        check("arch: generator step-up symbol is inert",
              pg.eval_on_selector('#avEnergy [data-illustration="step-up"]', "g => !g.querySelector('[data-node],[data-pick]') && g.getAttribute('aria-hidden') === 'true'"))
        check("arch: energy-view fuel plant still drawn (3 shapes)", pg.eval_on_selector('#avEnergy [data-node="CON-LOWMARSH"]', "g => g.querySelectorAll('.bld').length") == 3)
        check("arch S1: PLC shown reached", pg.eval_on_selector('#avCyber [data-asset="PLC-01"]', "e => e.classList.contains('eq-on')"))
        check("arch S1: HMI allowed, not attempted", "allowed, not attempted" in site)
        pg.click('#avScen button[data-sid="S4"]'); pg.wait_for_timeout(400)
        check("arch S4: PLC shown denied, not reached", pg.eval_on_selector('#avCyber [data-asset="PLC-01"]', "e => e.classList.contains('eq-den') && !e.classList.contains('eq-on')"))
        pg.click('#avScen button[data-sid="P1"]'); pg.wait_for_timeout(400)
        check("arch P1: no request edges drawn", pg.locator("#avCyber [data-edge]").count() == 0)
        t0 = pg.inner_text("#avT"); pg.click("#avFwd"); pg.wait_for_timeout(200)
        check("arch: Step forward advances", pg.inner_text("#avT") != t0)
        pg.click('#avCyber [data-asset="GW-RA-01"]'); pg.wait_for_timeout(200)
        check("arch: selecting an asset shows its zone and conduits", "Remote-access DMZ" in pg.inner_text("#avDetail") or "DMZ" in pg.inner_text("#avDetail"))
        pg.locator("#avWalk li").nth(8).click(); pg.wait_for_timeout(200)
        check("arch: selecting walkthrough step 9 jumps to its time", pg.inner_text("#avT").startswith("t 110 s"), pg.inner_text("#avT"))
        check("arch: live Purdue view kept on the page", pg.is_visible("#archSvg"))

        pg.focus('#avCyber [data-asset="HIS-01"]'); pg.keyboard.press("Enter"); pg.wait_for_timeout(200)
        check("arch: diagram elements are keyboard-operable (Enter opens details)", "HIS-01" in pg.inner_text("#avDetail"))

        # 6) keyboard focus is visible on the tabs (start from a fresh Overview so Tab begins at the top)
        pg.goto(base + "/#overview"); pg.reload(); pg.wait_for_timeout(1200)
        pg.click("body")
        pg.keyboard.press("Tab")
        for _ in range(12):
            pg.keyboard.press("Tab")
            if pg.evaluate("document.activeElement.classList.contains('tab')"):
                break
        ow = pg.evaluate("getComputedStyle(document.activeElement).outlineStyle")
        check("keyboard focus ring visible on a tab", ow not in ("none", ""), ow)

        # 7) theme switch persists across reload
        pg.click("#themeBtn")
        pg.wait_for_load_state()
        pg.wait_for_timeout(1200)
        check("theme switch to dark", pg.evaluate("document.documentElement.dataset.theme") == "dark")
        pg.click("#themeBtn")
        pg.wait_for_load_state()
        pg.wait_for_timeout(800)
        check("theme switch back to light", pg.evaluate("document.documentElement.dataset.theme") != "dark")
        check("0 console errors during interactions", not errs, "; ".join(errs[:2]))
        ctx.close()

        # 8) reduced motion: nothing animates on its own on the recorded pages
        ctx = b.new_context(viewport={"width": 1440, "height": 900}, reduced_motion="reduce")
        pg = ctx.new_page()
        pg.goto(base + "/#overview")
        pg.wait_for_timeout(1200)
        anims = pg.evaluate("document.getAnimations().length")
        check("no running animations on Overview with reduced motion", anims == 0, str(anims))
        ctx.close()
        b.close()

    passed = sum(1 for _, ok in results if ok)
    print("\n%d passed, %d failed" % (passed, len(results) - passed))
    return 0 if passed == len(results) else 1


if __name__ == "__main__":
    sys.exit(main())
