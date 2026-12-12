# Copyright 2026 Apheleia
#
# Description:
# Error injection on an XGMII. The UVC MAC sends packets and ordered sets that each break
# one rule of Clause 46, with good frames in between, and the test checks that the checker
# reports exactly those rules.

import avl
import avl_ethernet
import cocotb

EXPECTED = {
    "START_LANE": 1, "CONTROL_IN_FRAME": 1, "ERROR": 1, "IPG": 1, "DIC": 1,
    "RS_FAULT_TX": 1, "LINK_FAULT_RESPONSE": 2, "SEQUENCE_RESERVED": 1, "LPI": 1,
}


class MacSequence(avl_ethernet.MacSequence):
    async def good(self) -> None:
        await self.send(self.random_frame(64))

    async def body(self) -> None:
        await self.good()
        await self.send(self.random_frame(64), start_lane=2)  # START_LANE: Start belongs in lane 0
        await self.good()
        await self.send(self.random_frame(64), terminate=False)  # CONTROL_IN_FRAME: Idle ends the frame
        await self.good()
        await self.send(self.random_frame(64), error_at=20)  # ERROR: an Error control character
        await self.good()
        await self.send(self.random_frame(64), ipg=4)  # IPG: fewer idles than the Deficit Idle Count may delete
        await self.good()
        await self.idle(64)
        # DIC: each 65-octet frame with an 11-octet gap deletes one idle; the fourth is one too many
        for _ in range(5):
            await self.send(self.random_frame(65), ipg=11)
        await self.idle(64)
        await self.good()
        # RS_FAULT_TX: an RS sends Remote Fault only. LINK_FAULT_RESPONSE, here and for the next
        # ordered set: and none at all with no fault on the receive path
        await self.fault("local", columns=2)
        await self.good()
        await self.fault(0x123456, columns=2)  # SEQUENCE_RESERVED: not an ordered set of Table 46-5
        await self.good()
        await self.lpi(16)  # LPI: the link has no Energy-Efficient Ethernet (cfg.eee)
        await self.good()


class example_env(avl.Env):
    def __init__(self, name, parent):
        super().__init__(name, parent)
        self.agent = avl_ethernet.Agent("agent", self)

    async def run_phase(self):
        self.raise_objection()
        cocotb.start_soon(self.timeout(1, units="ms"))
        self.drop_objection()

    async def report_phase(self):
        assert self.agent.checker.counts == EXPECTED, self.agent.checker.counts


@cocotb.test
async def test(dut):
    """Each XGMII rule broken once and reported once"""
    avl.Factory.set_variable("*.agent.hdl", dut.xgmii_if)
    avl.Factory.set_variable("*.agent.cfg.has_mac", True)
    avl.Factory.set_variable("*.agent.cfg.has_phy", True)  # idle: it only keeps the receive path quiet
    avl.Factory.set_variable("*.agent.cfg.has_coverage", True)
    avl.Factory.set_variable("*.agent.cfg.has_trace", True)
    avl.Factory.set_variable("*.agent.cfg.expected_errors", sum(EXPECTED.values()))
    avl.Factory.set_override_by_type(avl_ethernet.MacSequence, MacSequence)

    e = example_env("env", None)
    await e.start()
