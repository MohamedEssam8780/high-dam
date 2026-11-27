"""B3 — Modbus write-IDS ADU-framing robustness.

Characterises how the IDS parses Modbus/TCP ADUs out of a TCP byte stream:
one ADU per segment, an ADU split across segments, several ADUs pipelined in one
segment, a malformed MBAP header, and an unsupported function code.
"""
import os
import struct
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "defense"))
from modbus_ids import ModbusIDS  # noqa: E402

ATTACKER = "10.0.0.9"
PLC = "10.0.0.1"
SPORT = 50000
PORT = 5020


def adu(fc, data=b"", unit=1, tid=1, proto=0):
    pdu = bytes([fc]) + data
    mbap = struct.pack(">HHHB", tid, proto, len(pdu) + 1, unit)
    return mbap + pdu


def write_reg(addr, val):            # FC06 write single register
    return adu(6, struct.pack(">HH", addr, val))


def read_regs(addr, qty):            # FC03 read holding registers
    return adu(3, struct.pack(">HH", addr, qty))


def kinds(events):
    return [e["kind"] for e in events]


def test_one_adu_per_segment_alerts():
    ids = ModbusIDS(PORT, allow=[])
    ev = ids.feed(ATTACKER, PLC, SPORT, write_reg(6, 1))
    assert kinds(ev) == ["alert"], ev
    assert ids.alerts == 1


def test_allowlisted_write_not_alerted():
    ids = ModbusIDS(PORT, allow=[ATTACKER])
    ev = ids.feed(ATTACKER, PLC, SPORT, write_reg(3, 900))
    assert kinds(ev) == ["write-ok"], ev
    assert ids.alerts == 0


def test_adu_split_across_segments():
    ids = ModbusIDS(PORT, allow=[])
    pkt = write_reg(6, 1)
    assert ids.feed(ATTACKER, PLC, SPORT, pkt[:4]) == []      # mid-MBAP
    assert ids.feed(ATTACKER, PLC, SPORT, pkt[4:9]) == []     # mid-PDU, still short
    ev = ids.feed(ATTACKER, PLC, SPORT, pkt[9:])              # completes the ADU
    assert kinds(ev) == ["alert"], ev
    assert ids.alerts == 1


def test_multiple_adus_in_one_segment():
    ids = ModbusIDS(PORT, allow=[])
    stream = write_reg(6, 1) + read_regs(0, 10) + write_reg(2, 0)
    ev = ids.feed(ATTACKER, PLC, SPORT, stream)
    assert kinds(ev) == ["alert", "read", "alert"], ev
    assert ids.alerts == 2 and ids.reads_seen == 1


def test_malformed_mbap_header():
    ids = ModbusIDS(PORT, allow=[])
    bad = adu(6, struct.pack(">HH", 6, 1), proto=0x0007)     # protocol-id != 0
    ev = ids.feed(ATTACKER, PLC, SPORT, bad)
    assert "malformed" in kinds(ev), ev
    assert ids.alerts == 0, "a malformed frame must not raise a write alert"
    assert ids.malformed_seen >= 1


def test_unsupported_function_code():
    ids = ModbusIDS(PORT, allow=[])
    ev = ids.feed(ATTACKER, PLC, SPORT, adu(0x2B, b"\x0e\x01"))  # FC43 MEI
    assert kinds(ev) == ["other"], ev
    assert ids.alerts == 0 and ids.others_seen == 1


if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()
    print("B3 Modbus-IDS tests: all passed")
