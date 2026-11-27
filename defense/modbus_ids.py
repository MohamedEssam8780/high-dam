#!/usr/bin/env python3
"""
BLUE TEAM — Modbus/TCP Intrusion Detection System (HIGH DAM defense #1).

Runs on the HIGH DAM (victim) host. Passively SNIFFS Modbus/TCP with Scapy,
parses each request's function code, and raises an ALERT when a WRITE function
code arrives from a source IP that is not on the allow-list (the known HMI /
engineering stations). This is exactly how Attack 1 (unauthorized write) gets
caught: the rogue writes come from an un-whitelisted ControlThings host.

Detection is from REAL traffic only. The IDS reads live packets off the wire
and decodes the actual MBAP header + function code; nothing is hardcoded. If no
attack happens, it stays silent.

Design choices:
  * Only packets whose TCP destination port is the PLC port are treated as
    requests (client -> PLC). Responses (src port = PLC port) are ignored, so
    the PLC's own replies never look like writes.
  * Write function codes flagged: 5, 6, 15, 16, 22, 23.
  * Read function codes (1,2,3,4) are benign; shown only in --verbose.

ADU framing (B3). Instead of assuming exactly one Modbus ADU per TCP packet at a
fixed offset, the IDS maintains a per-flow byte buffer and extracts every
complete MBAP-framed ADU from it. This means it correctly handles:
  * one ADU per segment (the common case);
  * MULTIPLE ADUs pipelined in one segment (an attacker can't hide a write by
    packing several requests into one packet);
  * an ADU SPLIT across segments (the write is detected once the bytes that
    complete it arrive);
  * a MALFORMED MBAP header (protocol-id != 0 or an implausible length) — the
    flow is resynchronised rather than mis-parsed;
  * an UNSUPPORTED/unknown function code — counted, not alerted.
Documented limitation: reassembly assumes in-order delivery per flow (true on
loopback and typical lab traffic); it does not reorder TCP segments or follow
retransmissions, and it does not decrypt (plain Modbus/TCP only). See
tests/test_modbus_ids.py for the characterised behaviour.

Requires root (raw sockets). The dam itself is unprivileged on port 5020; run
the IDS alongside it:
    sudo venv/bin/python defense/modbus_ids.py --iface ens33 --allow 192.168.84.10
    # lab self-test on one host:
    sudo venv/bin/python defense/modbus_ids.py --iface lo

Threat-informed: detects ATT&CK for ICS T0831/T0836/T0855 write activity.
"""

from __future__ import annotations

import argparse
import sys
import time

from scapy.all import IP, TCP, sniff

WRITE_FCS = {
    5: "Write Single Coil",
    6: "Write Single Register",
    15: "Write Multiple Coils",
    16: "Write Multiple Registers",
    22: "Mask Write Register",
    23: "Read/Write Multiple Registers",
}
READ_FCS = {1: "Read Coils", 2: "Read Discrete Inputs",
            3: "Read Holding Registers", 4: "Read Input Registers"}

REG_NAMES = {0: "level", 1: "pump", 2: "gate",
             3: "setpoint_low", 4: "setpoint_high",
             5: "reported_hmi", 6: "safety_inhibit"}


MAX_BUFFER = 4096   # per-flow reassembly cap; drop (resync) if framing desyncs
MAX_ADU = 260       # a Modbus/TCP ADU is at most 7 (MBAP) + 253 (PDU) bytes


class ModbusIDS:
    def __init__(self, plc_port, allow, log_path=None, verbose=False):
        self.plc_port = plc_port
        self.allow = set(allow)
        self.log_path = log_path
        self.verbose = verbose
        self.alerts = 0
        self.writes_seen = 0
        self.reads_seen = 0
        self.others_seen = 0       # recognised MBAP, unsupported function code
        self.malformed_seen = 0    # bad MBAP (proto != 0 / implausible length)
        self.buffers = {}          # flow (src, sport) -> bytearray of unparsed bytes

    def _emit(self, line):
        print(line, flush=True)
        if self.log_path:
            with open(self.log_path, "a") as f:
                f.write(line + "\n")

    @staticmethod
    def _decode_target(fc, adu):
        """Return a human string for the register/value a write touches."""
        try:
            if fc in (5, 6):  # addr, value
                addr = (adu[8] << 8) | adu[9]
                val = (adu[10] << 8) | adu[11]
                name = REG_NAMES.get(addr, "reg%d" % addr)
                return "reg %d (%s) <- %d" % (addr, name, val)
            if fc in (15, 16):  # addr, qty
                addr = (adu[8] << 8) | adu[9]
                qty = (adu[10] << 8) | adu[11]
                name = REG_NAMES.get(addr, "reg%d" % addr)
                return "regs %d..%d (from %s), qty=%d" % (
                    addr, addr + qty - 1, name, qty)
        except IndexError:
            pass
        return "target n/a"

    def feed(self, src, dst, sport, data):
        """Append `data` to the flow buffer and process every complete ADU in it.

        Returns the list of per-ADU event dicts (for tests). MBAP framing is
        used so pipelined ADUs, split ADUs, malformed headers and unknown
        function codes are each handled explicitly (see module docstring)."""
        flow = (src, sport)
        buf = self.buffers.get(flow)
        if buf is None:
            buf = self.buffers[flow] = bytearray()
        buf.extend(data)
        if len(buf) > MAX_BUFFER:         # runaway/desync: drop and resync
            del buf[:]
            return []

        events = []
        while len(buf) >= 6:              # enough to read the MBAP length field
            proto = (buf[2] << 8) | buf[3]
            length = (buf[4] << 8) | buf[5]
            if proto != 0 or length < 2 or length > MAX_ADU:
                # Malformed MBAP: we cannot trust the framing. Record it and
                # resync by dropping one byte (so a stray byte can't wedge us).
                self.malformed_seen += 1
                ev = {"kind": "malformed", "fc": None, "src": src}
                events.append(ev)
                if self.verbose:
                    self._emit("[%s] warn  MALFORMED MBAP from %s:%d "
                               "(proto=%d len=%d) — resyncing"
                               % (time.strftime("%H:%M:%S"), src, sport, proto, length))
                del buf[0]
                continue
            total = 6 + length            # unit byte + PDU
            if len(buf) < total:
                break                     # ADU split across segments: wait for more
            adu = bytes(buf[:total])
            del buf[:total]
            events.append(self._process_adu(adu, src, dst, sport))
        return events

    def _process_adu(self, adu, src, dst, sport):
        fc = adu[7]
        ts = time.strftime("%H:%M:%S")
        if fc in WRITE_FCS:
            self.writes_seen += 1
            target = self._decode_target(fc, adu)
            if src in self.allow:
                if self.verbose:
                    self._emit("[%s] ok    WRITE  %s:%d->%d  FC%d %s | %s "
                               "(allow-listed)" % (ts, src, sport,
                               self.plc_port, fc, WRITE_FCS[fc], target))
                return {"kind": "write-ok", "fc": fc, "target": target, "src": src}
            self.alerts += 1
            self._emit("[%s] ALERT #%d  UNAUTHORIZED WRITE  src=%s:%d -> "
                       "%s:%d  FC%d (%s)  %s  [T0831/T0836/T0855]"
                       % (ts, self.alerts, src, sport, dst,
                          self.plc_port, fc, WRITE_FCS[fc], target))
            return {"kind": "alert", "fc": fc, "target": target, "src": src}
        if fc in READ_FCS:
            self.reads_seen += 1
            if self.verbose:
                self._emit("[%s] info  READ   %s:%d->%d  FC%d %s"
                           % (ts, src, sport, self.plc_port, fc, READ_FCS[fc]))
            return {"kind": "read", "fc": fc, "src": src}
        # Recognised framing but an unsupported/unknown function code.
        self.others_seen += 1
        if self.verbose:
            self._emit("[%s] info  OTHER  %s:%d->%d  FC%d (unsupported)"
                       % (ts, src, sport, self.plc_port, fc))
        return {"kind": "other", "fc": fc, "src": src}

    def handle(self, pkt):
        if not (pkt.haslayer(TCP) and pkt.haslayer(IP)):
            return
        tcp = pkt[TCP]
        if tcp.dport != self.plc_port:   # only client -> PLC requests
            return
        payload = bytes(tcp.payload)
        if not payload:                  # bare ACK / no data
            return
        self.feed(pkt[IP].src, pkt[IP].dst, tcp.sport, payload)

    def summary(self):
        print("\n" + "-" * 60, flush=True)
        print("[IDS] stopped. reads=%d  writes=%d  other=%d  malformed=%d  ALERTS=%d"
              % (self.reads_seen, self.writes_seen, self.others_seen,
                 self.malformed_seen, self.alerts), flush=True)


def main():
    ap = argparse.ArgumentParser(description="Modbus/TCP write IDS (HIGH DAM).")
    ap.add_argument("--iface", default=None,
                    help="interface to sniff (e.g. ens33; default: scapy default)")
    ap.add_argument("--port", type=int, default=5020, help="PLC Modbus/TCP port")
    ap.add_argument("--allow", default="",
                    help="comma-separated allow-listed source IPs "
                         "(known HMI / engineering stations)")
    ap.add_argument("--log", default=None, help="append alerts to this file")
    ap.add_argument("--verbose", action="store_true",
                    help="also show benign reads and allow-listed writes")
    args = ap.parse_args()

    allow = [ip.strip() for ip in args.allow.split(",") if ip.strip()]
    ids = ModbusIDS(args.port, allow, log_path=args.log, verbose=args.verbose)

    print("=" * 60)
    print(" HIGH DAM — Modbus/TCP IDS (passive, Scapy)")
    print(" sniffing %s | PLC port %d | allow-list: %s"
          % (args.iface or "default", args.port,
             ", ".join(allow) if allow else "(none)"))
    print(" write FCs flagged: %s" % ", ".join(str(c) for c in sorted(WRITE_FCS)))
    print(" waiting for traffic... (Ctrl+C to stop)")
    print("=" * 60)
    sys.stdout.flush()

    bpf = "tcp port %d" % args.port
    try:
        sniff(iface=args.iface, filter=bpf, prn=ids.handle, store=False)
    except KeyboardInterrupt:
        pass
    except PermissionError:
        print("[IDS] need root for raw sniffing: run under sudo.", file=sys.stderr)
        return 1
    finally:
        ids.summary()
    return 0


if __name__ == "__main__":
    sys.exit(main())
