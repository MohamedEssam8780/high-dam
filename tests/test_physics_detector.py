"""B2 — Physics Detector: separated signal classes + divergence checks."""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from defense.physics_detector import PhysicsDetector  # noqa: E402


def regs(true=80.0, hmi=80.0, pump=1, gate=0, gate_fb=None, outflow_m3s=None):
    r = [0] * 14
    r[0] = int(true * 10)
    r[1] = pump
    r[2] = gate
    r[5] = int(hmi * 10)
    r[8] = gate if gate_fb is None else gate_fb
    r[13] = 0 if outflow_m3s is None else int(outflow_m3s * 10)
    return r


def _kinds(alerts):
    return {a["kind"] for a in alerts}


def test_normal_balanced_no_alert():
    # gate≈79 % balances inflow -> expected rate ≈ 0; reported tracks; feedback and
    # process consistent -> no alert of any kind across a full window.
    det = PhysicsDetector(dt=0.1, window=3.0, threshold=10.0)
    fired = []
    t = 0.0
    while t <= 3.3:
        fired += det.update(t, regs(true=50.0, hmi=50.0, pump=1, gate=79,
                                    gate_fb=79, outflow_m3s=442.0))
        t += 0.3
    assert fired == [], fired


def test_view_lie_detected_T0832():
    # pump on / gate shut -> physics predicts a strong rise; HMI frozen -> T0832.
    det = PhysicsDetector(dt=0.1, window=3.0, threshold=10.0)
    fired = []
    t = 0.0
    while t <= 3.0:
        fired += det.update(t, regs(true=50.0, hmi=50.0, pump=1, gate=0,
                                    gate_fb=0, outflow_m3s=0.0))
        t += 0.3
    kinds = _kinds(fired)
    assert "view-lie" in kinds, fired
    assert any(a["technique"] == "T0832" for a in fired)


def test_command_vs_execution_T0831_sustained():
    # A SUSTAINED command-vs-feedback gap (stuck/spoofed actuator) -> alert, but
    # only after it persists (a one-tick transient must not fire).
    det = PhysicsDetector(dt=0.1, window=3.0, threshold=10.0, persist_s=1.0)
    assert det.update(0.0, regs(pump=0, gate=0, gate_fb=100, outflow_m3s=0.0)) == []
    fired = []
    t = 0.3
    while t <= 2.0:
        fired += det.update(t, regs(pump=0, gate=0, gate_fb=100, outflow_m3s=0.0))
        t += 0.3
    assert "command-vs-execution" in _kinds(fired), fired
    assert all(a["technique"] == "T0831" for a in fired)


def test_transient_feedback_lag_does_not_alert():
    # Feedback lags the command for a single tick (normal gate transition) then
    # catches up -> no alert.
    det = PhysicsDetector(dt=0.1, window=3.0, threshold=10.0, persist_s=1.0)
    fired = det.update(0.0, regs(pump=0, gate=100, gate_fb=0, outflow_m3s=0.0))  # lag
    fired += det.update(0.3, regs(pump=0, gate=100, gate_fb=100, outflow_m3s=560.0))  # caught up
    assert "command-vs-execution" not in _kinds(fired), fired


def test_command_vs_process_T0831_sustained():
    # gate COMMANDED wide open but measured outflow ~0, sustained -> divergence.
    det = PhysicsDetector(dt=0.1, window=3.0, threshold=10.0, persist_s=1.0)
    fired = []
    t = 0.0
    while t <= 2.0:
        fired += det.update(t, regs(pump=0, gate=100, gate_fb=100, outflow_m3s=0.0))
        t += 0.3
    assert "command-vs-process" in _kinds(fired), fired


def test_extra_outflow_from_relief_does_not_alert():
    # Emergency relief adds outflow BEYOND the commanded gate — must NOT alert
    # (the check is one-directional: only a shortfall of commanded release flags).
    det = PhysicsDetector(dt=0.1, window=3.0, threshold=10.0, persist_s=1.0)
    fired = []
    t = 0.0
    while t <= 2.0:
        fired += det.update(t, regs(pump=0, gate=0, gate_fb=0, outflow_m3s=2000.0))
        t += 0.3
    assert "command-vs-process" not in _kinds(fired), fired


if __name__ == "__main__":
    test_normal_balanced_no_alert()
    test_view_lie_detected_T0832()
    test_command_vs_execution_T0831_sustained()
    test_transient_feedback_lag_does_not_alert()
    test_command_vs_process_T0831_sustained()
    test_extra_outflow_from_relief_does_not_alert()
    print("B2 physics-detector tests: all passed")
