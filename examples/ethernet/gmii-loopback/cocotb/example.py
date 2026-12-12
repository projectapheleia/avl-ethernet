# Copyright 2026 Apheleia
#
# Description:
# GMII loopback: the UVC MAC sends frames, the UVC PHY returns each one on the receive path,
# and the monitor, checker and scoreboard watch both directions.

import avl
import avl_ethernet
import cocotb


class DirectedSequence(avl_ethernet.MacSequence):
    async def body(self) -> None:
        # The smallest and the largest basic frame, then a VLAN-tagged one
        await self.send(self.random_frame(64))
        await self.send(self.random_frame(1518))
        await self.send(self.random_frame(128, tags=[(0x8100, 5)]))

        # A frame built field by field: a length in Length/Type, padded to the minimum size
        await self.send(avl_ethernet.Frame(dst="ff-ff-ff-ff-ff-ff", src=self.address, payload=b"hello"))

        # Random sizes, back to back at the minimum inter-packet gap
        for _ in range(20):
            await self.send(self.random_frame())


class example_env(avl.Env):
    def __init__(self, name, parent):
        super().__init__(name, parent)
        self.agent = avl_ethernet.Agent("agent", self)

    async def run_phase(self):
        self.raise_objection()
        cocotb.start_soon(self.timeout(1, units="ms"))
        self.drop_objection()


@cocotb.test
async def test(dut):
    """GMII loopback through the UVC PHY"""
    avl.Factory.set_variable("*.agent.hdl", dut.gmii_if)
    avl.Factory.set_variable("*.agent.cfg.has_mac", True)
    avl.Factory.set_variable("*.agent.cfg.has_phy", True)
    avl.Factory.set_variable("*.agent.cfg.phy_loopback", True)
    avl.Factory.set_variable("*.agent.scoreboard.loopback", "tx")  # every transmit frame must come back
    avl.Factory.set_variable("*.agent.scoreboard.min_compares", 24)
    avl.Factory.set_variable("*.agent.cfg.has_trace", True)  # env.agent.trace.log / .csv, see the trace docs
    avl.Factory.set_override_by_type(avl_ethernet.MacSequence, DirectedSequence)

    e = example_env("env", None)
    await e.start()
