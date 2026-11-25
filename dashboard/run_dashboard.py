#!/usr/bin/env python3
"""
HIGH DAM — live dashboard launcher (ONE command for the whole scenario).

Starts, on localhost, the complete live testbed and the web dashboard:
  * HIGH DAM  (defended)   control :5020  + isolated SIS channel :5021
  * GRAND DAM (undefended) control :5030
  * defenses on HIGH DAM:  independent SIS, Physics Detector, Modbus IDS (sudo)
  * the attack-scenario driver (real attacks on a timed loop)
  * the Flask + SSE dashboard                http://127.0.0.1:8080

All panels read real data (live Modbus registers + the real detector logs).
Ctrl+C tears everything down. Generic, fictional, isolated educational testbed.

    ./dashboard/run_dashboard.py
    ./dashboard/run_dashboard.py --no-ids     # skip the sudo Scapy IDS
    ./dashboard/run_dashboard.py --port 9000  # dashboard on another port
"""

from __future__ import annotations

import argparse
import os
import signal
import socket
import subprocess
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PY = sys.executable
HIGH_PORT, SAFETY_PORT, GRAND_PORT = 5020, 5021, 5030
LOGDIR = os.path.join(ROOT, "dashboard", "_run")

PROCS = []


def launch(cmd, logname, sudo=False):
    os.makedirs(LOGDIR, exist_ok=True)
    f = open(os.path.join(LOGDIR, logname), "w")
    full = (["sudo", "-n"] if sudo else []) + cmd
    p = subprocess.Popen(full, cwd=ROOT, stdout=f, stderr=subprocess.STDOUT)
    PROCS.append((p, f, sudo))
    return p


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
                "defense/physics_detector.py", "dashboard/attack_scenario.py"):
        subprocess.call(["pkill", "-f", pat],
                        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    subprocess.call(["sudo", "-n", "pkill", "-f", "defense/modbus_ids.py"],
                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    time.sleep(1.0)


def teardown(*_):
    print("\n[dashboard] shutting down...", flush=True)
    for p, f, sudo in PROCS:
        if p.poll() is None:
            try:
                p.send_signal(signal.SIGINT)
            except OSError:
                pass
    time.sleep(1.0)
    for p, f, sudo in PROCS:
        if p.poll() is None:
            if sudo:
                subprocess.call(["sudo", "-n", "kill", str(p.pid)],
                                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            else:
                p.terminate()
    cleanup_ports()
    for p, f, sudo in PROCS:
        try:
            f.close()
        except OSError:
            pass
    sys.exit(0)


def main():
    ap = argparse.ArgumentParser(description="Launch the HIGH DAM live dashboard.")
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8080, help="dashboard HTTP port")
    ap.add_argument("--no-ids", action="store_true",
                    help="skip the Scapy Modbus IDS (avoids sudo)")
    ap.add_argument("--no-attacks", action="store_true",
                    help="run the testbed without the attack-scenario loop")
    args = ap.parse_args()

    print("=" * 66)
    print(" HIGH DAM — live operations dashboard")
    print("=" * 66)
    cleanup_ports()

    print(" starting HIGH DAM (:%d) + SIS channel (:%d)..." % (HIGH_PORT, SAFETY_PORT))
    launch([PY, "high_dam.py", "--port", str(HIGH_PORT),
            "--safety-port", str(SAFETY_PORT), "--dt", "0.1"], "dam_high.log")
    print(" starting GRAND DAM (:%d)..." % GRAND_PORT)
    launch([PY, "grand_dam.py", "--port", str(GRAND_PORT), "--dt", "0.1"], "dam_grand.log")
    if not (wait_port(HIGH_PORT) and wait_port(GRAND_PORT) and wait_port(SAFETY_PORT)):
        print(" [!] dams did not come up", file=sys.stderr)
        teardown()

    print(" starting independent SIS, Physics Detector" +
          ("" if args.no_ids else ", Modbus IDS (sudo)") + "...")
    launch([PY, "defense/sis.py", "--port", str(SAFETY_PORT)], "sis.log")
    launch([PY, "defense/physics_detector.py", "--host", "127.0.0.1",
            "--port", str(HIGH_PORT), "--log", os.path.join(LOGDIR, "pd.log")],
           "pd_stdout.log")
    if not args.no_ids:
        ids_ok = launch([PY, "defense/modbus_ids.py", "--iface", "lo",
                         "--port", str(HIGH_PORT),
                         "--log", os.path.join(LOGDIR, "ids.log")],
                        "ids_stdout.log", sudo=True)
    if not args.no_attacks:
        print(" starting attack-scenario loop...")
        launch([PY, "dashboard/attack_scenario.py", "--high-port", str(HIGH_PORT),
                "--grand-port", str(GRAND_PORT), "--logdir", LOGDIR],
               "attack_scenario.log")

    signal.signal(signal.SIGINT, teardown)
    signal.signal(signal.SIGTERM, teardown)

    # Launch the Flask app in-process (so it reads the same env/logdir).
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
        dash_app.app.run(host=args.host, port=args.port, threaded=True, debug=False,
                         use_reloader=False)
    finally:
        teardown()


if __name__ == "__main__":
    main()
