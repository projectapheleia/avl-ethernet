# Copyright 2026 Apheleia
#
# Description:
# Apheleia Verification Library Ethernet frame scoreboard.
#
# Compares the frames the monitor sees with the frames a test expects, in order, per
# direction. Expectations come from the test (expect()) and, in loopback mode, from the
# other direction of the interface.

"""Compare observed frames with the frames expected.

``Scoreboard`` keeps one queue of expected frames per direction and compares each
frame the monitor sees with the head of its queue, octet for octet. It checks the
mismatch and minimum-compare counts at the end of a run."""

from __future__ import annotations

import avl

from ._capture import Record, keep, read_capture
from ._frame import Frame
from ._interface import DIRECTIONS, other
from ._item import SequenceItem


class Scoreboard(avl.Component):
    """Frame scoreboard fed by the monitor.

    Each frame seen on a direction is compared with the next frame expected there, from
    the destination address through the FCS. Expected frames come from:

    * :meth:`expect`, called by the test with what a DUT should send;
    * :meth:`expect_capture`, or ``capture_tx`` and ``capture_rx``: the frames of a pcap or
      pcapng capture file;
    * ``loopback``: every frame seen on one direction is expected on the other, for a
      PHY in loopback (``"tx"``: transmit frames come back on the receive path) or a MAC
      that echoes (``"rx"``).

    A frame seen with nothing expected is counted in ``unexpected`` and, with ``strict``,
    is a mismatch. Packets without an SFD are not frames and are left to the checker."""

    def __init__(self, name: str, parent: avl.Component) -> None:
        """Initialize the scoreboard.

        Factory variables: ``<path>.min_compares`` (fail the test if fewer frames were
        compared, default 0), ``<path>.loopback`` (``"tx"``, ``"rx"`` or None, default None),
        ``<path>.strict`` (a frame with nothing expected is a mismatch: True, or ``"tx"`` or
        ``"rx"`` for one direction only; default False),
        ``<path>.expected_mismatches`` (mismatches a test causes on purpose, default 0),
        ``<path>.capture_tx`` and ``<path>.capture_rx`` (a pcap or pcapng file whose frames
        are expected on that direction, default None; of a pcapng file that marks directions,
        the outbound frames are expected on ``tx`` and the inbound ones on ``rx``).

        :param name: Name of the scoreboard.
        :param parent: Parent component (the agent)."""
        super().__init__(name, parent)
        path = self.get_full_name()
        self.min_compares = avl.Factory.get_variable(f"{path}.min_compares", 0)
        self.loopback = avl.Factory.get_variable(f"{path}.loopback", None)
        self.strict = avl.Factory.get_variable(f"{path}.strict", False)
        self.expected_mismatches = avl.Factory.get_variable(f"{path}.expected_mismatches", 0)
        self.item_port = avl.List()
        self._early: dict[str, list[SequenceItem]] = {d: [] for d in DIRECTIONS}
        self.expected: dict[str, list[bytes]] = {d: [] for d in DIRECTIONS}
        """Octets of the frames still expected, per direction, in order."""
        self.compares = 0
        """Frames compared."""
        self.mismatches = 0
        """Frames that differed from the one expected."""
        self.unexpected = 0
        """Frames seen with none expected."""
        self.check_export = avl.Port("check_export", self)
        """``(item, verdict)`` for each frame: ``"match"``, ``"MISMATCH"``, ``"unexpected"`` (none
        expected, and that is an error) or ``"not compared"`` (none expected)."""
        for d in DIRECTIONS:
            capture = avl.Factory.get_variable(f"{path}.capture_{d}", None)
            if capture:
                self.expect_capture(d, capture, capture_direction=d, unmarked=True)

    def expect(self, direction: str, frame: Frame | bytes) -> None:
        """Expect a frame on a direction, after those already expected there.

        :param direction: ``"tx"`` (MAC to PHY) or ``"rx"`` (PHY to MAC).
        :param frame: The frame, or its octets from the destination address through the FCS."""
        self.expected[direction].append(frame.pack() if isinstance(frame, Frame) else bytes(frame))

    def expect_capture(self, direction: str, capture: str | list[Record], interface: str | int | None = None,
                       capture_direction: str | None = None, fcs: bool | None = None, unmarked: bool = False) -> int:
        """Expect the frames of a pcap or pcapng capture file on a direction, in file order.

        Each frame is expected as it is on the wire: one the file holds without its FCS is
        padded to the minimum size and given a correct one. A record a pcapng file
        marks as having had no SFD is left out: such a packet is never compared.

        :param direction: ``"tx"`` (MAC to PHY) or ``"rx"`` (PHY to MAC).
        :param capture: The file, or records from :func:`~avl_ethernet._capture.read_capture`.
        :param interface: Take only the frames of this interface of the file (pcapng).
        :param capture_direction: Take only the frames the file marks ``"tx"`` or ``"rx"`` (pcapng).
        :param fcs: Whether the frames of the file end with their FCS; None finds out.
        :param unmarked: With ``capture_direction``, also take the frames the file gives no direction.
        :return: The number of frames added."""
        whole = capture if isinstance(capture, list) else read_capture(capture, fcs=fcs)
        records = [r for r in whole if keep(r, interface, capture_direction, unmarked) and "sfd" not in r.errors]
        for rec in records:
            self.expect(direction, rec.octets)
        return len(records)

    def _unexpected(self, item: SequenceItem, bad: bool) -> None:
        self.unexpected += 1
        self.check_export.write((item, "unexpected" if bad else "not compared"))
        if bad:
            self.mismatches += 1
            self.error(f"{item.direction} packet #{item.txn}: {len(item.octets)} octets seen, none expected")

    def _compare(self, item: SequenceItem) -> None:
        d = item.direction
        if self.loopback == d:
            early = self._early[other(d)]
            while early and early[0].time_ps < item.time_ps:
                self._unexpected(early.pop(0), True)  # it began before this frame did: not its echo
            if item.aborted is not None:
                pass  # a loopback returns whole packets only
            elif early:
                # The returned frame was reported first (a loopback with no delay): compare it now
                self._judge(early.pop(0), bytes(item.octets))
            else:
                self.expected[other(d)].append(bytes(item.octets))
            if not self.expected[d]:
                return  # the source direction of a loopback is compared only if the test expects frames there
        if self.loopback == other(d) and item.aborted is not None:
            self.check_export.write((item, "not compared"))  # not a whole packet: nothing to compare it with
            if self.expected[d] and self.expected[d][0].startswith(bytes(item.octets)):
                self.expected[d].pop(0)  # the frame it was the beginning of will not come back whole
            return
        if not self.expected[d]:
            if self.loopback == other(d):
                self._early[d].append(item)  # its source may be reported in the same instant
            else:
                self._unexpected(item, self.strict in (True, d))
            return
        self._judge(item, self.expected[d].pop(0))

    def _judge(self, item: SequenceItem, want: bytes) -> None:
        d = item.direction
        self.compares += 1
        if want == bytes(item.octets):
            self.check_export.write((item, "match"))
            return
        self.mismatches += 1
        self.check_export.write((item, "MISMATCH"))
        at = next((i for i, (a, b) in enumerate(zip(want, item.octets, strict=False)) if a != b), min(len(want), len(item.octets)))
        self.error(f"{d} packet #{item.txn}: {len(item.octets)} octets seen, {len(want)} expected; first "
                   f"difference at octet {at}: seen {item.octets[at:at + 8].hex(' ')}, expected {want[at:at + 8].hex(' ')}")

    async def run_phase(self) -> None:
        """Compare frames as the monitor reports them."""
        while True:
            item = await self.item_port.blocking_pop()
            if item.sfd_ok:
                self._compare(item)

    async def report_phase(self) -> None:
        """Report the counts and enforce the test's scoreboard requirements.

        :raises AssertionError: If the mismatch count differs from ``expected_mismatches``,
            frames are still expected or fewer than ``min_compares`` were compared."""
        for early in self._early.values():
            for item in early:
                self._unexpected(item, True)  # returned by a loopback, never sent
            early.clear()
        left = {d: len(q) for d, q in self.expected.items() if q}
        self.info(f"{self.compares} frames compared, {self.mismatches} mismatches, {self.unexpected} not compared (none expected)"
                  + (f", still expected: {left}" if left else ""))
        if self.mismatches != self.expected_mismatches:
            raise AssertionError(f"{self.get_full_name()}: {self.mismatches} frame mismatch(es), "
                                 f"{self.expected_mismatches} expected")
        if left:
            raise AssertionError(f"{self.get_full_name()}: expected frames never seen: {left}")
        if self.compares < self.min_compares:
            raise AssertionError(f"{self.get_full_name()}: {self.compares} frames compared, at least "
                                 f"{self.min_compares} required")


__all__ = ["Scoreboard"]
