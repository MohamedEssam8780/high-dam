"""A3 — per-event ATT&CK coverage attribution (dashboard/app.py).

Proves a technique is credited "detected" only from a REAL alert tied to an
attack that used it, inside that attack's window — never from a session-wide
ever-fired flag. In particular: A4 (T0836 on reg 6) must not be marked detected
just because the IDS fired earlier for A1.
"""
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "dashboard"))
import app  # noqa: E402


def _reset():
    app.STATE["firing"] = set()
    app.STATE["ever_fired"] = set()
    app.STATE["fired_on"] = {"high": set(), "grand": set()}
    app.STATE["detected_techs"] = {"high": {}, "grand": {}}
    app.STATE["events"].clear()
    app.STATE["alerts"].clear()
    app.STATE["history"].clear()
    app.STATE["attack"] = None
    app.STATE["active_attack"] = None
    app.STATE["ids_fired"] = app.STATE["pd_fired"] = False
    app.STATE["hp_techs"] = set()


def _cov(tid):
    for row in app._coverage():
        if row["id"] == tid:
            return row
    raise AssertionError("technique %s not in coverage" % tid)


def test_a4_not_credited_by_a1_alert():
    _reset()
    now = time.time()
    # A1 fires and the IDS really alerts inside A1's window.
    app.handle_attack_line("[00:00:01] FIRING attack1-unauthorized-write "
                           "target=high techniques=T0831,T0836,T0855 src=127.0.0.3 t=%.3f" % now)
    app.handle_alert_line("[00:00:02] ALERT #1 write reg 3 <- 900 [T0831/T0836/T0855] src=127.0.0.3",
                          "IDS", "warning", "ids_fired")
    app.handle_attack_line("[00:00:03] DONE attack1-unauthorized-write t=%.3f rc=0" % (now + 1))
    # grace passes, then A4 fires and NO ids alert arrives during its window.
    time.sleep(app.ATTR_GRACE + 0.2)
    app.handle_attack_line("[00:00:08] FIRING attack4-inhibit-safety-HIGH "
                           "target=high techniques=T0836 src=127.0.0.3 t=%.3f" % time.time())

    # The live A4 record carries no alert of its own: A4 this instance is undetected.
    assert app.STATE["attack"]["alerts"] == {}, "A4 wrongly got an alert attributed"
    assert app.STATE["attack"]["first_alert"] == {}

    # T0836 is still "detected" overall — but credited to a1's real event, not a4.
    ev = app.STATE["detected_techs"]["high"]["T0836"]
    assert ev["attack_id"] == "a1", ev
    assert ev["detector"] == "IDS"
    # And every detection event in the audit trail is tied to a1, never a4.
    assert all(e["attack_id"] == "a1" for e in app.STATE["events"]), list(app.STATE["events"])


def test_ids_does_not_credit_recon():
    _reset()
    now = time.time()
    app.handle_attack_line("[00:01:00] FIRING recon target=high "
                           "techniques=T0846,T0888,T0801 src=127.0.0.1 t=%.3f" % now)
    # An IDS alert during recon must NOT credit recon techniques (honeypot's job).
    app.handle_alert_line("[00:01:01] ALERT #9 something [T0846] src=127.0.0.1",
                          "IDS", "warning", "ids_fired")
    assert app.STATE["detected_techs"]["high"] == {}
    assert _cov("T0846")["status"] == "firing"
    # The honeypot, however, does catch recon.
    app.handle_alert_line("[00:01:02] ALERT honeytoken HT-1 unit=2 [T0846/T0888/T0801] src=127.0.0.1",
                          "Honeypot", "warning")
    assert "T0846" in app.STATE["detected_techs"]["high"]
    assert app.STATE["detected_techs"]["high"]["T0846"]["attack_id"] == "recon"


def test_grand_has_no_detection():
    _reset()
    app.handle_attack_line("[00:02:00] FIRING attack4-inhibit-safety-GRAND "
                           "target=grand techniques=T0836 src=127.0.0.3 t=%.3f" % time.time())
    app.handle_attack_line("[00:02:10] DONE attack4-inhibit-safety-GRAND t=%.3f rc=0" % time.time())
    assert app.STATE["detected_techs"]["grand"] == {}
    assert _cov("T0836")["grand"] == "missed"


if __name__ == "__main__":
    test_a4_not_credited_by_a1_alert()
    test_ids_does_not_credit_recon()
    test_grand_has_no_detection()
    print("A3 attribution tests: all passed")
