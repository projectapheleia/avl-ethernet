# Copyright 2026 Apheleia
#
# Description:
# GMII driven from a capture file. stimulus.pcapng holds an exchange between a station and
# its peer (ARP, a ping, UDP datagrams), as Wireshark shows it. The UVC MAC sends the frames
# the file marks outbound and the UVC PHY the inbound ones, with the spacing of the file's
# timestamps. The scoreboard expects the same frames, and the trace writes what the monitor
# saw to frames.pcapng: open either file in Wireshark.

import os

import avl
import avl_ethernet
import cocotb

STIMULUS = os.path.join(os.path.dirname(__file__), "stimulus.pcapng")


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
    """GMII stimulus and expected frames from a pcapng file; the frames seen written to another"""
    avl.Factory.set_variable("*.agent.hdl", dut.gmii_if)
    avl.Factory.set_variable("*.agent.cfg.has_mac", True)
    avl.Factory.set_variable("*.agent.cfg.has_phy", True)

    # Both sequences send from the file: no sequence is written for this test
    avl.Factory.set_variable("*.mac_seq.capture", STIMULUS)
    avl.Factory.set_variable("*.phy_seq.capture", STIMULUS)
    avl.Factory.set_variable("*.mac_seq.capture_gap", "time")
    avl.Factory.set_variable("*.phy_seq.capture_gap", "time")

    # The scoreboard expects the outbound frames on the transmit path and the inbound ones on the receive path
    avl.Factory.set_variable("*.agent.scoreboard.capture_tx", STIMULUS)
    avl.Factory.set_variable("*.agent.scoreboard.capture_rx", STIMULUS)
    avl.Factory.set_variable("*.agent.scoreboard.strict", True)
    avl.Factory.set_variable("*.agent.scoreboard.min_compares", 7)

    avl.Factory.set_variable("*.agent.cfg.has_trace", True)
    avl.Factory.set_variable("*.agent.trace.pcap", "frames.pcapng")

    e = example_env("env", None)
    await e.start()

    # What was written is what was read, now padded and with its FCS, each frame on its own path
    e.agent.trace.flush()
    seen = avl_ethernet.read_capture("frames.pcapng")
    for d in ("tx", "rx"):
        sent = [r.octets for r in avl_ethernet.read_capture(STIMULUS, direction=d)]
        assert [r.octets for r in seen if r.direction == d] == sent
        assert all(r.interface == f"env.agent {d}" for r in seen if r.direction == d)
    assert all(r.has_fcs and not r.errors for r in seen)

    # ... and when it was read: each frame ended as long after the first as the file says, to within two octets
    for r, s in zip(sorted(seen, key=lambda r: r.time_ps), avl_ethernet.read_capture(STIMULUS), strict=True):
        assert r.octets == s.octets and abs(r.since_ps - s.since_ps) <= 16_000, (r, r.since_ps, s.since_ps)
