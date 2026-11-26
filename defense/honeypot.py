#!/usr/bin/env python3
"""
BLUE TEAM — D7 deception layer: honeypot / honeytoken sensor (HIGH DAM only).

An EARLY-WARNING detector for reconnaissance. HIGH DAM (started with --decoy)
serves bait that no legitimate process ever touches:

  HT-1  decoy unit ids    — any Modbus unit id other than 1 on the control port.
                            Every legitimate client (PLC/HMI poller, Physics
                            Detector, dashboard, engineering workstation) uses
                            unit 1; a unit-id sweep is device discovery.   T0846
  HT-2  decoy block       — holding regs 100..107, a plausible "engineering /
                            maintenance" block (mode, remote override, unlock
                            hash, ...). Reached only by register-map
                            enumeration.                                     T0888
  HT-3  honeytoken tail   — regs 14..15 at the end of the process image. The
                            highest register any legitimate reader polls is 13;
                            a blanket poll of the process image reads them.  T0801

Because nothing legitimate touches them, ANY request that does is an attacker
by definition: zero false positives by construction, no allow-list needed.

This is a passive network sensor (Scapy, like defense/modbus_ids.py): it sees
the real request, its source IP and what it touched. It never answers or
alters traffic — the dam itself serves the decoy values. It alerts on reads AND
writes, which is what makes it catch recon that the write-only IDS misses.

Needs root for raw sniffing. On loopback every packet is captured twice, so
requests are de-duplicated on (src, sport, TCP seq).

    sudo venv/bin/python defense/honeypot.py --iface lo --port 5020 --log hp.log
    sudo venv/bin/python defense/honeypot.py --iface ens33 --port 5020   # two-VM

Generic, fictional, isolated educational testbed — not a real facility.
"""

from __future__ import annotations

import argparse
import collections
import struct
import sys
import time

from scapy.all import IP, TCP, sniff  # noqa: E402

LEGIT_UNIT = 1
DECOY_BASE, DECOY_COUNT = 100, 8          # HT-2 (matches high_dam.DECOY_BASE)
HT_TAIL = (14, 15)                        # HT-3 (matches high_dam R_HT_MAINT/R_HT_FW)

FC_NAMES = {1: "Read Coils", 2: "Read Discrete Inputs", 3: "Read Holding Registers",
            4: "Read Input Registers", 5: "Write Single Coil", 6: "Write Single Register",
            15: "Write Multiple Coils", 16: "Write Multiple Registers",
            23: "Read/Write Multiple Registers"}


def _span(fc, pdu):
    """(start, count) of the holding/input registers a request touches, or None."""
    try:
        if fc in (1, 2, 3, 4, 15, 16, 23):
            start, qty = struct.unpack(">HH", pdu[1:5])
            return start, qty
        if fc in (5, 6):
            (start,) = struct.unpack(">H", pdu[1:3])
            return start, 1
    except struct.error:
        pass
    return None


def _overlap(a0, n, b0, m):
    return a0 < b0 + m and b0 < a0 + n


class Honeypot:
    def __init__(self, port, log_path=None):
        self.port = port
        self.log_path = log_path
        self.alerts = 0
        self.seen = collections.deque(maxlen=4096)

    def _emit(self, line):
        print(line, flush=True)
        if self.log_path:
            with open(self.log_path, "a") as f:
                f.write(line + "\n")

    def handle(self, pkt):
        if not (pkt.haslayer(TCP) and pkt.haslayer(IP)):
            return
        tcp = pkt[TCP]
        if tcp.dport != self.port:                      # client -> PLC requests only
            return
        payload = bytes(tcp.payload)
        if len(payload) < 8:
            return
        key = (pkt[IP].src, tcp.sport, tcp.seq)          # loopback double-capture
        if key in self.seen:
            return
        self.seen.append(key)

        # MBAP: tid(2) proto(2) len(2) unit(1) | PDU: fc(1) ...
        unit, fc = payload[6], payload[7]
        pdu = payload[7:]
        span = _span(fc, pdu)
        hits = []
        if unit != LEGIT_UNIT:
            hits.append(("HT-1 decoy unit id %d (device discovery)" % unit, "T0846"))
        if span and _overlap(span[0], span[1], DECOY_BASE, DECOY_COUNT):
            hits.append(("HT-2 decoy maintenance block %d..%d" % (DECOY_BASE, DECOY_BASE + DECOY_COUNT - 1),
                         "T0888"))
        if span and _overlap(span[0], span[1], HT_TAIL[0], len(HT_TAIL)):
            hits.append(("HT-3 honeytoken regs %d-%d (process-image poll)" % HT_TAIL, "T0801"))
        if not hits:
            return

        self.alerts += 1
        what = "regs %d..%d" % (span[0], span[0] + span[1] - 1) if span else "n/a"
        techs = "/".join(sorted({t for _, t in hits}))
        self._emit("[%s] ALERT #%d  HONEYPOT TOUCHED  src=%s:%d -> %s:%d  unit=%d  FC%d (%s) %s"
                   "  | %s  | high confidence: no legitimate process touches decoys  [%s]"
                   % (time.strftime("%H:%M:%S"), self.alerts, pkt[IP].src, tcp.sport,
                      pkt[IP].dst, self.port, unit, fc, FC_NAMES.get(fc, "?"), what,
                      "; ".join(h for h, _ in hits), techs))


def main():
    ap = argparse.ArgumentParser(description="D7 honeypot / honeytoken sensor (HIGH DAM).")
    ap.add_argument("--iface", default=None, help="interface to sniff (lo, ens33, ...)")
    ap.add_argument("--port", type=int, default=5020, help="HIGH DAM control port")
    ap.add_argument("--log", default=None, help="append alerts to this file")
    args = ap.parse_args()

    hp = Honeypot(args.port, args.log)
    print("=" * 64)
    print(" HONEYPOT sensor — HIGH DAM :%d  (iface %s)" % (args.port, args.iface or "default"))
    print(" honeytokens: unit != %d (T0846) · regs %d..%d (T0888) · regs %d-%d (T0801)"
          % (LEGIT_UNIT, DECOY_BASE, DECOY_BASE + DECOY_COUNT - 1, HT_TAIL[0], HT_TAIL[1]))
    print("=" * 64, flush=True)
    try:
        sniff(iface=args.iface, filter="tcp dst port %d" % args.port, prn=hp.handle, store=False)
    except KeyboardInterrupt:
        pass
    except PermissionError:
        print("[honeypot] need root for raw sniffing: run under sudo.", file=sys.stderr)
        return 1
    finally:
        print("[honeypot] stopped. alerts=%d" % hp.alerts, flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
