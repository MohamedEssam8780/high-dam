#!/usr/bin/env python3
"""
GRAND DAM — the UNDEFENDED twin of HIGH DAM.

Same water-control design as HIGH DAM (identical physics, PLC, Modbus/TCP
server, HMI, register map), but this is the baseline that gets NO defenses:
no Modbus IDS, no physics detector, no independent safety interlock (SIS).

It exists for one reason: run the exact same attack against HIGH DAM (defended)
and GRAND DAM (undefended) and compare. On GRAND DAM the attack chain succeeds;
on HIGH DAM each stage is caught. That contrast is the whole lesson.

To avoid duplicated code, GRAND DAM reuses the HIGH DAM simulation engine
verbatim and only changes the label and default port. As defenses are added to
HIGH DAM in later MVPs, GRAND DAM simply never imports/enables them.

Generic, fictional, isolated educational lab. Not any real facility.

Run (undefended victim the attacker reads/writes):
    python grand_dam.py                 # Modbus/TCP on 0.0.0.0:5020
    python grand_dam.py --steps 700 --dt 0.01   # bounded run -> plot + csv
"""

from __future__ import annotations

import asyncio

from high_dam import run, parse_args


if __name__ == "__main__":
    try:
        asyncio.run(run(parse_args(default_name="GRAND DAM", default_port=5020)))
    except KeyboardInterrupt:
        pass
