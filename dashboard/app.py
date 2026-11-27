#!/usr/bin/env python3
"""
HIGH DAM — live operations dashboard (backend).

Flask + Server-Sent Events. Reads ONLY real data:
  * polls both dams' Modbus holding registers (HIGH :5020, GRAND :5030) and
    HIGH's isolated SIS safety channel (:5021) — true level, reported/HMI level,
    pump, gate, safety-inhibit, SIS trip;
  * tails the real detector logs (Modbus IDS, Physics Detector, SIS) written by
    the running defenses, parsing each alert's timestamp and ATT&CK-for-ICS
    technique id;
  * tails the attack-scenario event log (which attack is firing, real launches).

Nothing is fabricated. If a dam or log is absent the corresponding panel simply
shows no data. State is pushed to the browser over /stream (SSE).

Generic, fictional, isolated educational testbed — not a real facility.

Env (set by dashboard/run_dashboard.py):
  HD_HIGH_PORT=5020  HD_SAFETY_PORT=5021  HD_GRAND_PORT=5030  HD_LOGDIR=<dir>
Run standalone (expects the sims/detectors already running):
  venv/bin/python dashboard/app.py --host 127.0.0.1 --port 8080
"""

from __future__ import annotations

import argparse
import collections
import os
import re
import sys
import threading
import time

from flask import Flask, Response, render_template, stream_with_context

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from high_dam import DANGER_LEVEL, SPILL_LEVEL  # noqa: E402

try:
    from pymodbus.client import ModbusTcpClient
except Exception:  # pragma: no cover
    ModbusTcpClient = None

HIGH_PORT = int(os.environ.get("HD_HIGH_PORT", "5020"))
SAFETY_PORT = int(os.environ.get("HD_SAFETY_PORT", "5021"))
GRAND_PORT = int(os.environ.get("HD_GRAND_PORT", "5030"))
LOGDIR = os.environ.get("HD_LOGDIR", os.path.join(ROOT, "dashboard", "_run"))
BAND_LOW, BAND_HIGH = 30.0, 80.0
GEN_RESET = 82.0  # hysteresis for the derived generation unit (see impact/consequence)

# All ATT&CK for ICS techniques in the chain, grouped by stage (for the mini-map).
TECHNIQUES = [
    ("T0846", "Remote System Discovery", "recon"),
    ("T0888", "Remote System Info Discovery", "recon"),
    ("T0801", "Monitor Process State", "recon"),
    ("T0855", "Unauthorized Command Message", "command"),
    ("T0836", "Modify Parameter", "command"),
    ("T0831", "Manipulation of Control", "command"),
    ("T0832", "Manipulation of View", "view"),
    ("T0878", "Alarm Suppression", "inhibit"),       # A5 (F1); A4 maps to T0836
]
TS_RE = re.compile(r"\[(\d{2}:\d{2}:\d{2})\]")
TECH_RE = re.compile(r"T\d{4}")

app = Flask(__name__)

LOCK = threading.Lock()
STATE = {
    "high": {}, "grand": {},
    "alerts": collections.deque(maxlen=60),
    "ever_fired": set(),    # technique ids seen launched
    "firing": set(),        # technique ids of the currently-active attack
    "ids_fired": False,     # the Modbus IDS has raised >=1 alert this session
    "pd_fired": False,      # the Physics Detector has raised >=1 alert this session
    "hp_techs": set(),      # D7: recon techniques a REAL honeypot alert has carried
    "fired_on": {"high": set(), "grand": set()},   # techniques launched per dam
    "active_attack": None,
    "started": time.time(),
    # D4 attack-state layer — built ONLY from the runner's real FIRING/DONE/RESTORE
    # lines and the real detector alert logs (nothing scripted here).
    "attack": None,                                # the live attack record, or None
    "history": collections.deque(maxlen=20),       # finished attack records, newest first
    "restore": None,                               # last engineering-workstation restore
    "pd_last": None,                               # last Physics Detector alert {ts,text,rx}
}
ATTR_GRACE = 3.0     # s after DONE during which alerts still belong to that attack
LIE_ON, LIE_OFF = 3.0, 1.5   # % gap true-vs-reported that opens / closes a view-lie episode
SRC_RE = re.compile(r"src=(\d+\.\d+\.\d+\.\d+)")
KV_RE = re.compile(r"(\w+)=(\S+)")

# Which detector (if any) catches each technique — the fixed, measured mapping
# from the MVP 8 evaluation. Recon (reads) is caught by nothing: honestly missed.
DETECTOR_FOR = {
    "T0855": "ids", "T0836": "ids", "T0831": "ids", "T0878": "ids",  # writes (T0878=A5 alarm-suppress write)
    "T0832": "pd",                                                    # forged view
}
RECON = {"T0846", "T0888", "T0801"}


MW_HIST = {}        # dam key -> deque of (t, MW) for the 30 s delivered average
MW_WINDOW = 30.0


def _derive(dam, prev, key=None):
    """Add derived generation + region state to a dam snapshot (from real level)."""
    lvl = dam.get("true")
    if lvl is None:
        return dam
    spilled_ever = prev.get("spilled_ever", False) or lvl >= SPILL_LEVEL
    # generation unit: latching high-high trip; a spill is terminal (station lost)
    gen_avail = prev.get("gen_avail", True)
    if spilled_ever:
        gen_avail = False
    elif gen_avail and lvl >= DANGER_LEVEL:
        gen_avail = False
    elif (not gen_avail) and lvl < GEN_RESET:
        gen_avail = True
    dam["spilled_ever"] = spilled_ever
    dam["gen_avail"] = gen_avail
    dam["region_impact"] = spilled_ever
    dam["peak"] = max(prev.get("peak", 0.0), lvl)
    dam["lie"] = _lie(dam, prev.get("lie"))
    # D5 grid impact: REAL transition times (when the unit was lost, when the
    # reservoir overtopped) + the delivered MW averaged over the last 30 s (reg 11).
    now = time.time()
    dam["spill_t"] = prev.get("spill_t") or (now if spilled_ever else None)
    if not gen_avail:
        dam["gen_lost_t"] = prev.get("gen_lost_t") if not prev.get("gen_avail", True) else now
    else:
        dam["gen_lost_t"] = None
    if key is not None and dam.get("gen_mw") is not None:
        h = MW_HIST.setdefault(key, collections.deque())
        h.append((now, dam["gen_mw"]))
        while h and now - h[0][0] > MW_WINDOW:
            h.popleft()
        dam["gen_mw_avg"] = sum(v for _, v in h) / len(h)
    return dam


def _lie(dam, ep):
    """Track a Manipulation-of-View episode from the REAL registers: the gap between
    the true level (reg 0) and what the operator's HMI is fed (reg 5)."""
    gap = dam["true"] - dam["reported"]
    now = time.time()
    ep = dict(ep) if ep else {"active": False}
    if not ep["active"] and abs(gap) >= LIE_ON:
        ep = {"active": True, "started": now, "rep_start": dam["reported"],
              "true_start": dam["true"], "true_peak": dam["true"], "gap_peak": gap,
              "ended": None, "below_since": None}
    elif ep["active"]:
        ep["true_peak"] = max(ep["true_peak"], dam["true"])
        if abs(gap) > abs(ep["gap_peak"]):
            ep["gap_peak"] = gap
        if abs(gap) < LIE_OFF:
            ep["below_since"] = ep.get("below_since") or now
            if now - ep["below_since"] >= 1.0:          # closed for 1 s -> episode over
                ep["active"], ep["ended"] = False, ep["below_since"]
        else:
            ep["below_since"] = None
    ep["gap"] = gap
    return ep


def _poll_dam(client, port):
    try:
        if not client.connected:
            client.connect()
        rr = client.read_holding_registers(address=0, count=14, device_id=1)
        if rr.isError():
            return None
        r = rr.registers
        d = {"true": r[0] / 10.0, "reported": r[5] / 10.0, "pump": r[1],
             "gate": r[2], "inhibit": r[6], "online": True,
             # control parameters (Attack 1 target) — for the architecture view
             "sp_low": r[3] / 10.0, "sp_high": r[4] / 10.0}
        if len(r) >= 14:  # D1 read-only field / engineering telemetry (regs 7-13)
            d.update({"river": r[7] / 10.0, "gate_fb": r[8], "limits": r[9],
                      "turbine": r[10] / 10.0, "gen_mw": r[11] / 10.0,
                      "elev_m": r[12] / 10.0, "outflow": r[13] / 10.0})
        return d
    except Exception:
        return None


def poller():
    if ModbusTcpClient is None:
        return
    ch = ModbusTcpClient("127.0.0.1", port=HIGH_PORT, timeout=1.0)
    cg = ModbusTcpClient("127.0.0.1", port=GRAND_PORT, timeout=1.0)
    cs = ModbusTcpClient("127.0.0.1", port=SAFETY_PORT, timeout=1.0)
    while True:
        high = _poll_dam(ch, HIGH_PORT)
        grand = _poll_dam(cg, GRAND_PORT)
        sis_trip = None
        try:
            if not cs.connected:
                cs.connect()
            rs = cs.read_holding_registers(address=0, count=2, device_id=1)
            if not rs.isError():
                sis_trip = rs.registers[1] != 0
        except Exception:
            sis_trip = None
        with LOCK:
            if high:
                high = _derive(high, STATE["high"], "high")
                high["sis_trip"] = sis_trip
                STATE["high"] = high
            else:
                STATE["high"] = {**STATE["high"], "online": False}
            if grand:
                grand = _derive(grand, STATE["grand"], "grand")
                STATE["grand"] = grand
            else:
                STATE["grand"] = {**STATE["grand"], "online": False}
            # D6: real plant outcome during the live attack window (target dam)
            rec = _owning_attack(time.time())
            if rec is not None:
                d = STATE.get(rec.get("target") or "", {})
                if d.get("true") is not None and d.get("online", True):
                    rec["peak"] = max(rec.get("peak") or 0.0, d["true"])
                    rec["spilled"] = rec.get("spilled", False) or d["true"] >= SPILL_LEVEL
        time.sleep(0.2)


def _tail(path, on_line):
    """Follow a growing file, calling on_line(text) for each new line."""
    while not os.path.exists(path):
        time.sleep(0.3)
    with open(path, "r", errors="replace") as f:
        f.seek(0, os.SEEK_END)
        while True:
            line = f.readline()
            if not line:
                time.sleep(0.2)
                continue
            on_line(line.rstrip("\n"))


def _alert_tailer(path, source, severity, flag=None):
    seen = collections.deque(maxlen=12)

    def on_line(line):
        if "ALERT" not in line and "SIS TRIP" not in line:
            return
        techs = TECH_RE.findall(line)
        m = TS_RE.search(line)
        ts = m.group(1) if m else time.strftime("%H:%M:%S")
        # Collapse the loopback double-count AND the per-write flood into one feed
        # entry per source+technique-set per second (the alert number is dropped).
        key = (source, ts, tuple(techs))
        if key in seen:
            return
        seen.append(key)
        with LOCK:
            if flag:
                STATE[flag] = True   # this detector has fired at least once
            rec = _owning_attack(time.time())
            if rec is not None:      # tie this real alert to the attack it fell inside
                rec["alerts"][source] = rec["alerts"].get(source, 0) + 1
                rec["first_alert"].setdefault(source, round(time.time() - rec["started"], 1))
                for ip in SRC_RE.findall(line):
                    if ip not in rec["observed_src"]:
                        rec["observed_src"].append(ip)
            if source == "Honeypot":
                STATE["hp_techs"].update(techs)
            if source == "Physics Detector":
                STATE["pd_last"] = {"ts": ts, "text": _clean(line), "rx": time.time()}
            STATE["alerts"].appendleft({
                "source": source, "severity": severity, "ts": ts,
                "techniques": techs, "text": _clean(line),
                "rx": time.time(),
            })
    _tail(path, on_line)


def _clean(line):
    line = TS_RE.sub("", line).strip()
    return re.sub(r"\s+", " ", line)[:160]


def _owning_attack(now):
    """The attack record a detector alert arriving at `now` belongs to (caller holds LOCK)."""
    if STATE["attack"] is not None:
        return STATE["attack"]
    if STATE["history"]:
        last = STATE["history"][0]
        if last.get("stopped") and now - last["stopped"] <= ATTR_GRACE:
            return last
    return None


def _attack_tailer(path):
    def on_line(line):
        parts = line.split()
        if len(parts) < 2:
            return
        techs = TECH_RE.findall(line)
        kv = dict(KV_RE.findall(line))
        m = TS_RE.search(line)
        hms = m.group(1) if m else time.strftime("%H:%M:%S")
        try:
            t = float(kv.get("t", ""))
        except ValueError:
            t = time.time()                 # older runner without t=: time we saw it
        with LOCK:
            if "FIRING" in line:
                STATE["firing"] = set(techs)
                STATE["ever_fired"].update(techs)
                if kv.get("target") in STATE["fired_on"]:
                    STATE["fired_on"][kv["target"]].update(techs)
                m = re.search(r"FIRING\s+(\S+)", line)
                STATE["active_attack"] = m.group(1) if m else None
                if STATE["attack"] is not None:          # unterminated previous record
                    STATE["history"].appendleft(STATE["attack"])
                STATE["attack"] = {
                    "name": STATE["active_attack"], "target": kv.get("target"),
                    "techniques": techs, "src": kv.get("src"),
                    "started": t, "started_hms": hms, "stopped": None, "stopped_hms": None,
                    "rc": None, "alerts": {}, "first_alert": {}, "observed_src": [],
                }
            elif "DONE" in line:
                STATE["firing"] = set()
                STATE["active_attack"] = None
                rec = STATE["attack"]
                if rec is not None:
                    rec["stopped"], rec["stopped_hms"], rec["rc"] = t, hms, kv.get("rc")
                    STATE["history"].appendleft(rec)
                    STATE["attack"] = None
            elif "RESTORE" in line:
                STATE["restore"] = {"target": kv.get("target"), "by": kv.get("by"),
                                    "level": kv.get("level"), "t": t, "hms": hms}
            elif "IDLE" in line:
                STATE["firing"] = set()
                STATE["active_attack"] = None
    _tail(path, on_line)


def _coverage():
    """Per-technique status for HIGH (defended) plus the GRAND contrast.
    Recon techniques count as detected ONLY if a real honeypot alert carried
    that technique id (D7); writes/view use the fixed IDS/PD mapping (MVP 10)."""
    firing = STATE["firing"]
    fired_h, fired_g = STATE["fired_on"]["high"], STATE["fired_on"]["grand"]
    a = STATE["attack"]
    live_dam = a.get("target") if a else None
    out = []
    for tid, name, stage in TECHNIQUES:
        if tid in firing and live_dam == "high":
            status = "firing"                 # the attack using it is live now
        elif tid not in fired_h:
            status = "idle"                   # not launched at HIGH yet this session
        elif tid in RECON:
            status = "detected" if tid in STATE["hp_techs"] else "missed"
        else:
            det = DETECTOR_FOR.get(tid)
            has = STATE["ids_fired"] if det == "ids" else STATE["pd_fired"]
            status = "detected" if has else "missed"
        # GRAND has no detectors and no honeypot: anything launched there is missed
        grand = ("firing" if (tid in firing and live_dam == "grand")
                 else "missed" if tid in fired_g else "idle")
        out.append({"id": tid, "name": name, "stage": stage, "status": status,
                    "grand": grand})
    return out


def _rec_out(r):
    if r is None:
        return None
    out = dict(r)
    out["alerts"] = dict(r["alerts"])
    out["first_alert"] = dict(r["first_alert"])
    out["observed_src"] = list(r["observed_src"])
    return out


def snapshot():
    with LOCK:
        return {
            "high": {k: v for k, v in STATE["high"].items() if k != "spilled_ever"},
            "grand": {k: v for k, v in STATE["grand"].items() if k != "spilled_ever"},
            "alerts": list(STATE["alerts"]),
            "coverage": _coverage(),
            "active_attack": STATE["active_attack"],
            "attack": _rec_out(STATE["attack"]),
            "history": [_rec_out(r) for r in STATE["history"]],
            "restore": STATE["restore"],
            "pd_last": STATE["pd_last"],
            "thresholds": {"band_low": BAND_LOW, "band_high": BAND_HIGH,
                           "danger": DANGER_LEVEL, "spill": SPILL_LEVEL},
            "uptime": time.time() - STATE["started"],
            "t": time.time(),
        }


@app.route("/")
def index():
    return render_template("index.html")


@app.route("/api/mvp8")
def mvp8():
    """D6: the committed 90-trial aggregate (data/mvp8_results.json), served as-is."""
    import json
    path = os.path.join(ROOT, "data", "mvp8_results.json")
    try:
        with open(path) as f:
            return app.response_class(f.read(), mimetype="application/json")
    except OSError:
        return app.response_class(json.dumps([]), mimetype="application/json")


@app.route("/stream")
def stream():
    @stream_with_context
    def gen():
        import json
        while True:
            yield "data: %s\n\n" % json.dumps(snapshot())
            time.sleep(0.25)
    return Response(gen(), mimetype="text/event-stream",
                    headers={"Cache-Control": "no-cache",
                             "X-Accel-Buffering": "no"})


def start_threads():
    os.makedirs(LOGDIR, exist_ok=True)
    threading.Thread(target=poller, daemon=True).start()
    threading.Thread(target=_alert_tailer,
                     args=(os.path.join(LOGDIR, "ids.log"), "IDS", "warning", "ids_fired"),
                     daemon=True).start()
    threading.Thread(target=_alert_tailer,
                     args=(os.path.join(LOGDIR, "pd.log"), "Physics Detector", "warning", "pd_fired"),
                     daemon=True).start()
    threading.Thread(target=_alert_tailer,
                     args=(os.path.join(LOGDIR, "sis.log"), "SIS", "info"),
                     daemon=True).start()
    threading.Thread(target=_alert_tailer,
                     args=(os.path.join(LOGDIR, "hp.log"), "Honeypot", "warning"),
                     daemon=True).start()
    threading.Thread(target=_attack_tailer,
                     args=(os.path.join(LOGDIR, "attack.log"),), daemon=True).start()


def main():
    ap = argparse.ArgumentParser(description="HIGH DAM live dashboard (backend).")
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8080)
    args = ap.parse_args()
    start_threads()
    print("HIGH DAM dashboard on http://%s:%d" % (args.host, args.port), flush=True)
    app.run(host=args.host, port=args.port, threaded=True, debug=False)


if __name__ == "__main__":
    main()
