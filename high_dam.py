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
R_LEVEL = 0        # level x10
R_PUMP = 1         # pump 0/1
R_GATE = 2         # gate 0..100 %
R_SP_LOW = 3       # setpoint low x10
R_SP_HIGH = 4      # setpoint high x10
N_REGS = 16
DEVICE_ID = 0      # SimDevice id 0 == "all devices": answers any Modbus unit id


# ---- Physics constants (percent of tank per simulation tick) ----------------
BASE_INFLOW = 0.30   # natural stream into the reservoir, always present
PUMP_RATE = 0.80     # extra inflow while the pump runs
GATE_RATE = 1.40     # max outflow when the gate is 100 % open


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
    """

    def __init__(self, sp_low: float, sp_high: float):
        self.sp_low = sp_low
        self.sp_high = sp_high
        self.mode = "FILL"  # or "DRAIN"

    def decide(self, level: float) -> tuple[int, int]:
        if level >= self.sp_high:
            self.mode = "DRAIN"
        elif level <= self.sp_low:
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
        self.plc = PLC(sp_low, sp_high)

        hr = SimData(address=0, count=N_REGS, values=0,
                     datatype=DataType.REGISTERS)
        self.device = SimDevice(id=DEVICE_ID, simdata=[hr])
        self.server = ModbusTcpServer(
            context=self.device, address=("0.0.0.0", port))

        # history for plotting / later metrics
        self.t_hist: list[float] = []
        self.level_hist: list[float] = []
        self.pump_hist: list[int] = []
        self.gate_hist: list[int] = []

    async def _write_regs(self, start: int, values: list[int]) -> None:
        await self.server.async_setValues(DEVICE_ID, 3, start, values)

    async def _read_regs(self, start: int, count: int) -> list[int]:
        return await self.server.async_getValues(DEVICE_ID, 3, start, count)

    async def start(self) -> None:
        await self.server.serve_forever(background=True)
        # publish the initial register image (setpoints + starting level)
        regs = [0] * N_REGS
        regs[R_LEVEL] = int(round(self.physics.level * 10))
        regs[R_PUMP] = 1
        regs[R_GATE] = 0
        regs[R_SP_LOW] = int(round(self.sp_low * 10))
        regs[R_SP_HIGH] = int(round(self.sp_high * 10))
        await self._write_regs(0, regs)
        print(f"[{self.name}] PLC Modbus/TCP server listening on 0.0.0.0:{self.port}  "
              f"(holding registers 0..{N_REGS - 1})")

    async def tick(self, t: float, show_hmi: bool) -> None:
        # 1) PLC reads the level sensor, decides pump/gate, writes the actuators.
        level = self.physics.level
        pump, gate = self.plc.decide(level)
        await self._write_regs(R_PUMP, [pump, gate])

        # 2) Physics advances using the actuator commands now in the registers.
        new_level = self.physics.step(pump, gate)
        await self._write_regs(R_LEVEL, [int(round(new_level * 10))])

        # 3) HMI reads the LIVE registers over Modbus and renders them.
        lvl_r, pump_r, gate_r = await self._read_regs(0, 3)
        lvl = lvl_r / 10.0
        self.t_hist.append(t)
        self.level_hist.append(lvl)
        self.pump_hist.append(pump_r)
        self.gate_hist.append(gate_r)
        if show_hmi:
            print(f"[{self.name}] t={t:6.1f}s  LEVEL [{_bar(lvl)}] {lvl:5.1f}%  "
                  f"PUMP:{'ON ' if pump_r else 'OFF'}  GATE:{gate_r:3d}%  "
                  f"mode:{self.plc.mode:<5}  band[{self.sp_low:.0f}-{self.sp_high:.0f}]")

    async def stop(self) -> None:
        await self.server.shutdown()

    # -- outputs --------------------------------------------------------------
    def save_plot(self, path: str) -> None:
        fig, ax = plt.subplots(figsize=(10, 5))
        ax.axhspan(self.sp_low, self.sp_high, color="#4CAF50", alpha=0.12,
                   label=f"control band {self.sp_low:.0f}-{self.sp_high:.0f}%")
        ax.axhline(self.sp_high, color="#2E7D32", lw=1, ls="--")
        ax.axhline(self.sp_low, color="#2E7D32", lw=1, ls="--")
        ax.plot(self.t_hist, self.level_hist, color="#1565C0", lw=1.8,
                label="water level (from Modbus)")
        ax.set_ylim(0, 100)
        ax.set_xlabel("time (s)")
        ax.set_ylabel("reservoir level (%)")
        ax.set_title(f"{self.name} — reservoir level under normal PLC control")
        ax.legend(loc="upper right")
        ax.grid(True, alpha=0.3)
        fig.tight_layout()
        fig.savefig(path, dpi=110)
        plt.close(fig)
        print(f"[{self.name}] saved level plot -> {path}")

    def save_csv(self, path: str) -> None:
        with open(path, "w") as f:
            f.write("t,level,pump,gate\n")
            for t, l, p, g in zip(self.t_hist, self.level_hist,
                                  self.pump_hist, self.gate_hist):
                f.write(f"{t:.2f},{l:.1f},{p},{g}\n")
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
        print(f"[{self.name}] SUMMARY: level min={lo:.1f}%  max={hi:.1f}%  "
              f"turning-points={turns}  samples={len(self.level_hist)}")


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
