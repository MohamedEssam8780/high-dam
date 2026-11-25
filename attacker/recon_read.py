#!/usr/bin/env python3
"""
RED TEAM — Phase 0 (Recon / Discovery) + live process-state read.

Runs on the ControlThings (attacker) VM against the dam PLC on the isolated
Host-Only network. MVP 2 scope: READ-ONLY reconnaissance. No writes, no attack
on the process yet — that starts in MVP 3.

What it does, all from REAL traffic (nothing hardcoded):
  Phase 0  Discovery   : TCP-connect scan of candidate ICS ports, then confirm
                         which ones actually speak Modbus/TCP.
  Live read            : poll holding registers 0..15 over Modbus and decode the
                         process state (level / pump / gate / setpoints). Looped
                         so you can watch the real level move.

MITRE ATT&CK for ICS (threat-informed, not operational):
  T0846 Remote System Discovery, T0888 Remote System Information Discovery,
  T0801 Monitor Process State.

Implementation note: this speaks Modbus/TCP with the Python standard library
only (raw socket + struct), so it needs nothing installed on the attacker VM
and the actual MBAP header + function code 0x03 frame is visible in the code.

Usage (on the ControlThings VM):
    python3 recon_read.py 192.168.84.153
    python3 recon_read.py 192.168.84.153 --port 5020 --count 20 --interval 0.5
"""

from __future__ import annotations

import argparse
import socket
import struct
import sys
import time


# ---- Register map (must match the dam's holding registers) ------------------
R_LEVEL, R_PUMP, R_GATE, R_SP_LOW, R_SP_HIGH = 0, 1, 2, 3, 4

# Candidate ports a recon scan would try on an ICS host.
DEFAULT_SCAN_PORTS = [502, 5020, 1502, 102, 44818, 20000]


class ModbusError(Exception):
    pass


def _recv_exactly(sock: socket.socket, n: int) -> bytes:
    buf = b""
    while len(buf) < n:
        chunk = sock.recv(n - len(buf))
        if not chunk:
            raise ModbusError("connection closed mid-response")
        buf += chunk
    return buf


def modbus_read_holding(sock: socket.socket, start: int, count: int,
                        unit: int = 1, tid: int = 1) -> list[int]:
    """Read `count` holding registers (function code 0x03) over Modbus/TCP.

    Frame = MBAP header (tid, protocol=0, length, unit) + PDU (FC, addr, qty).
    """
    pdu = struct.pack(">BHH", 0x03, start, count)
    mbap = struct.pack(">HHHB", tid, 0, len(pdu) + 1, unit)
    sock.sendall(mbap + pdu)

    header = _recv_exactly(sock, 6)              # tid, protocol, length
    _tid, _proto, length = struct.unpack(">HHH", header)
    body = _recv_exactly(sock, length)           # unit + PDU
    fc = body[1]
    if fc & 0x80:                                # exception response
        raise ModbusError(f"Modbus exception, code {body[2]}")
    byte_count = body[2]
    data = body[3:3 + byte_count]
    return [struct.unpack(">H", data[i:i + 2])[0] for i in range(0, len(data), 2)]


def tcp_open(host: str, port: int, timeout: float = 1.0) -> bool:
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except OSError:
        return False


def speaks_modbus(host: str, port: int, timeout: float = 1.5) -> bool:
    try:
        with socket.create_connection((host, port), timeout=timeout) as s:
            s.settimeout(timeout)
            modbus_read_holding(s, 0, 1)
            return True
    except (OSError, ModbusError):
        return False


def phase0_discovery(host: str, ports: list[int]) -> list[int]:
    print(f"\n[Phase 0] DISCOVERY — scanning {host} (T0846/T0888)")
    print(f"  {'PORT':>6}  {'TCP':<8}  MODBUS/TCP")
    modbus_ports: list[int] = []
    for port in ports:
        is_open = tcp_open(host, port)
        is_modbus = speaks_modbus(host, port) if is_open else False
        print(f"  {port:>6}  {'open' if is_open else 'closed':<8}  "
              f"{'YES — PLC found' if is_modbus else '-'}")
        if is_modbus:
            modbus_ports.append(port)
    if modbus_ports:
        print(f"  --> Modbus PLC(s) discovered on port(s): "
              f"{', '.join(map(str, modbus_ports))}")
    else:
        print("  --> no Modbus PLC found (is the dam running? same network?)")
    return modbus_ports


def _bar(pct: float, width: int = 20) -> str:
    filled = int(round(pct / 100.0 * width))
    return "#" * filled + "-" * (width - filled)


def live_read(host: str, port: int, count: int, interval: float,
              unit: int) -> None:
    print(f"\n[Live read] monitoring process state on {host}:{port} "
          f"(T0801) — {count} samples\n")
    with socket.create_connection((host, port), timeout=3.0) as s:
        s.settimeout(3.0)
        for i in range(count):
            regs = modbus_read_holding(s, 0, 16, unit=unit, tid=i + 1)
            level = regs[R_LEVEL] / 10.0
            pump = regs[R_PUMP]
            gate = regs[R_GATE]
            sp_lo = regs[R_SP_LOW] / 10.0
            sp_hi = regs[R_SP_HIGH] / 10.0
            print(f"  {i + 1:>3}/{count}  LEVEL [{_bar(level)}] {level:5.1f}%  "
                  f"PUMP:{'ON ' if pump else 'OFF'}  GATE:{gate:3d}%  "
                  f"band[{sp_lo:.0f}-{sp_hi:.0f}]")
            if i < count - 1:
                time.sleep(interval)
    print("\n  Read-only recon complete. The attacker now knows the register")
    print("  map and the live process state — groundwork for later attacks.")


def main() -> int:
    ap = argparse.ArgumentParser(description="Red-team recon + live read (MVP 2).")
    ap.add_argument("host", nargs="?", default="192.168.84.153",
                    help="dam PLC IP (default 192.168.84.153)")
    ap.add_argument("--port", type=int, default=5020, help="Modbus/TCP port")
    ap.add_argument("--unit", type=int, default=1, help="Modbus unit/device id")
    ap.add_argument("--count", type=int, default=20, help="live-read samples")
    ap.add_argument("--interval", type=float, default=0.5,
                    help="seconds between live-read samples")
    ap.add_argument("--scan", default=None,
                    help="comma-separated ports to scan "
                         f"(default: {','.join(map(str, DEFAULT_SCAN_PORTS))})")
    args = ap.parse_args()

    scan_ports = ([int(p) for p in args.scan.split(",")]
                  if args.scan else list(DEFAULT_SCAN_PORTS))
    if args.port not in scan_ports:
        scan_ports.append(args.port)

    print("=" * 64)
    print(" RED TEAM — isolated lab recon (read-only). Generic fictional dam.")
    print("=" * 64)

    found = phase0_discovery(args.host, scan_ports)
    if args.port not in found:
        print(f"\n[!] Target {args.host}:{args.port} is not answering Modbus.")
        print("    Check: dam process running, same VMware Host-Only network,")
        print("    correct IP. Aborting live read.")
        return 1

    live_read(args.host, args.port, args.count, args.interval, args.unit)
    return 0


if __name__ == "__main__":
    sys.exit(main())
