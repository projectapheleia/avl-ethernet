# Copyright 2026 Apheleia
#
# Description:
# A PHY as the device under test on an MII. The UVC is the MAC: it drives the transmit path
# and watches both. The DUT is in loopback, so the scoreboard expects every frame of the
# transmit path on the receive path; the DUT sources both clocks.

import avl
import avl_ethernet
import cocotb
from cocotb.clock import Clock


class MacSequence(avl_ethernet.MacSequence):
    async def body(self) -> None:
        await self.idle(16)
        for size in (64, 65, 1518):
            await self.send(self.random_frame(size))
        for _ in range(20):
            await self.send(self.random_frame())

        # TX_ER during a frame: the PHY must pass it on, and the checker reports it on both paths
        await self.send(self.random_frame(100), error_at=30)
        await self.send(self.random_frame(64))


class example_env(avl.Env):
    def __init__(self, name, parent):
        super().__init__(name, parent)
        self.agent = avl_ethernet.Agent("agent", self)

    async def run_phase(self):
        self.raise_objection()
        cocotb.start_soon(self.timeout(10, units="ms"))
        cocotb.start_soon(Clock(cocotb.top.clk, 40, "ns").start())  # 25 MHz: 100 Mb/s
        self.drop_objection()

    async def report_phase(self):
        assert self.agent.checker.counts == {"ERROR": 2}, self.agent.checker.counts


@cocotb.test
async def test(dut):
    """MII PHY DUT in loopback with the UVC as the MAC"""
    avl.Factory.set_variable("*.agent.hdl", dut.mii_if)
    avl.Factory.set_variable("*.agent.cfg.has_mac", True)
    avl.Factory.set_variable("*.agent.cfg.has_trace", True)
    avl.Factory.set_variable("*.agent.cfg.expected_errors", 2)  # the TX_ER sent on purpose, seen on both paths
    avl.Factory.set_variable("*.mac_seq.max_size", 300)
    avl.Factory.set_variable("*.agent.scoreboard.loopback", "tx")
    avl.Factory.set_variable("*.agent.scoreboard.min_compares", 25)
    avl.Factory.set_override_by_type(avl_ethernet.MacSequence, MacSequence)

    e = example_env("env", None)
    await e.start()
