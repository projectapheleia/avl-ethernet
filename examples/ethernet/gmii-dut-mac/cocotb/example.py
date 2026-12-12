# Copyright 2026 Apheleia
#
# Description:
# A MAC as the device under test on a GMII. The UVC is the PHY: it drives the receive path
# and watches the transmit path. The test plays the MAC client on both sides of the DUT:
# it hands frames to the transmit client and tells the scoreboard what to expect on the
# interface, and it collects what the receive client delivers and compares that with the
# frames the PHY sequence sent.

import avl
import avl_ethernet
import cocotb
from avl_ethernet import Frame
from cocotb.clock import Clock
from cocotb.triggers import FallingEdge, Timer


class PhySequence(avl_ethernet.PhySequence):
    async def body(self) -> None:
        await self.idle(40)  # let the DUT leave reset
        for size in (64, 65, 127, 1518):
            await self.send(self.random_frame(size))
        for _ in range(12):
            await self.send(self.random_frame())

        # Two frames the MAC must report to its client as bad: a wrong FCS, and RX_ER during the frame
        await self.send(Frame(dst="02-00-00-00-00-02", payload=bytes(range(100)), fcs=0x12345678))
        await self.send(self.random_frame(200), error_at=50)
        await self.false_carrier(2)  # between frames: nothing for the MAC to receive
        await self.send(self.random_frame(64))


class example_env(avl.Env):
    def __init__(self, name, parent):
        super().__init__(name, parent)
        self.dut = cocotb.top
        self.agent = avl_ethernet.Agent("agent", self)
        self.received = []  # (octets, rx_error) for each frame the receive client delivered

    async def transmit(self, octets: bytes) -> None:
        """Give one frame to the transmit client, an octet per cycle while it is ready"""
        dut = self.dut
        for i, octet in enumerate(octets):
            dut.tx_valid.value = 1
            dut.tx_data.value = octet
            dut.tx_last.value = int(i == len(octets) - 1)
            taken = False
            while not taken:
                taken = dut.tx_ready.value == 1  # the DUT takes the octet on the next rising edge
                await FallingEdge(dut.clk)
        dut.tx_valid.value = 0
        dut.tx_last.value = 0

    async def receive(self) -> None:
        """Collect the frames of the receive client"""
        dut = self.dut
        octets = bytearray()
        while True:
            await FallingEdge(dut.gmii_if.rx_clk)
            if dut.rx_valid.value == 1:
                octets.append(int(dut.rx_data.value))
                if dut.rx_last.value == 1:
                    self.received.append((bytes(octets), int(dut.rx_error.value)))
                    octets = bytearray()

    async def run_phase(self):
        self.raise_objection()
        dut = self.dut
        cocotb.start_soon(self.timeout(1, units="ms"))
        cocotb.start_soon(Clock(dut.clk, 8, "ns").start())
        cocotb.start_soon(self.receive())
        await Timer(100, "ns")
        dut.rst_n.value = 1
        await FallingEdge(dut.clk)

        # The DUT adds the pad and the FCS: the client gives it the rest of the frame
        for size in (64, 65, 300, 1518) + (None,) * 12:
            frame = Frame.random(size, src="02-00-00-00-00-02")
            self.agent.scoreboard.expect("tx", frame)
            await self.transmit(frame.pack()[:-4])

        # A frame shorter than the minimum: the DUT pads it to 64 octets
        short = Frame(dst="ff-ff-ff-ff-ff-ff", src="02-00-00-00-00-02", payload=b"hello", pad=False)
        self.agent.scoreboard.expect("tx", Frame(dst=short.dst, src=short.src, payload=b"hello"))
        await self.transmit(short.pack()[:-4])

        await Timer(20, "us")
        self.drop_objection()

    async def report_phase(self):
        sent = self.agent.phy_seq.sent
        assert len(self.received) == len(sent), f"{len(self.received)} frames received by the client, {len(sent)} sent"
        for n, (item, (octets, error)) in enumerate(zip(sent, self.received, strict=True)):
            assert octets == item.data(), f"receive frame {n}: the client's octets differ from those sent"
            bad = item.error_at is not None or not Frame.unpack(item.data()).fcs_ok
            assert error == bad, f"receive frame {n}: rx_error is {error}, expected {int(bad)}"
        self.info(f"{len(self.received)} frames delivered to the receive client, {sum(e for _, e in self.received)} with rx_error")
        assert self.agent.checker.counts == {"FCS": 1, "ERROR": 1}, self.agent.checker.counts


@cocotb.test
async def test(dut):
    """GMII MAC DUT with the UVC as the PHY"""
    avl.Factory.set_variable("*.agent.hdl", dut.gmii_if)
    avl.Factory.set_variable("*.agent.cfg.has_phy", True)
    avl.Factory.set_variable("*.agent.cfg.has_trace", True)
    avl.Factory.set_variable("*.agent.cfg.expected_errors", 2)  # the bad FCS and the RX_ER, both sent on purpose
    avl.Factory.set_variable("*.phy_seq.max_size", 400)
    avl.Factory.set_variable("*.agent.scoreboard.min_compares", 17)
    avl.Factory.set_variable("*.agent.scoreboard.strict", "tx")  # the DUT sends nothing it was not given
    avl.Factory.set_override_by_type(avl_ethernet.PhySequence, PhySequence)

    e = example_env("env", None)
    await e.start()
