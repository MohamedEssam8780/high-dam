#!/usr/bin/env python3
"""
HIGH DAM — live dashboard launcher (ONE command for the whole scenario).

Starts, on localhost, the complete live testbed and the web dashboard:
  * HIGH DAM  (defended)   control :5020  + isolated SIS channel :5021
  * GRAND DAM (undefended) control :5030
  * defenses on HIGH DAM:  independent SIS, Physics Detector, Modbus IDS (sudo)
  * the attack-scenario driver (real attacks on a timed loop)
  * the Flask + SSE dashboard                http://127.0.0.1:8080

All panels read real data (live Modbus registers + the real detector logs). A
watchdog restarts any component that exits, so the dashboard stays live for as
long as you leave it running. Ctrl+C tears everything down.

Generic, fictional, isolated educational testbed — not a real facility.

    ./dashboard/run_dashboard.py
    ./dashboard/run_dashboard.py --no-ids     # skip the sudo Scapy IDS + honeypot sensor
    ./dashboard/run_dashboard.py --port 9000  # dashboard on another port
"""

from __future__ import annotations

import os
import sys

# Ensure we run under the project venv (which has flask/pymodbus/scapy/numpy),
# even when launched via the ./ shebang (which resolves to the system python).
# Compare sys.prefix, not the interpreter path: venv/bin/python is usually a
# symlink to the system python3, so realpath(sys.executable) can't tell them apart.
_VENV_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "venv")
_VENV_PY = os.path.join(_VENV_DIR, "bin", "python")
if os.path.exists(_VENV_PY) and os.path.realpath(sys.prefix) != os.path.realpath(_VENV_DIR):
    os.execv(_VENV_PY, [_VENV_PY] + sys.argv)

import argparse
import signal
import socket
import subprocess
import threading
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PY = sys.executable
HIGH_PORT, SAFETY_PORT, GRAND_PORT = 5020, 5021, 5030
LOGDIR = os.path.join(ROOT, "dashboard", "_run")

SPECS = []          # component specs (restartable)
SHUTTING_DOWN = threading.Event()


def spec(name, cmd, log, sudo=False, port=None, restart=True):
    SPECS.append({"name": name, "cmd": cmd, "log": log, "sudo": sudo,
                  "port": port, "restart": restart, "proc": None, "f": None})


def _start(s):
    os.makedirs(LOGDIR, exist_ok=True)
    s["f"] = open(os.path.join(LOGDIR, s["log"]), "a")
    full = (["sudo", "-n"] if s["sudo"] else []) + s["cmd"]
    s["proc"] = subprocess.Popen(full, cwd=ROOT, stdout=s["f"],
                                 stderr=subprocess.STDOUT)
    if s["port"]:
        wait_port(s["port"])


def wait_port(port, timeout=12.0):
    end = time.time() + timeout
    while time.time() < end:
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=0.5):
                return True
        except OSError:
            time.sleep(0.1)
    return False


def cleanup_ports():
    for pat in ("high_dam.py", "grand_dam.py", "defense/sis.py",
                "defense/physics_detector.py", "defense/alarm_monitor.py",
                "dashboard/attack_scenario.py"):
        subprocess.call(["pkill", "-f", pat],
                        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    for pat in ("defense/modbus_ids.py", "defense/honeypot.py"):
        subprocess.call(["sudo", "-n", "pkill", "-f", pat],
                        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    time.sleep(1.0)


def watchdog():
    """Restart any component that exits, so the dashboard stays live."""
    while not SHUTTING_DOWN.is_set():
        time.sleep(3.0)
        if SHUTTING_DOWN.is_set():
            break
        for s in SPECS:
            if not s["restart"] or s["proc"] is None:
                continue
            if s["proc"].poll() is not None:
                print("[watchdog] restarting %s (exited)" % s["name"], flush=True)
                try:
                    _start(s)
                except Exception as e:  # noqa: BLE001
                    print("[watchdog] %s restart failed: %s" % (s["name"], e),
                          flush=True)


def teardown(*_):
    if SHUTTING_DOWN.is_set():
        return
    SHUTTING_DOWN.set()
    print("\n[dashboard] shutting down...", flush=True)
    for s in SPECS:
        p = s["proc"]
        if p and p.poll() is None:
            try:
                p.send_signal(signal.SIGINT)
            except OSError:
                pass
    time.sleep(1.0)
    for s in SPECS:
        p = s["proc"]
        if p and p.poll() is None:
            if s["sudo"]:
                subprocess.call(["sudo", "-n", "kill", str(p.pid)],
                                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            else:
                p.terminate()
    cleanup_ports()
    sys.exit(0)


def main():
    ap = argparse.ArgumentParser(description="Launch the HIGH DAM live dashboard.")
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8080, help="dashboard HTTP port")
    ap.add_argument("--no-ids", action="store_true",
                    help="skip the sudo Scapy sensors (Modbus IDS + honeypot)")
    ap.add_argument("--no-honeypot", action="store_true",
                    help="D7: run without the honeypot sensor (decoys still served)")
    ap.add_argument("--no-attacks", action="store_true",
                    help="run the testbed without the attack-scenario loop")
    args = ap.parse_args()

    print("=" * 66)
    print(" HIGH DAM — live operations dashboard")
    print("=" * 66)
    cleanup_ports()

    pd_log = os.path.join(LOGDIR, "pd.log")
    ids_log = os.path.join(LOGDIR, "ids.log")
    spec("HIGH DAM", [PY, "high_dam.py", "--port", str(HIGH_PORT),
                      "--safety-port", str(SAFETY_PORT), "--dt", "0.1", "--decoy"],
         "dam_high.log", port=HIGH_PORT)
    spec("GRAND DAM", [PY, "grand_dam.py", "--port", str(GRAND_PORT), "--dt", "0.1"],
         "dam_grand.log", port=GRAND_PORT)
    spec("SIS", [PY, "defense/sis.py", "--port", str(SAFETY_PORT)], "sis.log")
    spec("Physics Detector", [PY, "defense/physics_detector.py", "--host",
         "127.0.0.1", "--port", str(HIGH_PORT), "--log", pd_log], "pd_stdout.log")
    spec("Alarm Monitor", [PY, "defense/alarm_monitor.py", "--host", "127.0.0.1",
         "--port", str(HIGH_PORT), "--log", os.path.join(LOGDIR, "alarm.log")],
         "alarm_stdout.log")
    if not args.no_ids:
        spec("Modbus IDS", [PY, "defense/modbus_ids.py", "--iface", "lo", "--port",
             str(HIGH_PORT), "--log", ids_log, "--allow", "127.0.0.2"], "ids_stdout.log", sudo=True)
    if not args.no_ids and not args.no_honeypot:
        spec("Honeypot", [PY, "defense/honeypot.py", "--iface", "lo", "--port",
             str(HIGH_PORT), "--log", os.path.join(LOGDIR, "hp.log")],
             "hp_stdout.log", sudo=True)
    if not args.no_attacks:
        spec("attack scenario", [PY, "dashboard/attack_scenario.py", "--high-port",
             str(HIGH_PORT), "--grand-port", str(GRAND_PORT), "--logdir", LOGDIR],
             "attack_scenario.log")

    print(" starting %d components..." % len(SPECS))
    for s in SPECS:
        _start(s)
    if not (wait_port(HIGH_PORT) and wait_port(GRAND_PORT)):
        print(" [!] dams did not come up", file=sys.stderr)
        teardown()

    signal.signal(signal.SIGINT, teardown)
    signal.signal(signal.SIGTERM, teardown)
    threading.Thread(target=watchdog, daemon=True).start()

    os.environ["HD_HIGH_PORT"] = str(HIGH_PORT)
    os.environ["HD_SAFETY_PORT"] = str(SAFETY_PORT)
    os.environ["HD_GRAND_PORT"] = str(GRAND_PORT)
    os.environ["HD_LOGDIR"] = LOGDIR
    sys.path.insert(0, os.path.join(ROOT, "dashboard"))
    import app as dash_app  # noqa: E402
    dash_app.start_threads()
    print("=" * 66)
    print(" DASHBOARD LIVE  ->  http://%s:%d" % (args.host, args.port))
    print(" (Ctrl+C to stop everything)")
    print("=" * 66, flush=True)
    try:
        dash_app.app.run(host=args.host, port=args.port, threaded=True,
                         debug=False, use_reloader=False)
    finally:
        teardown()


if __name__ == "__main__":
    main()
