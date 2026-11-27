#!/usr/bin/env python3
"""
MVP 8 — MITRE ATT&CK for ICS Navigator layer.

Emits a Navigator layer JSON (domain: ics-attack) that colours every technique
in the HIGH DAM / GRAND DAM attack chain by whether the DEFENDED plant's
deployed detectors caught it:

  GREEN  = detected   (a deployed defense raised a real alert in the trials)
  RED    = missed      (no deployed defense catches it — honestly flagged)

Detection verdicts and comments are read from data/mvp8_results.json (the real
trial aggregates), so the layer reflects measured data, not assertion. The one
exception is the recon techniques, which are read-only and therefore outside the
trial matrix: the write-IDS is silent on reads by design, so they are marked
missed with that rationale — a real, honest gap this lab's detectors leave.

    venv/bin/python metrics/navigator_layer.py
    -> data/mvp8_attack_ics_navigator.json  (import at mitre-attack.github.io/attack-navigator)
"""

from __future__ import annotations

import json
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RESULTS_JSON = os.path.join(ROOT, "data", "mvp8_results.json")
OUT = os.path.join(ROOT, "data", "mvp8_attack_ics_navigator.json")

GREEN = "#2E7D32"
RED = "#C62828"
AMBER = "#F9A825"   # impact technique attempted but PREVENTED by the independent SIS


def results_by_attack():
    with open(RESULTS_JSON) as f:
        recs = json.load(f)
    return {(r["dam"], r["attack"]): r for r in recs}


def _lat(r, key):
    m, s = r.get(key + "_mean"), r.get(key + "_sd")
    if m is None:
        return "n/a"
    return "%.1f±%.1fs" % (m, s or 0.0)


def build():
    R = results_by_attack()

    def high(a):
        return R.get(("high", a), {})

    a1, a2, a3, a4 = high("a1"), high("a2"), high("a3"), high("a4")

    ids1 = "Modbus IDS %d%% (lat %s)" % (round((a1.get("ids_rate") or 0) * 100),
                                         _lat(a1, "ids_lat"))
    pd2 = "Physics Detector %d%% (lat %s)" % (round((a2.get("pd_rate") or 0) * 100),
                                              _lat(a2, "pd_lat"))
    pd3 = "Physics Detector %d%% (lat %s)" % (round((a3.get("pd_rate") or 0) * 100),
                                              _lat(a3, "pd_lat"))
    ids4 = "Modbus IDS %d%% (lat %s)" % (round((a4.get("ids_rate") or 0) * 100),
                                         _lat(a4, "ids_lat"))
    prevented4 = round((a4.get("overflow_prevented_rate") or 0) * 100)

    def det(rate):
        return (rate or 0) >= 0.8

    techniques = [
        # --- Recon: read-only, outside the trial matrix, IDS silent on reads ---
        {"techniqueID": "T0846", "name": "Remote System Discovery",
         "detected": False,
         "comment": "recon_read.py port/Modbus scan. MISSED: the write-IDS is "
                    "silent on reads/scans by design — passive recon is not caught."},
        {"techniqueID": "T0888", "name": "Remote System Information Discovery",
         "detected": False,
         "comment": "recon enumerates device/registers (reads only). MISSED: no "
                    "deployed detector flags read traffic."},
        {"techniqueID": "T0801", "name": "Monitor Process State",
         "detected": False,
         "comment": "recon reads live level (reg 0). MISSED: benign-looking reads."},
        # --- Attack 1: unauthorized command / parameter change -> IDS ----------
        {"techniqueID": "T0855", "name": "Unauthorized Command Message",
         "detected": det(a1.get("ids_rate")),
         "comment": "Attack 1 FC06/FC16 writes from a non-allow-listed source. "
                    "DETECTED by " + ids1 + "."},
        {"techniqueID": "T0836", "name": "Modify Parameter",
         "detected": det(a1.get("ids_rate")) and det(a4.get("ids_rate")),
         "comment": "Attack 1 rewrites setpoints (reg 3/4); Attack 4 modifies the "
                    "safety-trip ENABLE parameter (reg 6) to switch the PLC "
                    "interlock off. DETECTED by " + ids1 + " / " + ids4 + "."},
        {"techniqueID": "T0831", "name": "Manipulation of Control",
         "detected": det(a1.get("ids_rate")),
         "comment": "Attack 1/4 force pump/gate. DETECTED by " + ids1 + "."},
        # --- Attack 2/3: manipulation of view -> Physics Detector --------------
        {"techniqueID": "T0832", "name": "Manipulation of View",
         "detected": det(a2.get("pd_rate")) or det(a3.get("pd_rate")),
         "comment": "Attack 2 freezes HMI reg 5; Attack 3 does it slowly. "
                    "DETECTED by " + pd2 + "; stealth drift " + pd3 + "."},
        # --- Attack 4 IMPACT: disabling the trip (T0836, above) aims at these --
        # impacts. They are not "detector targets" — they are averted by the
        # INDEPENDENT SIS on HIGH (and suffered on GRAND). Coloured PREVENTED.
        {"techniqueID": "T0837", "name": "Loss of Protection", "impact": True,
         "prevented": (a4.get("overflow_prevented_rate") or 0) >= 0.8,
         "comment": ("Attack 4's goal: with the BPCS trip modified off (T0836), the "
                     "reservoir overtops. PREVENTED on HIGH by the independent SIS in "
                     "%d%% of trials (spill %d%% on HIGH vs %d%% on undefended GRAND). "
                     "Analogue: Industroyer."
                     % (prevented4,
                        round((a4.get("spill_rate") or 0) * 100),
                        round((R.get(("grand", "a4"), {}).get("spill_rate") or 0) * 100)))},
        {"techniqueID": "T0880", "name": "Loss of Safety", "impact": True,
         "prevented": (a4.get("overflow_prevented_rate") or 0) >= 0.8,
         "comment": ("The safety function itself is the target. On HIGH it survives "
                     "because the SIS is independent of the control-layer trip the "
                     "attacker modified; on GRAND there is no such layer. Analogue: "
                     "Triton/TRISIS 2017, which attacked the SIS directly.")},
    ]

    layer_techniques = []
    for t in techniques:
        if t.get("impact"):
            prevented = t["prevented"]
            color, score = (AMBER if prevented else RED), (50 if prevented else 0)
            status = "PREVENTED by independent SIS" if prevented else "IMPACT (not averted)"
        else:
            detected = t["detected"]
            color, score = (GREEN if detected else RED), (100 if detected else 0)
            status = "DETECTED" if detected else "MISSED"
        layer_techniques.append({
            "techniqueID": t["techniqueID"],
            "color": color, "score": score, "comment": t["comment"],
            "enabled": True,
            "metadata": [{"name": "status", "value": status}],
        })

    layer = {
        "name": "HIGH DAM / GRAND DAM — detected vs missed (MVP 8)",
        "versions": {"attack": "14", "navigator": "4.9.1", "layer": "4.5"},
        "domain": "ics-attack",
        "description": ("Techniques in the HIGH DAM attack chain, coloured by "
                        "whether the defended plant's deployed detectors caught "
                        "them in N real trials. Source: data/mvp8_results.json. "
                        "Green=detected, amber=impact prevented by the independent "
                        "SIS, red=missed/not averted (recon reads are a real gap). "
                        "Two contrasts: T0831/T0836/T0855/T0832 = the DETECTION "
                        "story (HIGH sees the attack; impact capped on both dams by "
                        "the PLC's control-layer software limit). T0836-on-reg-6 → "
                        "T0837 Loss of Protection / T0880 Loss of Safety = the "
                        "PREVENTION story: the attacker modifies that control-layer "
                        "safety parameter off, so only HIGH's INDEPENDENT SIS stops "
                        "the spill. Lesson: BPCS-vs-SIS separation (IEC 61511/ISA 84); "
                        "cf. Industroyer (Loss of Protection) and Triton/TRISIS 2017, "
                        "which targeted the SIS directly (Loss of Safety)."),
        "techniques": layer_techniques,
        "gradient": {"colors": [RED, GREEN], "minValue": 0, "maxValue": 100},
        "legendItems": [
            {"label": "DETECTED by a deployed defense", "color": GREEN},
            {"label": "PREVENTED by the independent SIS (impact averted)", "color": AMBER},
            {"label": "MISSED / not averted", "color": RED},
        ],
        "sorting": 0, "hideDisabled": False,
        "showTacticRowBackground": True,
        "tacticRowBackground": "#dddddd",
        "selectTechniquesAcrossTactics": True,
    }
    return layer, techniques


def main():
    if not os.path.exists(RESULTS_JSON):
        raise SystemExit("run metrics/aggregate.py first (need %s)" % RESULTS_JSON)
    layer, techs = build()
    with open(OUT, "w") as f:
        json.dump(layer, f, indent=2)
    def stat(t):
        if t.get("impact"):
            return "PREVENTED" if t["prevented"] else "IMPACT"
        return "DETECTED" if t["detected"] else "MISSED"
    n_det = sum(1 for t in techs if not t.get("impact") and t["detected"])
    n_prev = sum(1 for t in techs if t.get("impact") and t["prevented"])
    print("ATT&CK for ICS Navigator layer -> %s" % os.path.relpath(OUT, ROOT))
    print(" %d techniques: %d detected (green), %d prevented (amber), %d missed (red)"
          % (len(techs), n_det, n_prev, len(techs) - n_det - n_prev))
    for t in techs:
        print("  %-7s %-34s %s" % (t["techniqueID"], t["name"], stat(t)))


if __name__ == "__main__":
    main()
