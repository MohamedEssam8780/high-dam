#!/usr/bin/env python3
"""
HIGH DAM / GRAND DAM — water-control simulation (victim side).

Educational ICS/OT security lab. Software-only, isolated.
This is a GENERIC, FICTIONAL simulation of a dam water-control system.
It does NOT represent, name, or target any real facility.

MVP 1 scope
-----------
  * Physics simulation of a water tank (level, pump, gate).
  * A PLC control loop (hysteresis) that keeps the level in a band.
  * A real Modbus/TCP server (the PLC) that an HMI / attacker can talk to.
  * A simple text HMI readout that reads the LIVE Modbus registers.
  * A Matplotlib plot of the water level over time.

Holding-register map (holding registers, function code 3/6/16; addresses are
0-based and identical to what a Modbus client requests):

    0 : level        x10   (0..1000  = 0.0 .. 100.0 %)
    1 : pump               (0 = off, 1 = on)
    2 : gate               (0..100   = % open)
    3 : setpoint_low   x10 (e.g. 300 = 30.0 %)
    4 : setpoint_high  x10 (e.g. 800 = 80.0 %)
  5..15: reserved (0)

Nothing in here is hardcoded "telemetry": the level you see is produced by the
physics step from the pump/gate state, served over real Modbus, and read back
by the HMI over that same Modbus link.

pymodbus 3.16 note
------------------
pymodbus 3.16 replaced the old ModbusSequentialDataBlock / ModbusSlaveContext /
ModbusDeviceContext datastore with a SimData / SimDevice model. The old classes
still import but their server-side value accessors return DEVICE_BUSY, so this
module uses the supported SimData / SimDevice API and drives the server object
directly (server.async_getValues / async_setValues) from the same asyncio loop
as the physics — no threads, no shared-state races.
"""

from __future__ import annotations

import argparse
import asyncio
import signal

import matplotlib
matplotlib.use("Agg")  # headless: render straight to a PNG file
import matplotlib.pyplot as plt

from pymodbus.server import ModbusTcpServer
from pymodbus.simulator import SimData, SimDevice
from pymodbus.simulator.simdata import DataType


# ---- Register layout (0-based holding-register addresses) -------------------
R_LEVEL = 0        # TRUE level x10 (real sensor; control/SIS authority)
R_PUMP = 1         # pump 0/1
R_GATE = 2         # gate 0..100 %
R_SP_LOW = 3       # setpoint low x10
R_SP_HIGH = 4      # setpoint high x10
R_LEVEL_HMI = 5    # REPORTED level x10 — the value the operator HMI polls.
                   # Normally the PLC mirrors the true level here each tick;
                   # Attack 2 (Manipulation of View, T0832) overwrites it so the
                   # operator sees "normal" while the true level (reg 0) rises.
N_REGS = 16
DEVICE_ID = 0      # SimDevice id 0 == "all devices": answers any Modbus unit id


# ---- Physics constants (percent of tank per simulation tick) ----------------
BASE_INFLOW = 0.30   # natural stream into the reservoir, always present
PUMP_RATE = 0.80     # extra inflow while the pump runs
GATE_RATE = 1.40     # max outflow when the gate is 100 % open

DANGER_LEVEL = 90.0  # at/above this the reservoir is overflowing (incident)


class DamPhysics:
    """Water-tank physics. One step advances the tank by one tick.

    The tank only knows pump/gate commands and the laws of water; it does not
    know about setpoints. The PLC (below) decides pump/gate from the level.
    """

    def __init__(self, level: float = 55.0):
        self.level = level  # percent full, 0..100

    def step(self, pump: int, gate: int) -> float:
        inflow = BASE_INFLOW + (PUMP_RATE if pump else 0.0)
        outflow = (gate / 100.0) * GATE_RATE
        self.level += inflow - outflow
        self.level = max(0.0, min(100.0, self.level))
        return self.level


class PLC:
    """Hysteresis (bang-bang) level controller.

    Fills (pump on, gate shut) until the high setpoint, then drains (pump off,
    gate wide open) until the low setpoint. This is what makes the level
    oscillate inside the [low, high] band.

    The setpoints are NOT held in the controller: they are read live from the
    PLC's holding registers each tick (registers 3 and 4), exactly as a real
    PLC exposes its setpoints to an HMI/engineering station. That is also why
    they are an attack surface — whoever can write those registers moves the
    band the controller tries to hold.
    """

    def __init__(self):
        self.mode = "FILL"  # or "DRAIN"

    def decide(self, level, sp_low, sp_high):
        """Return (pump, gate) and update mode. Only transitions actuate."""
        if level >= sp_high:
            self.mode = "DRAIN"
        elif level <= sp_low:
            self.mode = "FILL"
        if self.mode == "FILL":
            return 1, 0      # pump on, gate shut
        return 0, 100        # pump off, gate open


def _bar(pct: float, width: int = 20) -> str:
    filled = int(round(pct / 100.0 * width))
    return "#" * filled + "-" * (width - filled)


class Dam:
    """Ties the physics, the PLC, and a Modbus/TCP server together."""

    def __init__(self, name: str, port: int,
                 sp_low: float = 30.0, sp_high: float = 80.0,
                 start_level: float = 55.0):
        self.name = name
        self.port = port
        self.sp_low = sp_low
        self.sp_high = sp_high
        self.physics = DamPhysics(start_level)
        self.plc = PLC()
        self.overflowed = False

        hr = SimData(address=0, count=N_REGS, values=0,
                     datatype=DataType.REGISTERS)
        self.device = SimDevice(id=DEVICE_ID, simdata=[hr])
        self.server = ModbusTcpServer(
            context=self.device, address=("0.0.0.0", port))

        # history for plotting / later metrics
        self.t_hist: list[float] = []
        self.level_hist: list[float] = []      # TRUE level (physics)
        self.reported_hist: list[float] = []   # what the operator HMI saw
        self.pump_hist: list[int] = []
        self.gate_hist: list[int] = []

    async def _write_regs(self, start: int, values: list[int]) -> None:
        await self.server.async_setValues(DEVICE_ID, 3, start, values)

    async def _read_regs(self, start: int, count: int) -> list[int]:
        return await self.server.async_getValues(DEVICE_ID, 3, start, count)

    async def start(self, listen: bool = True) -> None:
        # The register store (server.context) works whether or not the TCP
        # listener is running; listen=False lets an in-process harness drive
        # many dams fast without binding ports.
        if listen:
            await self.server.serve_forever(background=True)
        # publish the initial register image (setpoints + starting level)
        regs = [0] * N_REGS
        regs[R_LEVEL] = int(round(self.physics.level * 10))
        regs[R_PUMP] = 1
        regs[R_GATE] = 0
        regs[R_SP_LOW] = int(round(self.sp_low * 10))
        regs[R_SP_HIGH] = int(round(self.sp_high * 10))
        regs[R_LEVEL_HMI] = int(round(self.physics.level * 10))
        await self._write_regs(0, regs)
        if listen:
            print(f"[{self.name}] PLC Modbus/TCP server listening on "
                  f"0.0.0.0:{self.port}  (holding registers 0..{N_REGS - 1})")

    async def tick(self, t: float, show_hmi: bool) -> None:
        # 0) The operator HMI polls the REPORTED register (reg 5). Read it first,
        #    before the PLC refreshes it, so it reflects whatever an attacker may
        #    have written into it during the last interval (Manipulation of View).
        reported = (await self._read_regs(R_LEVEL_HMI, 1))[0] / 10.0

        # 1) Read the live control image. The actuator registers hold whatever
        #    value was last written during the PAST scan interval — the PLC's
        #    own output, or an attacker's injected command (FC 06/16). The
        #    physical pump/gate held that state while the water responded.
        regs = await self._read_regs(0, 5)
        cur_pump, cur_gate = regs[R_PUMP], regs[R_GATE]
        sp_low = regs[R_SP_LOW] / 10.0
        sp_high = regs[R_SP_HIGH] / 10.0

        # 2) Physics advances under the actuator state that was in effect.
        new_level = self.physics.step(cur_pump, cur_gate)
        true_r = int(round(new_level * 10))
        await self._write_regs(R_LEVEL, [true_r])
        # The legitimate sensor keeps reporting the truth to the HMI mirror.
        # Under Attack 2 the attacker overwrites reg 5 again before the next poll.
        await self._write_regs(R_LEVEL_HMI, [true_r])
        if new_level >= DANGER_LEVEL:
            self.overflowed = True

        # 3) The PLC reads the new level and the (possibly tampered) setpoints,
        #    then re-asserts its control output EVERY scan, like a real PLC.
        #    Because it writes every scan, control auto-recovers once an attack
        #    stops; while the attack runs, the attacker simply overwrites the
        #    actuator registers again during the next interval and wins.
        pump_cmd, gate_cmd = self.plc.decide(new_level, sp_low, sp_high)
        await self._write_regs(R_PUMP, [pump_cmd, gate_cmd])

        # 4) Record history and render the operator HMI (shows the REPORTED
        #    value; the actual level is annotated for our ground-truth view).
        self.t_hist.append(t)
        self.level_hist.append(new_level)
        self.reported_hist.append(reported)
        self.pump_hist.append(cur_pump)
        self.gate_hist.append(cur_gate)
        if show_hmi:
            spoofed = abs(new_level - reported) >= 5.0
            flag = "  !! DANGER/OVERFLOW !!" if new_level >= DANGER_LEVEL else ""
            note = f"   (actual {new_level:4.1f}%)" if spoofed else ""
            print(f"[{self.name}] t={t:6.1f}s  HMI shows [{_bar(reported)}] "
                  f"{reported:5.1f}%{note}  PUMP:{'ON ' if cur_pump else 'OFF'}  "
                  f"GATE:{cur_gate:3d}%  mode:{self.plc.mode:<5}{flag}")

    async def stop(self) -> None:
        await self.server.shutdown()

    # -- outputs --------------------------------------------------------------
    def save_plot(self, path: str) -> None:
        fig, ax = plt.subplots(figsize=(10, 5))
        ax.axhspan(self.sp_low, self.sp_high, color="#4CAF50", alpha=0.12,
                   label=f"control band {self.sp_low:.0f}-{self.sp_high:.0f}%")
        ax.axhline(self.sp_high, color="#2E7D32", lw=1, ls="--")
        ax.axhline(self.sp_low, color="#2E7D32", lw=1, ls="--")
        ax.axhline(DANGER_LEVEL, color="#C62828", lw=1.2, ls=":",
                   label=f"danger / overflow {DANGER_LEVEL:.0f}%")
        ax.plot(self.t_hist, self.level_hist, color="#1565C0", lw=1.8,
                label="actual level (true)")
        # Show the reported/HMI trace too; under view manipulation it diverges.
        max_div = max((abs(a - r) for a, r in
                       zip(self.level_hist, self.reported_hist)), default=0.0)
        if max_div >= 5.0:
            ax.plot(self.t_hist, self.reported_hist, color="#EF6C00", lw=1.6,
                    ls="--", label="reported to HMI (spoofed)")
        ax.set_ylim(0, 100)
        ax.set_xlabel("time (s)")
        ax.set_ylabel("reservoir level (%)")
        subtitle = "ATTACK: level forced out of band" if self.overflowed \
            else "normal PLC control"
        ax.set_title(f"{self.name} — reservoir level ({subtitle})")
        ax.legend(loc="upper right")
        ax.grid(True, alpha=0.3)
        fig.tight_layout()
        fig.savefig(path, dpi=110)
        plt.close(fig)
        print(f"[{self.name}] saved level plot -> {path}")

    def save_csv(self, path: str) -> None:
        with open(path, "w") as f:
            f.write("t,level,reported,pump,gate\n")
            for t, l, r, p, g in zip(self.t_hist, self.level_hist,
                                     self.reported_hist, self.pump_hist,
                                     self.gate_hist):
                f.write(f"{t:.2f},{l:.1f},{r:.1f},{p},{g}\n")
        print(f"[{self.name}] saved telemetry log -> {path}")

    def summary(self) -> None:
        if not self.level_hist:
            return
        lo, hi = min(self.level_hist), max(self.level_hist)
        # count direction reversals = oscillation turning points
        turns = 0
        for i in range(2, len(self.level_hist)):
            a = self.level_hist[i - 1] - self.level_hist[i - 2]
            b = self.level_hist[i] - self.level_hist[i - 1]
            if a > 0 >= b or a < 0 <= b:
                turns += 1
        status = "OVERFLOW/INCIDENT" if self.overflowed else "in safe band"
        print(f"[{self.name}] SUMMARY: level min={lo:.1f}%  max={hi:.1f}%  "
              f"turning-points={turns}  samples={len(self.level_hist)}  "
              f"-> {status}")


async def run(args: argparse.Namespace) -> None:
    dam = Dam(name=args.name, port=args.port,
              sp_low=args.low, sp_high=args.high, start_level=args.start)
    await dam.start()

    stop_event = asyncio.Event()

    def _ask_stop(*_):
        stop_event.set()
    loop = asyncio.get_event_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            loop.add_signal_handler(sig, _ask_stop)
        except NotImplementedError:
            pass

    t = 0.0
    step = 0
    try:
        while not stop_event.is_set():
            # In forever mode, keep the HMI readable (print every ~0.5 s).
            show = (args.steps > 0) or (step % max(1, int(0.5 / args.dt)) == 0)
            await dam.tick(t, show_hmi=show)
            t += args.dt
            step += 1
            if args.steps and step >= args.steps:
                break
            await asyncio.sleep(args.dt)
    finally:
        await dam.stop()
        dam.summary()
        if args.steps:  # bounded run: produce the MVP-1 artifacts
            dam.save_plot(args.plot)
            dam.save_csv(args.csv)


def parse_args(default_name: str = "HIGH DAM",
               default_port: int = 5020) -> argparse.Namespace:
    p = argparse.ArgumentParser(
        description=f"{default_name} water-control simulation.")
    p.add_argument("--name", default=default_name, help="dam label for HMI/plots")
    p.add_argument("--port", type=int, default=default_port, help="Modbus/TCP port")
    p.add_argument("--low", type=float, default=30.0, help="low setpoint %%")
    p.add_argument("--high", type=float, default=80.0, help="high setpoint %%")
    p.add_argument("--start", type=float, default=55.0, help="starting level %%")
    p.add_argument("--dt", type=float, default=0.1,
                   help="seconds per simulation tick")
    p.add_argument("--steps", type=int, default=0,
                   help="run this many ticks then stop & save plot "
                        "(0 = run forever for the attacker/HMI)")
    slug = default_name.lower().replace(" ", "_")
    p.add_argument("--plot", default=f"{slug}_level.png",
                   help="PNG path for the bounded-run level plot")
    p.add_argument("--csv", default=f"{slug}_level.csv",
                   help="CSV path for the bounded-run telemetry log")
    return p.parse_args()


if __name__ == "__main__":
    try:
        asyncio.run(run(parse_args()))
    except KeyboardInterrupt:
        pass
