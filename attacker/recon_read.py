#!/usr/bin/env python3
"""
RED TEAM — Phase 0 (Recon / Discovery) + live process-state read.

Runs on the ControlThings (attacker) VM against the dam PLC on the isolated
Host-Only network. MVP 2 scope: READ-ONLY reconnaissance. No writes, no attack
on the process yet — that starts in MVP 3.

What it does, all from REAL traffic (nothing hardcoded):
  Phase 0  Discovery   : TCP-connect scan of candidate ICS ports, then confirm
                         which ones actually speak Modbus/TCP.
  Phase 1  Map discovery (D7): enumerate the device the way a real Modbus recon
                         tool does — a unit-id sweep (which devices answer behind
                         this endpoint, T0846) and a register-block sweep (which
                         address ranges exist, T0888). Read-only. --no-map skips it.
  Live read            : poll holding registers 0..15 over Modbus and decode the
                         process state (level / pump / gate / setpoints). Looped
                         so you can watch the real level move.

MITRE ATT&CK for ICS (threat-informed, not operational):
  T0846 Remote System Discovery, T0888 Remote System Information Discovery,
  T0801 Monitor Process State.

Implementation note: this speaks Modbus/TCP with the Python standard library
only (raw socket + struct), so it needs nothing installed on the attacker VM
and the actual MBAP header + function code 0x03 frame is visible in the code.
Written to run on old Python (tested target: Python 3.6.3) — no f-string-only
tricks, no typing generics, stdlib only.

Usage (on the ControlThings VM):
    python3 recon_read.py 192.168.84.153
    python3 recon_read.py 192.168.84.153 --port 5020 --count 20 --interval 0.5
"""

import argparse
import socket
import struct
import sys
import time


# ---- Register map (must match the dam's holding registers) ------------------
R_LEVEL, R_PUMP, R_GATE, R_SP_LOW, R_SP_HIGH = 0, 1, 2, 3, 4

# Phase 1 enumeration (D7): unit ids and register-block starts a recon tool probes.
UNIT_SWEEP = [1, 2, 3, 10, 247]
BLOCK_SWEEP = [0, 16, 32, 64, 100, 128, 256, 1000]
BLOCK_PROBE = 8

# Candidate ports a recon scan would try on an ICS host.
DEFAULT_SCAN_PORTS = [502, 5020, 1502, 102, 44818, 20000]


class ModbusError(Exception):
    pass


def _recv_exactly(sock, n):
    buf = b""
    while len(buf) < n:
        chunk = sock.recv(n - len(buf))
        if not chunk:
            raise ModbusError("connection closed mid-response")
        buf += chunk
    return buf


def modbus_read_holding(sock, start, count, unit=1, tid=1):
    """Read `count` holding registers (function code 0x03) over Modbus/TCP.

    Frame = MBAP header (tid, protocol=0, length, unit) + PDU (FC, addr, qty).
    Returns a list of register values (ints).
    """
    pdu = struct.pack(">BHH", 0x03, start, count)
    mbap = struct.pack(">HHHB", tid, 0, len(pdu) + 1, unit)
    sock.sendall(mbap + pdu)

    header = _recv_exactly(sock, 6)              # tid, protocol, length
    _tid, _proto, length = struct.unpack(">HHH", header)
    body = _recv_exactly(sock, length)           # unit + PDU
    fc = body[1]
    if fc & 0x80:                                # exception response
        raise ModbusError("Modbus exception, code %d" % body[2])
    byte_count = body[2]
    data = body[3:3 + byte_count]
    return [struct.unpack(">H", data[i:i + 2])[0] for i in range(0, len(data), 2)]


def tcp_open(host, port, timeout=1.0):
    try:
        conn = socket.create_connection((host, port), timeout=timeout)
        conn.close()
        return True
    except OSError:
        return False


def speaks_modbus(host, port, timeout=1.5):
    try:
        s = socket.create_connection((host, port), timeout=timeout)
        try:
            s.settimeout(timeout)
            modbus_read_holding(s, 0, 1)
            return True
        finally:
            s.close()
    except (OSError, ModbusError):
        return False


def phase0_discovery(host, ports):
    print("\n[Phase 0] DISCOVERY — scanning %s (T0846/T0888)" % host)
    print("  %6s  %-8s  MODBUS/TCP" % ("PORT", "TCP"))
    modbus_ports = []
    for port in ports:
        is_open = tcp_open(host, port)
        is_modbus = speaks_modbus(host, port) if is_open else False
        print("  %6d  %-8s  %s" % (
            port,
            "open" if is_open else "closed",
            "YES — PLC found" if is_modbus else "-"))
        if is_modbus:
            modbus_ports.append(port)
    if modbus_ports:
        print("  --> Modbus PLC(s) discovered on port(s): %s"
              % ", ".join(str(p) for p in modbus_ports))
    else:
        print("  --> no Modbus PLC found (is the dam running? same network?)")
    return modbus_ports


def phase1_map(host, port, unit):
    """Read-only device + register-map enumeration (unit-id and block sweeps)."""
    print("\n[Phase 1] MAP DISCOVERY — %s:%d (T0846 unit sweep, T0888 register map)"
          % (host, port))
    s = socket.create_connection((host, port), timeout=3.0)
    units, blocks = [], []
    try:
        s.settimeout(1.5)
        tid = 100
        for u in UNIT_SWEEP:
            tid += 1
            try:
                modbus_read_holding(s, 0, 1, unit=u, tid=tid)
                units.append(u)
            except (ModbusError, OSError):
                pass
        for start in BLOCK_SWEEP:
            tid += 1
            try:
                vals = modbus_read_holding(s, start, BLOCK_PROBE, unit=unit, tid=tid)
                blocks.append(start)
                print("  block %4d..%-4d  answers  %s" % (start, start + BLOCK_PROBE - 1,
                                                       " ".join(str(v) for v in vals)))
            except ModbusError:
                print("  block %4d..%-4d  -" % (start, start + BLOCK_PROBE - 1))
    finally:
        s.close()
    print("  --> unit ids answering: %s" % (", ".join(str(u) for u in units) or "none"))
    print("  --> register blocks present: %s" % (", ".join(str(b) for b in blocks) or "none"))
    return units, blocks


def _bar(pct, width=20):
    filled = int(round(pct / 100.0 * width))
    return "#" * filled + "-" * (width - filled)


def live_read(host, port, count, interval, unit):
    print("\n[Live read] monitoring process state on %s:%d (T0801) — %d samples\n"
          % (host, port, count))
    s = socket.create_connection((host, port), timeout=3.0)
    try:
        s.settimeout(3.0)
        for i in range(count):
            regs = modbus_read_holding(s, 0, 16, unit=unit, tid=i + 1)
            level = regs[R_LEVEL] / 10.0
            pump = regs[R_PUMP]
            gate = regs[R_GATE]
            sp_lo = regs[R_SP_LOW] / 10.0
            sp_hi = regs[R_SP_HIGH] / 10.0
            print("  %3d/%d  LEVEL [%s] %5.1f%%  PUMP:%s  GATE:%3d%%  band[%.0f-%.0f]"
                  % (i + 1, count, _bar(level), level,
                     "ON " if pump else "OFF", gate, sp_lo, sp_hi))
            if i < count - 1:
                time.sleep(interval)
    finally:
        s.close()
    print("\n  Read-only recon complete. The attacker now knows the register")
    print("  map and the live process state — groundwork for later attacks.")


def main():
    ap = argparse.ArgumentParser(description="Red-team recon + live read (MVP 2).")
    ap.add_argument("host", nargs="?", default="192.168.84.153",
                    help="dam PLC IP (default 192.168.84.153)")
    ap.add_argument("--port", type=int, default=5020, help="Modbus/TCP port")
    ap.add_argument("--unit", type=int, default=1, help="Modbus unit/device id")
    ap.add_argument("--count", type=int, default=20, help="live-read samples")
    ap.add_argument("--interval", type=float, default=0.5,
                    help="seconds between live-read samples")
    ap.add_argument("--no-map", action="store_true",
                    help="skip Phase 1 unit-id / register-map discovery")
    ap.add_argument("--scan", default=None,
                    help="comma-separated ports to scan (default: %s)"
                         % ",".join(str(p) for p in DEFAULT_SCAN_PORTS))
    args = ap.parse_args()

    if args.scan:
        scan_ports = [int(p) for p in args.scan.split(",")]
    else:
        scan_ports = list(DEFAULT_SCAN_PORTS)
    if args.port not in scan_ports:
        scan_ports.append(args.port)

    print("=" * 64)
    print(" RED TEAM — isolated lab recon (read-only). Generic fictional dam.")
    print("=" * 64)

    found = phase0_discovery(args.host, scan_ports)
    if args.port not in found:
        print("\n[!] Target %s:%d is not answering Modbus." % (args.host, args.port))
        print("    Check: dam process running, same VMware Host-Only network,")
        print("    correct IP. Aborting live read.")
        return 1

    if not args.no_map:
        phase1_map(args.host, args.port, args.unit)
    live_read(args.host, args.port, args.count, args.interval, args.unit)
    return 0


if __name__ == "__main__":
    sys.exit(main())
