# Copyright 2026 Apheleia
#
# Description:
# Apheleia Verification Library Ethernet clocks and transfer timing.
#
# Every component reaches the pins through a Tick: the point in each clock period at which
# the drivers launch the next transfer and the monitor reads the last one.
#
# * One transfer per clock (MII, GMII, XGMII single data rate): the falling edge. A design
#   that launches on the rising edge is stable there, and a design that samples on the rising
#   edge finds the UVC's data centred on it.
# * Two transfers per clock (XGMII as Clause 46 defines it): a quarter period after each
#   edge, so the UVC's data is centred on the edges and edge-launched data is stable.
#
# At a Tick the monitor reads before the drivers' writes take effect, so the UVC sees the
# same stream whichever side drives it.

"""Generate clocks and find the transfer points of an interface.

``Tick`` waits for the next transfer point of one direction and ``clock`` drives a
free-running clock. ``now_ps`` gives the simulation time in ps."""

from __future__ import annotations

import cocotb.utils
from cocotb.triggers import FallingEdge, Timer


def now_ps() -> int:
    """Simulation time in ps."""
    return int(cocotb.utils.get_sim_time("ps"))


async def clock(signals: list, period_ps: int, start_ps: int = 0) -> None:
    """Drive one or more signals as a free-running clock, low first.

    :param signals: Clock signal handles, driven together.
    :param period_ps: Period in ps (even).
    :param start_ps: Delay before the first rising edge."""
    half = period_ps // 2
    for s in signals:
        s.value = 0
    await Timer(start_ps + half, "ps")
    while True:
        for s in signals:
            s.value = 1
        await Timer(half, "ps")
        for s in signals:
            s.value = 0
        await Timer(period_ps - half, "ps")


class Tick:
    """The transfer points of one direction."""

    def __init__(self, clk, ddr: bool, transfer_ps: int) -> None:
        """Follow one clock.

        :param clk: Clock signal handle.
        :param ddr: Two transfers per clock period.
        :param transfer_ps: Nominal time of one transfer in ps."""
        self.clk = clk
        self.ddr = ddr
        self.offset_ps = max(1, transfer_ps // 2)
        """With ``ddr``, the delay from a clock edge to the transfer point."""
        self.count = 0
        """Transfer points seen by this object."""

    async def wait(self) -> None:
        """Wait for the next transfer point."""
        if self.ddr:
            await self.clk.value_change
            await Timer(self.offset_ps, "ps")
        else:
            await FallingEdge(self.clk)
        self.count += 1


__all__ = ["Tick", "clock", "now_ps"]
