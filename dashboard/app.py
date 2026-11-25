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
    ("T0878", "Inhibit Response Function", "inhibit"),
]
TS_RE = re.compile(r"\[(\d{2}:\d{2}:\d{2})\]")
TECH_RE = re.compile(r"T\d{4}")

app = Flask(__name__)

LOCK = threading.Lock()
STATE = {
    "high": {}, "grand": {},
    "alerts": collections.deque(maxlen=60),
    "detected": set(),      # technique ids a detector has flagged
    "ever_fired": set(),    # technique ids seen launched
    "firing": set(),        # technique ids of the currently-active attack
    "active_attack": None,
    "started": time.time(),
}


def _derive(dam, prev):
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
    return dam


def _poll_dam(client, port):
    try:
        if not client.connected:
            client.connect()
        rr = client.read_holding_registers(address=0, count=7, device_id=1)
        if rr.isError():
            return None
        r = rr.registers
        return {"true": r[0] / 10.0, "reported": r[5] / 10.0, "pump": r[1],
                "gate": r[2], "inhibit": r[6], "online": True}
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
                high = _derive(high, STATE["high"])
                high["sis_trip"] = sis_trip
                STATE["high"] = high
            else:
                STATE["high"] = {**STATE["high"], "online": False}
            if grand:
                grand = _derive(grand, STATE["grand"])
                STATE["grand"] = grand
            else:
                STATE["grand"] = {**STATE["grand"], "online": False}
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


def _alert_tailer(path, source, severity):
    seen = collections.deque(maxlen=40)

    def on_line(line):
        if "ALERT" not in line and "SIS TRIP" not in line:
            return
        techs = TECH_RE.findall(line)
        m = TS_RE.search(line)
        ts = m.group(1) if m else time.strftime("%H:%M:%S")
        # de-duplicate the loopback double-count: same source+techniques+second
        key = (source, ts, tuple(techs), line.split("ALERT")[-1][:24])
        if key in seen:
            return
        seen.append(key)
        with LOCK:
            STATE["detected"].update(techs)
            # Credit the technique(s) currently being launched: e.g. the IDS tags
            # the reg-6 inhibit write with its generic write set, not T0878, but
            # the inhibit IS the write it just flagged — so a detection during an
            # active attack marks that attack's technique detected too.
            STATE["detected"].update(STATE["firing"])
            STATE["alerts"].appendleft({
                "source": source, "severity": severity, "ts": ts,
                "techniques": techs, "text": _clean(line),
                "rx": time.time(),
            })
    _tail(path, on_line)


def _clean(line):
    line = TS_RE.sub("", line).strip()
    return re.sub(r"\s+", " ", line)[:160]


def _attack_tailer(path):
    def on_line(line):
        parts = line.split()
        if len(parts) < 2:
            return
        kind = parts[1] if len(parts) > 1 else ""
        techs = TECH_RE.findall(line)
        with LOCK:
            if "FIRING" in line:
                STATE["firing"] = set(techs)
                STATE["ever_fired"].update(techs)
                m = re.search(r"FIRING\s+(\S+)", line)
                STATE["active_attack"] = m.group(1) if m else None
            elif "DONE" in line or "IDLE" in line:
                STATE["firing"] = set()
                STATE["active_attack"] = None
    _tail(path, on_line)


def _coverage():
    det = STATE["detected"]
    firing = STATE["firing"]
    fired = STATE["ever_fired"]
    out = []
    for tid, name, stage in TECHNIQUES:
        if tid in det:
            status = "detected"
        elif tid in firing:
            status = "firing"
        elif tid in fired:
            status = "missed"
        else:
            status = "idle"
        out.append({"id": tid, "name": name, "stage": stage, "status": status})
    return out


def snapshot():
    with LOCK:
        return {
            "high": {k: v for k, v in STATE["high"].items() if k != "spilled_ever"},
            "grand": {k: v for k, v in STATE["grand"].items() if k != "spilled_ever"},
            "alerts": list(STATE["alerts"]),
            "coverage": _coverage(),
            "active_attack": STATE["active_attack"],
            "thresholds": {"band_low": BAND_LOW, "band_high": BAND_HIGH,
                           "danger": DANGER_LEVEL, "spill": SPILL_LEVEL},
            "uptime": time.time() - STATE["started"],
            "t": time.time(),
        }


@app.route("/")
def index():
    return render_template("index.html")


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
                     args=(os.path.join(LOGDIR, "ids.log"), "IDS", "warning"),
                     daemon=True).start()
    threading.Thread(target=_alert_tailer,
                     args=(os.path.join(LOGDIR, "pd.log"), "Physics Detector", "warning"),
                     daemon=True).start()
    threading.Thread(target=_alert_tailer,
                     args=(os.path.join(LOGDIR, "sis.log"), "SIS", "info"),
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
