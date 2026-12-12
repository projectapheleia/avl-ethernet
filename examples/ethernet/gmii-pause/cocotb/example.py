# Copyright 2026 Apheleia
#
# Description:
# PAUSE flow control (Annex 31B) on two GMII links. On each the UVC MAC sends a stream of
# frames and the UVC PHY sends PAUSE frames back. The MAC of the first link obeys them
# (cfg.pause_rx, the default): its data frames wait and the checker stays silent. The MAC
# of the second ignores them, and the checker reports each data frame that starts while
# the pause runs.

import avl
import avl_ethernet
import cocotb


class MacSequence(avl_ethernet.MacSequence):
    async def body(self) -> None:
        for _ in range(60):
            await self.send(self.random_frame(64))


class PhySequence(avl_ethernet.PhySequence):
    async def body(self) -> None:
        await self.idle(400)
        await self.pause(8)  # 8 pause_quanta of 512 bit times: 512 octets
        await self.idle(1200)
        await self.pause(0xFFFF)  # the longest pause there is ...
        await self.idle(600)
        await self.pause(0)  # ... ended early


class example_env(avl.Env):
    def __init__(self, name, parent):
        super().__init__(name, parent)
        self.obeys = avl_ethernet.Agent("obeys", self)
        self.ignores = avl_ethernet.Agent("ignores", self)

    async def run_phase(self):
        self.raise_objection()
        cocotb.start_soon(self.timeout(1, units="ms"))
        self.drop_objection()

    async def report_phase(self):
        self.info(f"obeys: {self.obeys.mac.held} frames waited for a pause to end; "
                  f"ignores: {self.ignores.checker.counts.get('PAUSE_RESPONSE', 0)} frames started during a pause")
        assert self.obeys.mac.held == 2
        assert self.obeys.checker.counts == {}, self.obeys.checker.counts
        assert self.ignores.mac.held == 0
        assert set(self.ignores.checker.counts) == {"PAUSE_RESPONSE"}, self.ignores.checker.counts


@cocotb.test
async def test(dut):
    """PAUSE frames obeyed on one GMII link and ignored on another"""
    avl.Factory.set_variable("*.obeys.hdl", dut.obeys_if)
    avl.Factory.set_variable("*.ignores.hdl", dut.ignores_if)
    avl.Factory.set_variable("*.cfg.has_mac", True)
    avl.Factory.set_variable("*.cfg.has_phy", True)
    avl.Factory.set_variable("*.obeys.cfg.has_trace", True)
    avl.Factory.set_variable("*.ignores.cfg.pause_rx", False)
    avl.Factory.set_variable("*.ignores.checker.ignore", ["PAUSE_RESPONSE"])  # reported as warnings
    avl.Factory.set_override_by_type(avl_ethernet.MacSequence, MacSequence)
    avl.Factory.set_override_by_type(avl_ethernet.PhySequence, PhySequence)

    e = example_env("env", None)
    await e.start()
