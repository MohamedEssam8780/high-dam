#!/usr/bin/env python3
"""
MVP 8 metrics — IDS detection probe (real Scapy sniff, de-duplicated).

A thin, timing-precise wrapper around the exact detection rule of
defense/modbus_ids.py: a WRITE function code arriving at the PLC port from a
source that is not on the allow-list is an unauthorized write (T0831/T0836/
T0855). This probe exists only so the metrics harness can measure detection
*latency* precisely and handle the loopback double-count — it does not change
the IDS logic.

Loopback double-count fix: sniffing on `lo` delivers each TCP segment twice.
We de-duplicate on (src port, TCP sequence number, payload length), so each
real Modbus request is counted once. (On a real two-VM path you sniff ens33 and
no de-dup is needed; see --iface.)

On every (de-duplicated) unauthorized write it appends the wall-clock epoch
(seconds, float) to --out, one per line. The harness reads min() as the first-
alert time. Requires root for raw sniffing.

    sudo venv/bin/python metrics/ids_probe.py --out /tmp/ids.txt --timeout 20
"""

from __future__ import annotations

import argparse
import sys
import time

from scapy.all import IP, TCP, sniff

WRITE_FCS = {5, 6, 15, 16, 22, 23}  # same set as defense/modbus_ids.py


def main() -> int:
    ap = argparse.ArgumentParser(description="IDS detection probe (metrics).")
    ap.add_argument("--iface", default="lo", help="interface to sniff")
    ap.add_argument("--port", type=int, default=5020, help="PLC Modbus/TCP port")
    ap.add_argument("--allow", default="",
                    help="comma-separated allow-listed source IPs")
    ap.add_argument("--out", required=True, help="append alert epochs here")
    ap.add_argument("--timeout", type=float, default=20.0,
                    help="stop sniffing after this many seconds")
    ap.add_argument("--dedup", default="true",
                    help="de-duplicate loopback double-count (true/false)")
    args = ap.parse_args()

    allow = set(ip.strip() for ip in args.allow.split(",") if ip.strip())
    dedup = args.dedup.lower() != "false"
    seen = set()
    # start fresh so a stale file never leaks across trials
    open(args.out, "w").close()

    def handle(pkt):
        if not (pkt.haslayer(TCP) and pkt.haslayer(IP)):
            return
        tcp = pkt[TCP]
        if tcp.dport != args.port:        # only client -> PLC requests
            return
        payload = bytes(tcp.payload)
        if len(payload) < 8:              # no Modbus PDU (bare ACK)
            return
        if dedup:
            key = (int(tcp.sport), int(tcp.seq), len(payload))
            if key in seen:
                return
            seen.add(key)
        fc = payload[7]
        src = pkt[IP].src
        if fc in WRITE_FCS and src not in allow:
            with open(args.out, "a") as f:
                f.write("%.6f\n" % time.time())

    print("[ids_probe] sniffing %s tcp port %d (dedup=%s) for %.0fs"
          % (args.iface, args.port, dedup, args.timeout), flush=True)
    try:
        sniff(iface=args.iface, filter="tcp port %d" % args.port,
              prn=handle, store=False, timeout=args.timeout)
    except PermissionError:
        print("[ids_probe] need root for raw sniffing", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
