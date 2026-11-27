"""B4 — IDS false-positive behaviour against LEGITIMATE allow-listed writes.

Unit level: the write-IDS must not alert on authorised writes from an
allow-listed engineering/operator source (setpoint change, maintenance op,
normal command), while still catching the same writes from a rogue source.
The real-run counterpart is metrics/fp_test.py (committed result data/mvp11_fp.json).
"""
import os
import struct
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "defense"))
from modbus_ids import ModbusIDS  # noqa: E402

EWS = "127.0.0.2"       # allow-listed engineering workstation
ROGUE = "127.0.0.1"     # non-allow-listed attacker
PLC = "127.0.0.9"
PORT = 5020


def w6(addr, val):
    pdu = bytes([6]) + struct.pack(">HH", addr, val)
    return struct.pack(">HHHB", 1, 0, len(pdu) + 1, 1) + pdu


def w16(addr, vals):
    body = struct.pack(">HHB", addr, len(vals), len(vals) * 2) + b"".join(
        struct.pack(">H", v) for v in vals)
    pdu = bytes([16]) + body
    return struct.pack(">HHHB", 1, 0, len(pdu) + 1, 1) + pdu


# A realistic set of LEGITIMATE engineering/operator writes.
LEGIT = [
    w16(3, [250, 850]),   # authorised setpoint change: band 25–85 %
    w6(1, 0),             # maintenance: pump off
    w6(2, 50),            # normal command: gate to 50 %
    w6(6, 0),             # maintenance: re-arm safety trip
    w6(2, 0),             # normal command: gate shut
]


def test_no_false_positive_on_allowlisted_writes():
    ids = ModbusIDS(PORT, allow=[EWS])
    fp = 0
    for pkt in LEGIT:
        for ev in ids.feed(EWS, PLC, 51000, pkt):
            if ev["kind"] == "alert":
                fp += 1
    assert ids.alerts == 0 and fp == 0
    fp_rate = fp / len(LEGIT)
    assert fp_rate == 0.0


def test_same_writes_from_rogue_are_alerted():
    ids = ModbusIDS(PORT, allow=[EWS])
    tp = 0
    for pkt in LEGIT:
        for ev in ids.feed(ROGUE, PLC, 51001, pkt):
            if ev["kind"] == "alert":
                tp += 1
    assert tp == len(LEGIT), (tp, ids.alerts)


if __name__ == "__main__":
    test_no_false_positive_on_allowlisted_writes()
    test_same_writes_from_rogue_are_alerted()
    print("B4 FP unit tests: all passed")
