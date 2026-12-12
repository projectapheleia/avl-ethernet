# Copyright 2026 Apheleia
#
# Description:
# A 10 Gb/s MAC as the device under test on a 32-bit XGMII. The UVC is the PHY: it drives the
# receive path and watches the transmit path. The test plays the MAC client: it hands frames
# to the transmit client and tells the scoreboard what to expect on the interface, and it
# compares what the receive client delivers with the frames the PHY sequence sent.
# The PHY sequence also signals Local Fault and Remote Fault; the checker judges what the
# DUT sends in response (46.3.4) and the test reads the DUT's link fault status.

import random

import avl
import avl_ethernet
import cocotb
from avl_ethernet import Frame
from cocotb.clock import Clock
from cocotb.triggers import FallingEdge, Timer


class PhySequence(avl_ethernet.PhySequence):
    async def body(self) -> None:
        await self.idle(64)  # let the DUT leave reset
        for size in range(64, 72):  # Terminate in every lane
            await self.send(self.random_frame(size))

        # Local Fault: the DUT must answer with Remote Fault on the transmit path
        await self.fault("local", columns=300)
        await self.idle(4 * 160)  # 128 columns without a fault clear it
        for _ in range(6):
            await self.send(self.random_frame())

        # Remote Fault: the DUT must send Idle and hold its frames back
        await self.fault("remote", columns=300)
        await self.idle(4 * 160)

        # Frames the MAC must report to its client as bad: a wrong FCS, and an Error control character
        await self.send(Frame(dst="02-00-00-00-00-02", payload=bytes(range(100)), fcs=0x12345678))
        await self.send(self.random_frame(200), error_at=50)
        await self.send(self.random_frame(64))


class example_env(avl.Env):
    def __init__(self, name, parent):
        super().__init__(name, parent)
        self.dut = cocotb.top
        self.agent = avl_ethernet.Agent("agent", self)
        self.received = []  # (octets, rx_error) for each frame the receive client delivered
        self.link_fault = []  # the DUT's link fault status, each value once as it changes

    async def transmit(self, octets: bytes) -> None:
        """Give one frame to the transmit client, four octets per cycle while it is ready"""
        dut = self.dut
        for i in range(0, len(octets), 4):
            word = octets[i:i + 4]
            dut.tx_valid.value = 1
            dut.tx_data.value = int.from_bytes(word, "little")
            dut.tx_keep.value = (1 << len(word)) - 1
            dut.tx_last.value = int(i + 4 >= len(octets))
            taken = False
            while not taken:
                taken = dut.tx_ready.value == 1  # the DUT takes the word on the next rising edge
                await FallingEdge(dut.clk)
        dut.tx_valid.value = 0
        dut.tx_last.value = 0

    async def receive(self) -> None:
        """Collect the frames of the receive client and follow the link fault status"""
        dut = self.dut
        octets = bytearray()
        while True:
            await FallingEdge(dut.xgmii_if.rx_clk)
            if dut.rx_valid.value == 1:
                n = int(dut.rx_keep.value).bit_count()
                octets += int(dut.rx_data.value).to_bytes(4, "little")[:n]
                if dut.rx_last.value == 1:
                    self.received.append((bytes(octets), int(dut.rx_error.value)))
                    octets = bytearray()
            if not dut.link_fault.value.is_resolvable:
                continue  # still in reset
            status = int(dut.link_fault.value)
            if not self.link_fault or self.link_fault[-1] != status:
                self.link_fault.append(status)

    async def run_phase(self):
        self.raise_objection()
        dut = self.dut
        cocotb.start_soon(self.timeout(500, units="us"))
        cocotb.start_soon(Clock(dut.clk, 3200, "ps").start())
        cocotb.start_soon(self.receive())
        await Timer(20, "ns")
        dut.rst_n.value = 1
        await FallingEdge(dut.clk)

        # The DUT adds the FCS. Frames go on through the link faults: the DUT holds them back.
        for size in tuple(range(64, 72)) + (None,) * 40:
            frame = Frame.random(size or random.randint(64, 400), src="02-00-00-00-00-02")
            self.agent.scoreboard.expect("tx", frame)
            await self.transmit(frame.pack()[:-4])

        await Timer(1, "us")
        self.drop_objection()

    async def report_phase(self):
        sent = self.agent.phy_seq.sent
        assert len(self.received) == len(sent), f"{len(self.received)} frames received by the client, {len(sent)} sent"
        for n, (item, (octets, error)) in enumerate(zip(sent, self.received, strict=True)):
            want = bytearray(item.data())
            assert len(octets) == len(want), f"receive frame {n}: {len(octets)} octets, {len(want)} sent"
            if item.error_at is not None:  # the Error character takes the place of this octet
                want[item.error_at] = octets[item.error_at]
            assert octets == want, f"receive frame {n}: the client's octets differ from those sent"
            bad = item.error_at is not None or not Frame.unpack(item.data()).fcs_ok
            assert error == bad, f"receive frame {n}: rx_error is {error}, expected {int(bad)}"
        self.info(f"{len(self.received)} frames delivered to the receive client, {sum(e for _, e in self.received)} with rx_error")
        self.info(f"link fault status of the DUT: {self.link_fault}")
        assert self.link_fault == [0, 1, 0, 2, 0], self.link_fault
        assert self.agent.checker.counts == {"FCS": 1, "ERROR": 1}, self.agent.checker.counts


@cocotb.test
async def test(dut):
    """XGMII MAC DUT with the UVC as the PHY"""
    avl.Factory.set_variable("*.agent.hdl", dut.xgmii_if)
    avl.Factory.set_variable("*.agent.cfg.has_phy", True)
    avl.Factory.set_variable("*.agent.cfg.has_trace", True)
    avl.Factory.set_variable("*.agent.cfg.has_coverage", True)
    avl.Factory.set_variable("*.agent.cfg.expected_errors", 2)  # the bad FCS and the Error character, both sent on purpose
    avl.Factory.set_variable("*.phy_seq.max_size", 400)
    # This DUT finishes the frame it is sending before it answers a fault: allow it a 400-octet frame
    avl.Factory.set_variable("*.agent.cfg.link_fault_latency", 128)
    avl.Factory.set_variable("*.agent.scoreboard.min_compares", 48)
    avl.Factory.set_variable("*.agent.scoreboard.strict", "tx")  # the DUT sends nothing it was not given
    avl.Factory.set_override_by_type(avl_ethernet.PhySequence, PhySequence)

    e = example_env("env", None)
    await e.start()
