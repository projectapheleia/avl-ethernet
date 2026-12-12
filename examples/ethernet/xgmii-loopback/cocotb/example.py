# Copyright 2026 Apheleia
#
# Description:
# XGMII (10 Gb/s, 32-bit) loopback: the UVC MAC sends frames, the UVC PHY returns each one on the receive path,
# and the monitor, checker and scoreboard watch both directions.
# The test has no sequence of its own: the default body sends random frames, whose sizes
# put Terminate in every lane, so Start is kept in lane 0 with the Deficit Idle Count.
# Coverage is on: coverage.json is written at the end of the run. The trace also writes
# the frames to frames.pcap.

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
    """XGMII (10 Gb/s, 32-bit) loopback through the UVC PHY"""
    avl.Factory.set_variable("*.agent.hdl", dut.xgmii_if)
    avl.Factory.set_variable("*.agent.cfg.has_mac", True)
    avl.Factory.set_variable("*.agent.cfg.has_phy", True)
    avl.Factory.set_variable("*.agent.cfg.phy_loopback", True)
    avl.Factory.set_variable("*.mac_seq.n_items", 40)  # the default body: random frames
    avl.Factory.set_variable("*.mac_seq.max_size", 200)
    avl.Factory.set_variable("*.agent.cfg.has_coverage", True)
    avl.Factory.set_variable("*.agent.cfg.has_trace", True)
    avl.Factory.set_variable("*.agent.trace.pcap", "frames.pcap")
    avl.Factory.set_variable("*.agent.scoreboard.loopback", "tx")
    avl.Factory.set_variable("*.agent.scoreboard.min_compares", 40)

    e = example_env("env", None)
    await e.start()
