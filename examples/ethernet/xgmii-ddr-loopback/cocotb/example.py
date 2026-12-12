# Copyright 2026 Apheleia
#
# Description:
# XGMII as Clause 46 clocks it (10 Gb/s, a column on each edge of a 156.25 MHz clock) loopback: the UVC MAC sends frames, the UVC PHY returns each one on the receive path,
# and the monitor, checker and scoreboard watch both directions.

import avl
import avl_ethernet
import cocotb


class example_env(avl.Env):
    def __init__(self, name, parent):
        super().__init__(name, parent)
        self.agent = avl_ethernet.Agent("agent", self)

    async def run_phase(self):
        self.raise_objection()
        cocotb.start_soon(self.timeout(2000, units="us"))
        self.drop_objection()


@cocotb.test
async def test(dut):
    """XGMII as Clause 46 clocks it (10 Gb/s, a column on each edge of a 156.25 MHz clock) loopback through the UVC PHY"""
    avl.Factory.set_variable("*.agent.hdl", dut.xgmii_if)
    avl.Factory.set_variable("*.agent.cfg.has_mac", True)
    avl.Factory.set_variable("*.agent.cfg.has_phy", True)
    avl.Factory.set_variable("*.agent.cfg.phy_loopback", True)
    avl.Factory.set_variable("*.agent.cfg.ddr", True)
    avl.Factory.set_variable("*.mac_seq.n_items", 40)  # the default body: random frames
    avl.Factory.set_variable("*.mac_seq.max_size", 200)
    avl.Factory.set_variable("*.agent.scoreboard.loopback", "tx")
    avl.Factory.set_variable("*.agent.scoreboard.min_compares", 40)

    e = example_env("env", None)
    await e.start()
