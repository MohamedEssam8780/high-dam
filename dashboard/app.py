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

import json as _json
import subprocess

from flask import (Flask, Response, render_template, request,
                   stream_with_context)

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
    # A3 per-event attribution: a technique is "detected" on a dam ONLY via a real
    # alert tied to an attack that used it, inside that attack's window. Each value
    # is the first such event: {scenario, attack_id, detector, latency, ts}.
    "detected_techs": {"high": {}, "grand": {}},
    "events": collections.deque(maxlen=200),       # structured detection events (audit trail)
    "active_attack": None,
    "started": time.time(),
    # C5 operating mode: demo (auto scenario) | manual (user triggers) | monitoring
    "mode": os.environ.get("HD_MODE", "demo"),
    # C4 data freshness: epoch of the last successful poll per channel
    "last_poll": {"high": None, "grand": None, "safety": None},
    # D attack console: the single user-launched attack/campaign, or None
    "console": None,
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

# Which detector CAN catch each technique — the fixed, measured mapping from the
# MVP 8 evaluation. A technique is only ever credited "detected" when a REAL alert
# from exactly this detector is attributed to an attack that used the technique,
# inside that attack's own window (per-event attribution — see A3). Recon (reads)
# is caught only by the honeypot ("hp"); nothing else flags it.
DETECTOR_FOR = {
    "T0855": "ids", "T0836": "ids", "T0831": "ids",   # writes -> Modbus IDS
    "T0832": "pd",                                     # forged view -> Physics Detector
    "T0878": "am",                                     # A5 alarm suppression -> Alarm-Integrity monitor
    "T0846": "hp", "T0888": "hp", "T0801": "hp",       # recon -> honeypot only
}
RECON = {"T0846", "T0888", "T0801"}
# Alert-log source label -> detector key used in DETECTOR_FOR. SIS is a preventer,
# not a detector, so it maps to nothing and can never credit a technique.
SRC2DET = {"IDS": "ids", "Physics Detector": "pd", "Honeypot": "hp",
           "Alarm Monitor": "am"}
# attack-name prefix -> short attack id, for per-event attribution records.
ATTACK_ID = {"recon": "recon", "attack1": "a1", "attack2": "a2", "attack3": "a3",
             "attack4": "a4", "attack5": "a5"}


def _attack_id(name):
    for pre, aid in ATTACK_ID.items():
        if name and name.startswith(pre):
            return aid
    return name or "?"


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
        # F1: read the danger alarm (reg 16) on its OWN — a 0..16 span would hit
        # the honeytoken tail (regs 14-15) and trip the honeypot.
        try:
            ra = client.read_holding_registers(address=16, count=1, device_id=1)
            if not ra.isError():
                d["alarm"] = ra.registers[0]
                d["alarm_suppressed"] = (d["true"] >= DANGER_LEVEL and d["alarm"] == 0)
        except Exception:
            pass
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
        now_poll = time.time()
        with LOCK:
            if high:
                high = _derive(high, STATE["high"], "high")
                high["sis_trip"] = sis_trip
                STATE["high"] = high
                STATE["last_poll"]["high"] = now_poll
            else:
                STATE["high"] = {**STATE["high"], "online": False}
            if grand:
                grand = _derive(grand, STATE["grand"], "grand")
                STATE["grand"] = grand
                STATE["last_poll"]["grand"] = now_poll
            else:
                STATE["grand"] = {**STATE["grand"], "online": False}
            if sis_trip is not None:
                STATE["last_poll"]["safety"] = now_poll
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


def handle_alert_line(line, source, severity, flag=None, seen=None):
    """Process one detector-log line. Module-level so tests can drive it directly.
    `seen` is a per-tailer dedupe deque; pass one to suppress repeats."""
    if "ALERT" not in line and "SIS TRIP" not in line:
        return
    techs = TECH_RE.findall(line)
    m = TS_RE.search(line)
    ts = m.group(1) if m else time.strftime("%H:%M:%S")
    # Collapse the loopback double-count AND the per-write flood into one feed
    # entry per source+technique-set per second (the alert number is dropped).
    key = (source, ts, tuple(techs))
    if seen is not None:
        if key in seen:
            return
        seen.append(key)
    with LOCK:
        if flag:
            STATE[flag] = True   # this detector has fired at least once
        rec = _owning_attack(time.time())
        if rec is not None:      # tie this real alert to the attack it fell inside
            rec["alerts"][source] = rec["alerts"].get(source, 0) + 1
            lat = round(time.time() - rec["started"], 1)
            rec["first_alert"].setdefault(source, lat)
            for ip in SRC_RE.findall(line):
                if ip not in rec["observed_src"]:
                    rec["observed_src"].append(ip)
            # A3: credit ONLY the techniques this attack used that THIS detector
            # is the right one for — a genuine per-event (scenario/attack/
            # technique/detector/timestamp) attribution, never a session flag.
            det = SRC2DET.get(source)
            dam = rec.get("target")
            if det and dam in STATE["detected_techs"]:
                for tid in rec.get("techniques", []):
                    if DETECTOR_FOR.get(tid) != det:
                        continue
                    ev = {"scenario": rec.get("name"),
                          "attack_id": _attack_id(rec.get("name")),
                          "technique": tid, "detector": source,
                          "dam": dam, "latency": lat, "ts": ts}
                    STATE["events"].appendleft(ev)
                    STATE["detected_techs"][dam].setdefault(tid, ev)
        if source == "Honeypot":
            STATE["hp_techs"].update(techs)
        if source == "Physics Detector":
            STATE["pd_last"] = {"ts": ts, "text": _clean(line), "rx": time.time()}
        STATE["alerts"].appendleft({
            "source": source, "severity": severity, "ts": ts,
            "techniques": techs, "text": _clean(line),
            "rx": time.time(),
        })


def _alert_tailer(path, source, severity, flag=None):
    seen = collections.deque(maxlen=12)
    _tail(path, lambda line: handle_alert_line(line, source, severity, flag, seen))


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


def handle_attack_line(line):
    """Process one attack.log line. Module-level so tests can drive it directly."""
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


def _attack_tailer(path):
    _tail(path, handle_attack_line)


def _coverage():
    """Per-technique status for HIGH (defended) plus the GRAND contrast.

    A3 — per-event attribution: a technique is "detected" ONLY when a real alert
    from the right detector was tied to an attack that used the technique, inside
    that attack's window (STATE["detected_techs"], populated in _alert_tailer).
    No session-wide ever-fired flag is consulted, so e.g. T0836/A4 is never
    credited just because the IDS fired earlier for A1 — the crediting alert must
    belong to an attack instance that actually used the technique."""
    firing = STATE["firing"]
    fired_h, fired_g = STATE["fired_on"]["high"], STATE["fired_on"]["grand"]
    det_h, det_g = STATE["detected_techs"]["high"], STATE["detected_techs"]["grand"]
    a = STATE["attack"]
    live_dam = a.get("target") if a else None
    out = []
    for tid, name, stage in TECHNIQUES:
        ev = det_h.get(tid)
        if tid in firing and live_dam == "high" and not ev:
            status = "firing"                 # the attack using it is live now
        elif ev:
            status = "detected"               # a real attributed alert exists
        elif tid in fired_h:
            status = "missed"                 # launched at HIGH, no attributed alert
        else:
            status = "idle"                   # not launched at HIGH yet this session
        # GRAND has no detectors and no honeypot: anything launched there is missed
        grand = ("firing" if (tid in firing and live_dam == "grand")
                 else "detected" if tid in det_g
                 else "missed" if tid in fired_g else "idle")
        row = {"id": tid, "name": name, "stage": stage, "status": status,
               "grand": grand}
        if ev:
            row["by"] = {"detector": ev["detector"], "attack_id": ev["attack_id"],
                         "latency": ev["latency"], "ts": ev["ts"]}
        out.append(row)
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
            "detected_events": list(STATE["events"])[:40],   # A3 per-event audit trail
            "mode": STATE["mode"],                           # C5
            "console": _console_out(),                       # D attack console
            "freshness": _freshness(),                       # C4 data freshness
            "thresholds": {"band_low": BAND_LOW, "band_high": BAND_HIGH,
                           "danger": DANGER_LEVEL, "spill": SPILL_LEVEL},
            "uptime": time.time() - STATE["started"],
            "t": time.time(),
        }


STALE_AFTER = 2.0   # s without a successful poll before a channel reads "stale"


def _console_out():
    c = STATE["console"]
    if c is None:
        return None
    return {k: v for k, v in c.items() if k != "proc"}


def _freshness():
    now = time.time()
    lp = STATE["last_poll"]
    out = {"now": now, "channels": {}}
    newest = None
    for ch in ("high", "grand", "safety"):
        t = lp.get(ch)
        age = (now - t) if t else None
        out["channels"][ch] = {"last": t, "age": age,
                               "stale": (t is None) or (age > STALE_AFTER)}
        if t and (newest is None or t > newest):
            newest = t
    out["last_update"] = newest
    out["age"] = (now - newest) if newest else None
    return out


# =====================================================================
# C5 modes + D attack console. The console launches the REAL attacker
# scripts and logs FIRING/DONE to the same attack.log the tailer reads,
# so the whole dashboard reacts exactly as it does to the demo scenario
# — nothing here fabricates state. STOP runs the allow-listed 127.0.0.2
# engineering-workstation restore (logged RESTORE, never an attack).
# =====================================================================
PY = sys.executable
HOST = "127.0.0.1"
EWS = "127.0.0.2"
MODES = ("demo", "manual", "monitoring")
# type -> (log-name prefix, script, extra args, techniques)
CONSOLE_ATTACKS = {
    "recon": ("recon", "attacker/recon_read.py", [], ["T0846", "T0888", "T0801"]),
    "a1": ("attack1-unauthorized-write", "attacker/attack1_unauthorized_write.py",
           ["--hold", "9"], ["T0831", "T0836", "T0855"]),
    "a2": ("attack2-manipulation-of-view", "attacker/attack2_manipulation_of_view.py",
           ["--hold", "9"], ["T0832"]),
    "a3": ("attack3-stealth-drift", "attacker/attack3_stealth_drift.py",
           ["--drift", "3.0", "--hold", "16"], ["T0832"]),
    "a4": ("attack4-inhibit-safety", "attacker/attack4_inhibit_safety.py",
           ["--hold", "10"], ["T0836"]),
    "a5": ("attack5-alarm-suppression", "attacker/attack5_alarm_suppression.py",
           ["--hold", "20"], ["T0878"]),
}
CAMPAIGN_STAGES = ["recon", "a1", "a2", "a3", "a4"]
CONSOLE_LOCK = threading.Lock()   # guards the single-attack-at-a-time slot
PORT_FOR = {"high": HIGH_PORT, "grand": GRAND_PORT}


def _attacklog(line):
    path = os.path.join(LOGDIR, "attack.log")
    with open(path, "a") as f:
        f.write("[%s] %s\n" % (time.strftime("%H:%M:%S"), line))


def write_mode_file(mode):
    try:
        with open(os.path.join(LOGDIR, "mode.txt"), "w") as f:
            f.write(mode)
    except OSError:
        pass


def _route_source(port):
    try:
        import socket
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect((HOST, port))
            return s.getsockname()[0]
    except OSError:
        return "unknown"


def _restore(target):
    """Allow-listed engineering-workstation restore (same as attack_scenario)."""
    port = PORT_FOR[target]
    try:
        from pymodbus.client import ModbusTcpClient
    except Exception:  # pragma: no cover
        return
    c = ModbusTcpClient(HOST, port=port, source_address=(EWS, 0), timeout=1.0)
    before = after = None
    try:
        if not c.connect():
            return
        before = c.read_holding_registers(address=0, count=1, device_id=1).registers[0] / 10.0
        c.write_registers(address=3, values=[300, 800], device_id=1)
        c.write_register(address=6, value=0, device_id=1)
        end = time.time() + 20.0
        while time.time() < end:
            after = c.read_holding_registers(address=0, count=1, device_id=1).registers[0] / 10.0
            if after < 60.0:
                break
            time.sleep(0.5)
    except Exception:  # noqa: BLE001
        pass
    finally:
        c.close()
    _attacklog("RESTORE target=%s by=%s level=%s->%s t=%.3f"
               % (target, EWS, before, after, time.time()))


def _run_one(atype, target, cap):
    """Run one real attacker script to completion (or `cap` s); log FIRING/DONE.
    Returns the subprocess return code (or 'timeout')."""
    name, script, extra, techs = CONSOLE_ATTACKS[atype]
    full_name = "%s-%s" % (name, target.upper()) if atype != "recon" else \
                ("recon" if target == "high" else "recon-GRAND")
    port = PORT_FOR[target]
    if not os.path.exists(os.path.join(ROOT, script)):
        _attacklog("FIRING %s target=%s techniques=%s src=%s t=%.3f"
                   % (full_name, target, ",".join(techs), "n/a", time.time()))
        _attacklog("DONE %s t=%.3f rc=unavailable" % (full_name, time.time()))
        return "unavailable"
    src = _route_source(port)
    _attacklog("FIRING %s target=%s techniques=%s src=%s t=%.3f"
               % (full_name, target, ",".join(techs), src, time.time()))
    cmd = [PY, script, HOST, "--port", str(port)] + extra
    rc = "?"
    proc = None
    try:
        proc = subprocess.Popen(cmd, cwd=ROOT, stdout=subprocess.DEVNULL,
                                stderr=subprocess.DEVNULL)
        with LOCK:
            if STATE["console"] is not None:
                STATE["console"]["proc"] = proc
        rc = proc.wait(timeout=cap)
    except subprocess.TimeoutExpired:
        proc.kill()
        rc = "timeout"
    except Exception as e:  # noqa: BLE001
        rc = "error:%s" % e
    _attacklog("DONE %s t=%.3f rc=%s" % (full_name, time.time(), rc))
    if atype != "recon":
        _restore(target)
    return rc


def _console_worker(kind, atype, target):
    """Background worker for a manual launch or a campaign."""
    try:
        if kind == "campaign":
            for stg in CAMPAIGN_STAGES:
                with LOCK:
                    c = STATE["console"]
                    if c is None or c.get("stop"):
                        break
                    c["stage"] = stg
                cap = 20 if stg == "a3" else 14
                _run_one(stg, target, cap)
                time.sleep(1.5)
        else:
            cap = 26 if atype in ("a3", "a5") else 16
            _run_one(atype, target, cap)
    finally:
        with LOCK:
            STATE["console"] = None


def _console_launch(kind, atype, target):
    if target not in PORT_FOR:
        return False, "bad target"
    if kind == "attack" and atype not in CONSOLE_ATTACKS:
        return False, "bad attack type"
    with LOCK:
        if STATE["console"] is not None:
            return False, "an attack is already running"
        STATE["console"] = {"kind": kind, "type": atype, "target": target,
                            "started": time.time(), "stage": None, "stop": False,
                            "proc": None}
    threading.Thread(target=_console_worker, args=(kind, atype, target),
                     daemon=True).start()
    return True, "launched"


def _console_stop():
    with LOCK:
        c = STATE["console"]
        if c is None:
            return False, "nothing running"
        c["stop"] = True
        proc, target = c.get("proc"), c.get("target")
    if proc is not None and proc.poll() is None:
        try:
            proc.kill()
        except OSError:
            pass
    if target:
        threading.Thread(target=_restore, args=(target,), daemon=True).start()
    return True, "stopping"


@app.route("/api/mode", methods=["POST"])
def api_mode():
    mode = (request.get_json(silent=True) or {}).get("mode", "")
    if mode not in MODES:
        return app.response_class(_json.dumps({"ok": False, "error": "bad mode"}),
                                  mimetype="application/json", status=400)
    with LOCK:
        STATE["mode"] = mode
    write_mode_file(mode)
    return app.response_class(_json.dumps({"ok": True, "mode": mode}),
                              mimetype="application/json")


@app.route("/api/attack", methods=["POST"])
def api_attack():
    body = request.get_json(silent=True) or {}
    action = body.get("action")
    with LOCK:
        mode = STATE["mode"]
    if action == "stop":
        ok, msg = _console_stop()
    elif action in ("launch", "campaign"):
        if mode == "monitoring":
            return app.response_class(
                _json.dumps({"ok": False, "error": "monitoring mode never triggers attacks"}),
                mimetype="application/json", status=409)
        if action == "campaign":
            ok, msg = _console_launch("campaign", "campaign", body.get("target", "grand"))
        else:
            ok, msg = _console_launch("attack", body.get("type", ""),
                                      body.get("target", "high"))
    else:
        ok, msg = False, "bad action"
    status = 200 if ok else 409
    return app.response_class(_json.dumps({"ok": ok, "msg": msg}),
                              mimetype="application/json", status=status)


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


@app.route("/api/topology")
def topology():
    """MVP14: the cyber + physical model, generated from crosszone/model.py and crosszone/grid.py at
    request time (read-only). The Architecture view draws zones, assets and conduits ONLY from this, so
    no connection can appear on screen that the model does not contain."""
    import json
    from dataclasses import asdict
    sys.path.insert(0, ROOT)
    from crosszone import model as m, grid as g
    t = m.topology()
    reg = g.REGION_WEST
    out = {
        "zones": [asdict(z) for z in t.zones.values()],
        "assets": [asdict(a) for a in t.assets.values()],
        "conduits": [{"id": k, "zones": list(v)} for k, v in t.conduits.items()],
        "cyber_dependencies": [asdict(e) for e in t.cyber],
        "physical_dependencies": [asdict(e) for e in t.physical],
        "business_dependencies": [asdict(e) for e in t.business],
        "relationships": [asdict(r) for r in t.relationships.values()],
        "configs": {k: {"name": c.name, "blocked_conduits": list(c.blocked_conduits), "monitoring": c.monitoring,
                        "relationship": asdict(c.relationship)} for k, c in m.CONFIGS.items()},
        "grid": {"region": reg.id, "dam_line": {"id": reg.dam_line_id, "cap_mw": reg.dam_line_cap_mw},
                 "reserve_line": {"id": reg.reserve_line_id, "import_mw": reg.reserve_import_mw,
                                  "cap_mw": reg.reserve_line_cap_mw},
                 "substation_caps": reg.caps, "loads": [asdict(l) for l in reg.loads]},
        "simulated": True,
    }
    return app.response_class(json.dumps(out), mimetype="application/json")


@app.route("/api/mvp12")
def mvp12():
    """MVP12 P1: recorded cross-zone + grid-consequence runs, served read-only as-is
    (evidence/MVP12/dashboard_summary.json, written by crosszone/experiments.py)."""
    import json
    path = os.path.join(ROOT, "evidence", "MVP12", "dashboard_summary.json")
    try:
        with open(path) as f:
            return app.response_class(f.read(), mimetype="application/json")
    except OSError:
        return app.response_class(json.dumps({"error": "no MVP12 runs recorded yet: "
                                              "run venv/bin/python crosszone/experiments.py"}),
                                  status=404, mimetype="application/json")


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
    write_mode_file(STATE["mode"])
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
    threading.Thread(target=_alert_tailer,
                     args=(os.path.join(LOGDIR, "alarm.log"), "Alarm Monitor", "warning"),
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
