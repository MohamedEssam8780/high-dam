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
R_SAFETY_INHIBIT = 6  # PLC/BPCS software safety enable: 0 = safety active,
                   # 1 = inhibited. Writable over the control network, so Attack 4
                   # (Modify Parameter, T0836) sets it to 1 to disable the
                   # PLC's own high-level trip. The INDEPENDENT SIS ignores it.
# ---- D1 realism: additive field/engineering signals (regs 0..6 UNCHANGED) ----
# These are READ-ONLY measured field signals + engineering units a real gated
# hydro dam exposes to SCADA. Attacks never write them; adding them does not
# change the water balance or the meaning of regs 0..6.
R_RIVER_INFLOW = 7   # measured river/catchment inflow, m^3/s x10 (FIELD, L0 sensor)
R_GATE_POS_FB = 8    # spillway gate ACTUAL position feedback, % 0..100 (FIELD, L0)
R_LIMIT_SW = 9       # gate limit switches: bit0 = fully-CLOSED, bit1 = fully-OPEN
R_TURBINE_FLOW = 10  # turbine discharge, m^3/s x10 (share of controlled release)
R_GENERATION = 11    # generator output, MW x10 (0 when tripped)
R_RES_ELEV = 12      # reservoir elevation, m x10 (engineering unit, stage curve)
R_TOTAL_OUTFLOW = 13 # total outflow (spillway + turbine), m^3/s x10
N_REGS = 17          # F1: reg 16 = danger-alarm annunciator (14-15 are honeytokens)
# ---- D7 deception layer: honeytokens (HIGH DAM only, with --decoy) ----------
# No legitimate process ever touches these (max legit read is reg 13, unit 1):
#   HT-1  any Modbus unit id other than 1 on the HIGH control port   -> T0846
#   HT-2  decoy "engineering / maintenance" block, regs 100..107     -> T0888
#   HT-3  regs 14-15 at the tail of the process image                -> T0801
# The honeypot sensor (defense/honeypot.py) alerts on any access to them.
R_HT_MAINT, R_HT_FW = 14, 15
HT_TAIL_VALUES = (0, 3127)          # "maintenance mode = 0", "firmware build 3127"
# ---- F1: danger / high-high ALARM annunciator (reg 16) ----------------------
# The PLC raises this annunciator (1) whenever the TRUE level reaches DANGER, so
# the operator/HMI gets a high-high alarm. It is the ANNOUNCEMENT of danger, NOT
# the trip (reg 6) and NOT the level (reg 5). Attack 5 (T0878 Alarm Suppression)
# writes it back to 0 while the level really is in danger, so the alarm never
# annunciates. The Alarm-Integrity monitor (defense/alarm_monitor.py) catches
# that by comparing reg 0 (true) against reg 16. Placed AFTER the honeytoken
# tail (14-15) so a lone read of reg 16 never overlaps HT-3.
R_DANGER_ALARM = 16
DECOY_BASE = 100
DECOY_VALUES = (0, 0, 4660, 1, 0, 2021, 7, 0)   # mode, override, unlock-hash, ...
DEVICE_ID = 0      # SimDevice id 0 == "all devices": answers any Modbus unit id

# ---- Safety-channel registers (separate, loopback-only Modbus context) ------
S_LEVEL = 0        # TRUE level x10, published by the dam for the SIS to read
S_TRIP = 1         # SIS trip command: 1 = emergency relief engaged
S_NREGS = 8


# ---- Physics constants (percent of tank per simulation tick) ----------------
# D1 reframing: BASE_INFLOW is the NOMINAL RIVER / CATCHMENT inflow (the always-
# present natural stream that fills a real reservoir). In live runs it is made
# gently VARIABLE (see DamPhysics.river_amp); the nominal and the constant name
# are kept so attack3's gate_for_drift and the Physics Detector's plant model
# (which both read BASE_INFLOW/PUMP_RATE/GATE_RATE) stay exactly valid. Control
# acts on OUTFLOW (the spillway gate); level rises when inflow > outflow.
BASE_INFLOW = 0.30     # NOMINAL river/catchment inflow (always present)
RIVER_NOMINAL = BASE_INFLOW  # readable alias for the realism code
PUMP_RATE = 0.80       # secondary actuator: auxiliary/recirculation pump inflow
                       # (retained so the 4 attacks + Physics Detector are unchanged)
GATE_RATE = 1.40       # max spillway outflow when the gate is 100 % open
EMERGENCY_DRAIN = 5.00 # independent emergency spillway (SIS/PLC-safety final
                       # element); dominates any inflow regardless of pump/gate

# ---- D1 engineering-unit + turbine/generation constants (derived telemetry) --
# These produce human-sane m / m^3/s / MW read-outs and a turbine->generation
# loop. They are DERIVED from the same level/flow the sim already computes and
# do NOT feed back into the water balance, so the control dynamics, the 4
# attacks, and the 3 defenses are untouched.
ELEV_MIN_M = 100.0     # reservoir elevation at 0 % (dead storage), metres
ELEV_MAX_M = 150.0     # reservoir elevation at 100 % (crest), metres
TAILWATER_M = 92.0     # downstream tailwater elevation (for generating head)
FLOW_SCALE = 40.0      # (%/s) -> m^3/s display scale (nominal river ~= 120 m^3/s)
TURBINE_CAP_PCT = 0.60 # max flow the turbine can pass, % of tank per tick
RHO, G, GEN_EFF = 1000.0, 9.81, 0.90  # water density, gravity, turbine efficiency
RIVER_VAR_AMP = 0.06   # live-run river inflow variation amplitude (%/tick); 0 in
                       # the detector-boundary sim so sweep_drift stays reproducible
RIVER_VAR_PERIOD = 600 # river variation period in ticks (slow seasonal-style drift)

DANGER_LEVEL = 90.0    # absolute danger / high-high alarm threshold
SPILL_LEVEL = 99.0     # at/above this the reservoir physically overflows (spills)


class DamPhysics:
    """Water-tank physics. One step advances the tank by one tick.

    The tank only knows pump/gate commands and the laws of water; it does not
    know about setpoints. The PLC (below) decides pump/gate from the level.
    An independent emergency relief (the safety final element) can force a large
    outflow regardless of the pump/gate the control network commands.
    """

    def __init__(self, level: float = 55.0, river_amp: float = 0.0,
                 river_period: int = RIVER_VAR_PERIOD):
        self.level = level  # percent full, 0..100
        # D1: river inflow may vary in live runs. river_amp defaults to 0 so that
        # DamPhysics() built directly (e.g. defense/sweep_drift.py) keeps the
        # exact constant-inflow model its published detection boundary relies on.
        self.river_amp = river_amp
        self.river_period = max(1, river_period)
        self._k = 0  # internal tick counter driving the river variation
        # last-step flow breakdown (%/tick), exposed for engineering-unit telemetry
        self.river_inflow = RIVER_NOMINAL
        self.pump_inflow = 0.0
        self.gate_outflow = 0.0
        self.relief_outflow = 0.0

    def river_inflow_now(self) -> float:
        """Current river/catchment inflow (%/tick): nominal, gently varying."""
        if self.river_amp <= 0.0:
            return RIVER_NOMINAL
        import math
        return RIVER_NOMINAL + self.river_amp * math.sin(
            2.0 * math.pi * self._k / self.river_period)

    def step(self, pump: int, gate: int, relief: bool = False) -> float:
        # INFLOW = river/catchment (variable) + auxiliary pump; OUTFLOW = spillway
        # gate (the controlled variable) + emergency relief. Balance identical to
        # the original model when river_amp == 0 (river == BASE_INFLOW).
        river = self.river_inflow_now()
        pump_in = PUMP_RATE if pump else 0.0
        gate_out = (gate / 100.0) * GATE_RATE
        relief_out = EMERGENCY_DRAIN if relief else 0.0
        self.level += (river + pump_in) - (gate_out + relief_out)
        self.level = max(0.0, min(100.0, self.level))
        self.river_inflow = river
        self.pump_inflow = pump_in
        self.gate_outflow = gate_out
        self.relief_outflow = relief_out
        self._k += 1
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
                 start_level: float = 55.0, safety_port=None,
                 dt: float = 0.1, river_amp: float = RIVER_VAR_AMP,
                 decoy: bool = False):
        self.name = name
        self.decoy = decoy      # D7: serve honeytoken registers (HIGH DAM only)
        self.port = port
        self.sp_low = sp_low
        self.sp_high = sp_high
        self.dt = dt            # needed to express %/tick rates as m^3/s
        self.physics = DamPhysics(start_level, river_amp=river_amp)
        self.plc = PLC()
        self.generating = True  # turbine/generation state (derived)
        self.overflowed = False     # true level ever reached DANGER
        self.spilled = False        # true level ever reached SPILL (real overflow)
        self.peak = start_level
        self.relief_hist: list[int] = []

        hr = SimData(address=0, count=N_REGS, values=0,
                     datatype=DataType.REGISTERS)
        blocks = [hr]
        if decoy:
            # D7 honeytoken HT-2: a decoy "engineering / maintenance" block that
            # no control logic, HMI, detector or dashboard ever reads or writes.
            # NB pymodbus 3.16: count = how many times the values LIST repeats,
            # so count=1 + an 8-value list = exactly regs 100..107.
            blocks.append(SimData(address=DECOY_BASE, count=1,
                                  values=list(DECOY_VALUES),
                                  datatype=DataType.REGISTERS))
        self.device = SimDevice(id=DEVICE_ID, simdata=blocks)
        self.server = ModbusTcpServer(
            context=self.device, address=("0.0.0.0", port))

        # Independent safety channel (HIGH DAM only). Bound to LOOPBACK, so it
        # is on the safety network, unreachable from the control network the
        # remote attacker lives on. Carries the true level out to the SIS and
        # the SIS trip command back in. The attacker on `port` cannot touch it.
        self.safety_port = safety_port
        self.safety_server = None
        if safety_port is not None:
            s_hr = SimData(address=0, count=S_NREGS, values=0,
                           datatype=DataType.REGISTERS)
            self.safety_device = SimDevice(id=DEVICE_ID, simdata=[s_hr])
            self.safety_server = ModbusTcpServer(
                context=self.safety_device, address=("127.0.0.1", safety_port))

        # history for plotting / later metrics
        self.t_hist: list[float] = []
        self.level_hist: list[float] = []      # TRUE level (physics)
        self.reported_hist: list[float] = []   # what the operator HMI saw
        self.pump_hist: list[int] = []
        self.gate_hist: list[int] = []
        # D1 engineering-unit / generation telemetry history (derived)
        self.elev_hist: list[float] = []       # reservoir elevation (m)
        self.river_hist: list[float] = []      # river inflow (m^3/s)
        self.turbine_hist: list[float] = []    # turbine discharge (m^3/s)
        self.gen_hist: list[float] = []        # generation (MW)

    async def _write_regs(self, start: int, values: list[int]) -> None:
        await self.server.async_setValues(DEVICE_ID, 3, start, values)

    async def _read_regs(self, start: int, count: int) -> list[int]:
        return await self.server.async_getValues(DEVICE_ID, 3, start, count)

    async def _safety_write(self, start: int, values: list[int]) -> None:
        await self.safety_server.async_setValues(DEVICE_ID, 3, start, values)

    async def _safety_read(self, start: int, count: int) -> list[int]:
        return await self.safety_server.async_getValues(DEVICE_ID, 3, start, count)

    async def start(self, listen: bool = True) -> None:
        # The register store (server.context) works whether or not the TCP
        # listener is running; listen=False lets an in-process harness drive
        # many dams fast without binding ports.
        if listen:
            await self.server.serve_forever(background=True)
            if self.safety_server is not None:
                await self.safety_server.serve_forever(background=True)
        # publish the initial register image (setpoints + starting level)
        regs = [0] * N_REGS
        regs[R_LEVEL] = int(round(self.physics.level * 10))
        regs[R_PUMP] = 1
        regs[R_GATE] = 0
        regs[R_SP_LOW] = int(round(self.sp_low * 10))
        regs[R_SP_HIGH] = int(round(self.sp_high * 10))
        regs[R_LEVEL_HMI] = int(round(self.physics.level * 10))
        if self.decoy:
            # D7 honeytoken HT-3: regs 14-15 look like maintenance status words
            # at the tail of the process image; nothing legitimate reads them.
            regs[R_HT_MAINT], regs[R_HT_FW] = HT_TAIL_VALUES
        await self._write_regs(0, regs)
        if self.safety_server is not None:
            await self._safety_write(0, [int(round(self.physics.level * 10)), 0]
                                     + [0] * (S_NREGS - 2))
        if listen:
            print(f"[{self.name}] PLC Modbus/TCP server listening on "
                  f"0.0.0.0:{self.port}  (holding registers 0..{N_REGS - 1})")
            if self.safety_server is not None:
                print(f"[{self.name}] independent SIS safety channel on "
                      f"127.0.0.1:{self.safety_port} (loopback/isolated)")

    async def tick(self, t: float, show_hmi: bool) -> None:
        # 0) The operator HMI polls the REPORTED register (reg 5). Read it first,
        #    before the PLC refreshes it, so it reflects whatever an attacker may
        #    have written into it during the last interval (Manipulation of View).
        reported = (await self._read_regs(R_LEVEL_HMI, 1))[0] / 10.0

        # 1) Read the live control image. The actuator registers hold whatever
        #    value was last written during the PAST scan interval — the PLC's
        #    own output, or an attacker's injected command (FC 06/16). The
        #    physical pump/gate held that state while the water responded.
        regs = await self._read_regs(0, 7)
        cur_pump, cur_gate = regs[R_PUMP], regs[R_GATE]
        sp_low = regs[R_SP_LOW] / 10.0
        sp_high = regs[R_SP_HIGH] / 10.0
        inhibited = regs[R_SAFETY_INHIBIT] != 0

        # 2) Safety arbitration. Two layers, from the TRUE level (not reg 5):
        #    - PLC/BPCS software safety: trips at DANGER unless Attack 4 has
        #      inhibited it (reg 6). Lives on the control network, so it can be
        #      switched off by the attacker.
        #    - independent SIS: if present, it reads the true level on the
        #      loopback safety channel and raises S_TRIP. The attacker on the
        #      control port cannot reach or inhibit it.
        plc_safety = (self.physics.level >= DANGER_LEVEL) and not inhibited
        sis_trip = False
        if self.safety_server is not None:
            sis_trip = (await self._safety_read(S_TRIP, 1))[0] != 0
        relief = plc_safety or sis_trip

        # 3) Physics advances under the actuator state that was in effect, plus
        #    the emergency relief if any safety layer is calling for it.
        new_level = self.physics.step(cur_pump, cur_gate, relief=relief)
        true_r = int(round(new_level * 10))
        await self._write_regs(R_LEVEL, [true_r])
        # The legitimate sensor keeps reporting the truth to the HMI mirror.
        # Under Attack 2 the attacker overwrites reg 5 again before the next poll.
        await self._write_regs(R_LEVEL_HMI, [true_r])
        # Publish the true level to the isolated SIS channel (independent sensor).
        if self.safety_server is not None:
            await self._safety_write(S_LEVEL, [true_r])
        self.peak = max(self.peak, new_level)
        if new_level >= DANGER_LEVEL:
            self.overflowed = True
        if new_level >= SPILL_LEVEL:
            self.spilled = True

        # 4) The PLC reads the new level and the (possibly tampered) setpoints,
        #    then re-asserts its control output EVERY scan, like a real PLC.
        #    Because it writes every scan, control auto-recovers once an attack
        #    stops; while the attack runs, the attacker simply overwrites the
        #    actuator registers again during the next interval and wins.
        pump_cmd, gate_cmd = self.plc.decide(new_level, sp_low, sp_high)
        await self._write_regs(R_PUMP, [pump_cmd, gate_cmd])

        # 4b) D1 derived telemetry: engineering units + a turbine->generation loop.
        #     ALL derived from the level/flow the sim already computed; none of it
        #     feeds back into the water balance, so control, the 4 attacks and the
        #     3 defenses are untouched. Published read-only into regs 7..13.
        elev_m = ELEV_MIN_M + (new_level / 100.0) * (ELEV_MAX_M - ELEV_MIN_M)
        head_m = max(0.0, elev_m - TAILWATER_M)
        # Generation runs only while the process is under control within the band;
        # loss of control (>= DANGER) or a spill trips it. Feeds the later map.
        self.generating = (new_level < DANGER_LEVEL) and (not self.spilled)
        controlled_release_pct = self.physics.gate_outflow  # %/tick via spillway gate
        turbine_pct = (min(controlled_release_pct, TURBINE_CAP_PCT)
                       if self.generating else 0.0)

        def _m3s(pct_per_tick):
            return (pct_per_tick / self.dt) * FLOW_SCALE

        river_m3s = _m3s(self.physics.river_inflow)
        turbine_m3s = _m3s(turbine_pct)
        total_outflow_m3s = _m3s(self.physics.gate_outflow + self.physics.relief_outflow)
        gen_mw = (RHO * G * turbine_m3s * head_m * GEN_EFF / 1e6) if self.generating else 0.0
        # Limit switches reflect the ACTUAL gate position (real field signals).
        limit_bits = (1 if cur_gate <= 0 else 0) | ((1 if cur_gate >= 100 else 0) << 1)
        await self._write_regs(R_RIVER_INFLOW, [
            int(round(river_m3s * 10)),         # 7  river inflow m^3/s x10
            int(cur_gate),                      # 8  gate position feedback %
            int(limit_bits),                    # 9  limit switches bitfield
            int(round(turbine_m3s * 10)),       # 10 turbine discharge m^3/s x10
            int(round(gen_mw * 10)),            # 11 generation MW x10
            int(round(elev_m * 10)),            # 12 reservoir elevation m x10
            int(round(total_outflow_m3s * 10)), # 13 total outflow m^3/s x10
        ])

        # F1: the PLC re-asserts the high-high danger ALARM every scan from the
        # TRUE level. Written separately (reg 16) so it never touches the
        # honeytoken tail 14-15. Attack 5 overwrites it with 0 to suppress it.
        await self._write_regs(R_DANGER_ALARM,
                               [1 if new_level >= DANGER_LEVEL else 0])

        # 5) Record history and render the operator HMI (shows the REPORTED
        #    value; the actual level is annotated for our ground-truth view).
        self.t_hist.append(t)
        self.level_hist.append(new_level)
        self.reported_hist.append(reported)
        self.pump_hist.append(cur_pump)
        self.gate_hist.append(cur_gate)
        self.relief_hist.append(1 if relief else 0)
        self.elev_hist.append(elev_m)
        self.river_hist.append(river_m3s)
        self.turbine_hist.append(turbine_m3s)
        self.gen_hist.append(gen_mw)
        if show_hmi:
            spoofed = abs(new_level - reported) >= 5.0
            if new_level >= SPILL_LEVEL:
                flag = "  !! OVERFLOW / SPILL !!"
            elif relief:
                flag = "  >> SIS/SAFETY RELIEF ENGAGED <<"
            elif new_level >= DANGER_LEVEL:
                flag = "  !! DANGER !!"
            else:
                flag = ""
            note = f"   (actual {new_level:4.1f}%)" if spoofed else ""
            gen_txt = f"{gen_mw:5.1f}MW" if self.generating else " TRIP "
            print(f"[{self.name}] t={t:6.1f}s  HMI shows [{_bar(reported)}] "
                  f"{reported:5.1f}%{note}  PUMP:{'ON ' if cur_pump else 'OFF'}  "
                  f"GATE:{cur_gate:3d}%  ELEV:{elev_m:5.1f}m  GEN:{gen_txt}  "
                  f"{'INHIB' if inhibited else 'safe '}{flag}")

    async def stop(self) -> None:
        await self.server.shutdown()
        if self.safety_server is not None:
            await self.safety_server.shutdown()

    # -- outputs --------------------------------------------------------------
    def save_plot(self, path: str) -> None:
        fig, ax = plt.subplots(figsize=(10, 5))
        ax.axhspan(self.sp_low, self.sp_high, color="#4CAF50", alpha=0.12,
                   label=f"control band {self.sp_low:.0f}-{self.sp_high:.0f}%")
        ax.axhline(self.sp_high, color="#2E7D32", lw=1, ls="--")
        ax.axhline(self.sp_low, color="#2E7D32", lw=1, ls="--")
        ax.axhline(DANGER_LEVEL, color="#C62828", lw=1.2, ls=":",
                   label=f"danger {DANGER_LEVEL:.0f}%")
        ax.axhline(SPILL_LEVEL, color="#8B0000", lw=1.2, ls="-", alpha=0.6,
                   label=f"spill / overflow {SPILL_LEVEL:.0f}%")
        # Shade the intervals where the emergency relief (SIS/safety) was engaged.
        if any(self.relief_hist):
            ax.fill_between(self.t_hist, 0, 100,
                            where=[bool(r) for r in self.relief_hist],
                            color="#9C27B0", alpha=0.10, label="SIS/safety relief")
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
        # Columns are ADDITIVE: the original t,level,reported,pump,gate come
        # first (consumers that read by name — impact/consequence.py — are
        # unaffected); the D1 engineering-unit columns are appended.
        with open(path, "w") as f:
            f.write("t,level,reported,pump,gate,"
                    "elev_m,river_m3s,turbine_m3s,gen_mw\n")
            for t, l, r, p, g, e, ri, tb, gn in zip(
                    self.t_hist, self.level_hist, self.reported_hist,
                    self.pump_hist, self.gate_hist, self.elev_hist,
                    self.river_hist, self.turbine_hist, self.gen_hist):
                f.write(f"{t:.2f},{l:.1f},{r:.1f},{p},{g},"
                        f"{e:.1f},{ri:.1f},{tb:.1f},{gn:.1f}\n")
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
        if self.spilled:
            status = "OVERFLOW / SPILL (incident)"
        elif any(self.relief_hist):
            status = "DANGER reached but SIS/safety RELIEF prevented spill"
        elif self.overflowed:
            status = "reached DANGER"
        else:
            status = "in safe band"
        print(f"[{self.name}] SUMMARY: level min={lo:.1f}%  max={hi:.1f}%  "
              f"peak={self.peak:.1f}%  samples={len(self.level_hist)}  -> {status}")


async def run(args: argparse.Namespace) -> None:
    dam = Dam(name=args.name, port=args.port,
              sp_low=args.low, sp_high=args.high, start_level=args.start,
              safety_port=args.safety_port, dt=args.dt, river_amp=args.river_var,
              decoy=args.decoy)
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
               default_port: int = 5020,
               default_safety_port=None) -> argparse.Namespace:
    p = argparse.ArgumentParser(
        description=f"{default_name} water-control simulation.")
    p.add_argument("--name", default=default_name, help="dam label for HMI/plots")
    p.add_argument("--port", type=int, default=default_port, help="Modbus/TCP port")
    p.add_argument("--safety-port", type=int, default=default_safety_port,
                   help="loopback port for the independent SIS safety channel "
                        "(enables the isolated channel; run defense/sis.py on it)")
    p.add_argument("--low", type=float, default=30.0, help="low setpoint %%")
    p.add_argument("--high", type=float, default=80.0, help="high setpoint %%")
    p.add_argument("--start", type=float, default=55.0, help="starting level %%")
    p.add_argument("--dt", type=float, default=0.1,
                   help="seconds per simulation tick")
    p.add_argument("--river-var", type=float, default=RIVER_VAR_AMP,
                   help="river/catchment inflow variation amplitude (%%/tick); "
                        "0 = constant nominal inflow")
    p.add_argument("--decoy", action="store_true",
                   help="D7: serve honeytoken registers (14-15 + decoy maintenance "
                        "block %d..%d) for the honeypot sensor" % (DECOY_BASE, DECOY_BASE + 7))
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
        # HIGH DAM provides the independent SIS safety channel by default.
        asyncio.run(run(parse_args(default_safety_port=5021)))
    except KeyboardInterrupt:
        pass
