# Copyright 2026 Apheleia
#
# Description:
# Error injection on a GMII. The UVC MAC sends packets that each break one rule, with good
# frames in between, and the test checks that the checker reports exactly those rules.
# The same items inject errors into a DUT; see the checker's rule list in the documentation.

import avl
import avl_ethernet
import cocotb
from avl_ethernet import Frame

EXPECTED = {
    "SFD": 1, "PREAMBLE": 1, "MIN_FRAME": 1, "MAX_FRAME": 1, "FCS": 1, "ERROR": 1, "IPG": 1,
    "LENGTH": 1, "MAC_CONTROL_SIZE": 1, "PAUSE_DA": 1, "CARRIER_EXTEND": 1, "LPI": 1,
}


class MacSequence(avl_ethernet.MacSequence):
    async def good(self) -> None:
        await self.send(self.random_frame(64))

    async def body(self) -> None:
        await self.good()
        await self.send(self.random_frame(64), sfd=None)  # SFD: the packet never starts a frame
        await self.good()
        await self.send(self.random_frame(64), preamble=bytes([0x55] * 5))  # PREAMBLE: 5 octets, not 7
        await self.good()
        await self.send(Frame(payload=bytes(20), ethertype=0x88B5, pad=False))  # MIN_FRAME: 38 octets
        await self.good()
        await self.send(self.random_frame(2001))  # MAX_FRAME: more than cfg.max_frame_size
        await self.good()
        await self.send(Frame(payload=bytes(46), ethertype=0x88B5, fcs=0))  # FCS
        await self.good()
        await self.send(self.random_frame(64), error_at=20)  # ERROR: TX_ER inside the frame
        await self.good()
        await self.send(self.random_frame(64), ipg=6)  # IPG: 6 octets, not 12
        await self.good()
        await self.send(Frame(payload=bytes(100), ethertype=50))  # LENGTH: says 50, carries 100
        await self.good()
        await self.send(Frame.mac_control(0x0001, bytes(60)))  # MAC_CONTROL_SIZE: 80 octets, not 64
        await self.good()
        await self.send(Frame.pause(10, dst="01-80-c2-00-00-0e"))  # PAUSE_DA: not the reserved group address
        await self.good()
        await self.idle(8)
        await self.carrier_extend(4)  # CARRIER_EXTEND: with no frame before it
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
    """Each GMII rule broken once and reported once"""
    avl.Factory.set_variable("*.agent.hdl", dut.gmii_if)
    avl.Factory.set_variable("*.agent.cfg.has_mac", True)
    avl.Factory.set_variable("*.agent.cfg.has_phy", True)  # idle: it only keeps the receive path quiet
    avl.Factory.set_variable("*.agent.cfg.has_coverage", True)
    avl.Factory.set_variable("*.agent.cfg.has_trace", True)
    avl.Factory.set_variable("*.agent.cfg.expected_errors", sum(EXPECTED.values()))
    avl.Factory.set_override_by_type(avl_ethernet.MacSequence, MacSequence)

    e = example_env("env", None)
    await e.start()
