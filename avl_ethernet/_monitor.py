# Copyright 2026 Apheleia
#
# Description:
# Apheleia Verification Library Ethernet monitor.
#
# Passive. Decodes both directions of the interface. Every packet becomes a SequenceItem
# on ``item_export`` when it ends; everything else that happens between packets becomes a
# BusEvent on ``event_export``.

"""Turn pin activity into packets and events.

``Monitor`` decodes the transmit and the receive path independently of the drivers.
Its packet and event streams feed the checker, scoreboard, coverage collector and
trace, and tell the drivers about PAUSE frames and link faults."""

from __future__ import annotations

import avl
import cocotb

from ._bus import Tick, now_ps
from ._codec import FAULT_NAMES, IDLE, START, TERMINATE, GmiiDecoder, RawPacket, XgmiiDecoder
from ._frame import Frame
from ._interface import DIRECTIONS, read
from ._interface import unknown as unknown_bits
from ._item import BusEvent, SequenceItem
from ._rs import LinkFault
from ._spec import Spec


class Monitor(avl.Monitor):
    """Passive monitor of both directions.

    Each packet is written to ``item_export`` as a :class:`~avl_ethernet._item.SequenceItem`
    when it ends, with its direction, octets, parsed frame, preamble length, gap and what
    was wrong with it on the pins. The monitor does not judge it.

    ``event_export`` carries a :class:`~avl_ethernet._item.BusEvent` for what happens
    between packets:

    * ``lpi`` / ``lpi_end``: low power idle begins and ends
    * ``sequence`` / ``sequence_end``: a run of one Sequence ordered set begins (value: lanes
      1 to 3) and ends (XGMII)
    * ``link_fault``: the link fault status of the direction changed (value: ``"ok"``,
      ``"local"``, ``"remote"``, ``"link_interruption"``; XGMII)
    * ``false_carrier``, ``carrier_extend``, ``carrier_extend_error``, ``plca_beacon``,
      ``plca_commit``: MII and GMII inter-frame indications
    * ``reserved``, ``data_outside_frame``, ``sequence_lane``, ``lpi_partial``,
      ``terminate_outside_frame``, ``error_outside_frame``: encodings that do not belong
    * ``unknown``: X or Z on the path"""

    def __init__(self, name: str, parent: avl.Component) -> None:
        """Initialize the monitor.

        :param name: Name of the monitor.
        :param parent: Parent component (the agent)."""
        super().__init__(name, parent)
        path = self.get_full_name()
        self.i_f = avl.Factory.get_variable(f"{path}.i_f", None)
        self.cfg = avl.Factory.get_variable(f"{path}.cfg", None)
        self.spec: Spec = avl.Factory.get_variable(f"{path}.spec", None)
        self.event_export = avl.Port("event_export", self)
        """A :class:`~avl_ethernet._item.BusEvent` for each inter-frame event."""
        self.fault = {d: LinkFault() for d in DIRECTIONS}
        """Link fault signaling state of each direction (XGMII)."""
        self.lpi = {d: False for d in DIRECTIONS}
        """Low power idle is being signalled on the direction."""
        self.packets = {d: 0 for d in DIRECTIONS}
        """Packets seen per direction."""
        self.active = {d: False for d in DIRECTIONS}
        """A packet is in progress on the direction."""
        self._n = 0
        self._seq: dict[str, int | None] = {d: None for d in DIRECTIONS}

    def _event(self, direction: str, kind: str, value=None) -> None:
        self.event_export.write(BusEvent(direction, kind, value, now_ps()))

    def _packet(self, direction: str, raw: RawPacket, t0: int, known: bool) -> None:
        """Publish one packet."""
        item = SequenceItem(f"mon_{self._n}", None)
        item.txn = self._n
        self._n += 1
        self.packets[direction] += 1
        item.direction = direction
        item.time_ps = t0
        item.end_ps = now_ps()
        item.octets = raw.octets
        item.preamble = raw.preamble
        item.sfd = None
        item.sfd_ok = raw.sfd_ok
        item.sfd_lane = raw.sfd_lane
        item.ipg = raw.gap
        item.errors = raw.errors
        item.excess_nibble = raw.excess_nibble
        item.start_lane = raw.start_lane
        item.term_lane = raw.term_lane
        item.aborted = raw.aborted
        item.symbols = raw.symbols
        item.known = known
        if raw.sfd_ok and len(raw.octets) >= 18:
            item.frame = Frame.unpack(raw.octets)
            item.fcs_ok = item.frame.fcs_ok
        self.item_export.write(item)

    async def _watch(self, direction: str) -> None:
        """Decode one direction, one transfer at a time."""
        path = self.i_f.path(direction)
        spec = self.spec
        tick = Tick(path.clk, spec.ddr, spec.transfer_ps)
        if spec.is_xgmii:
            dec = XgmiiDecoder(spec.lanes, spec.align)
        else:
            dec = GmiiDecoder(spec.bits, direction == "rx")
        fault = self.fault[direction]
        t0 = 0
        known = True
        unknown = False
        while True:
            await tick.wait()
            d, ok = read(path.data)
            where = "packet" if self.active[direction] else "outside"  # where unknown bits, if any, are
            if spec.is_xgmii:
                c, ok2 = read(path.ctrl)
                ok = ok and ok2
                if not ok:
                    d, c, where = self._unknown(d, c, unknown_bits(path.data), unknown_bits(path.ctrl), where)
                out = dec.push(d, c)
            else:
                en, ok2 = read(path.en)
                er, ok3 = read(path.er)
                out = dec.push(d, en, er)
                ok = ok2 and ok3 and (ok or not (en or er))
                if where == "outside" and any(r[0] == "start" for r in out):
                    where = "start"
            if not ok and where == "packet":
                known = False  # reported with the packet
            elif not ok and where == "outside" and not unknown:
                self._event(direction, "unknown")
            unknown = not ok and where == "outside"
            seqs = []
            for r in out:
                if r[0] == "start":
                    t0 = now_ps()
                    known = ok or where != "start"
                    self.active[direction] = True
                elif r[0] == "packet":
                    self.active[direction] = False
                    self._packet(direction, r[1], t0, known)
                elif r[1] == "sequence":
                    seqs.append(r[2])
                else:
                    if r[1] in ("lpi", "lpi_end"):
                        self.lpi[direction] = r[1] == "lpi"
                    self._event(direction, r[1], r[2])
            if spec.is_xgmii:
                changed = False
                for v in dec.columns:  # in the order the columns were on the wire
                    if v != self._seq[direction]:
                        self._seq[direction] = v
                        self._event(direction, "sequence" if v is not None else "sequence_end", v)
                    changed |= fault.step(v if v in FAULT_NAMES else None)
                if changed:
                    self._event(direction, "link_fault", fault.status)

    def _unknown(self, d: int, c: int, xd: int, xc: int, where: str) -> tuple[int, int, str]:
        """An XGMII transfer with X or Z in it. Outside a packet it is reported once and not
        decoded: the columns with unknown bits become Idle, as do unknown lanes that follow
        the Terminate of a packet. Unknown bits in a packet, or in the columns from its Start
        on, are left as read (unknown bits zero) and the packet is marked unknown.

        :param d: Data as read.
        :param c: Control as read.
        :param xd: Mask of the unknown data bits.
        :param xc: Mask of the unknown control bits.
        :param where: ``"packet"`` if a packet is in progress, else ``"outside"``.
        :return: Data and control for the decoder, and where the unknown bits are: in the
            ``"packet"`` in progress, in one whose ``"start"`` this is, or ``"outside"``."""
        lanes, align = range(self.spec.lanes), self.spec.align
        bad = [bool(xc >> i & 1 or xd >> 8 * i & 0xFF) for i in lanes]
        has = [not bad[i] and c >> i & 1 and d >> 8 * i & 0xFF for i in lanes]  # known control characters
        column = [any(bad[i - i % align:i - i % align + align]) for i in lanes]
        if where == "packet":
            end = next((i for i in lanes if has[i] == TERMINATE), None)
            if end is None or any(bad[:end]):
                return d, c, "packet"
            bad = [bad[i] and i > end for i in lanes]
        elif START in has:
            first = has.index(START)
            if any(column[first:]):
                return d, c, "start"
            bad = column
        else:
            bad = column
        for i in lanes:
            if bad[i]:
                d = d & ~(0xFF << 8 * i) | IDLE << 8 * i
                c |= 1 << i
        return d, c, "outside"

    async def run_phase(self) -> None:
        """Decode both directions."""
        cocotb.start_soon(self._watch("tx"))
        await self._watch("rx")

    async def report_phase(self) -> None:
        """Warn of a packet that had not ended when the test did: it was never published."""
        for d, busy in self.active.items():
            if busy:
                self.warning(f"{d}: a packet was still in progress at the end of the test and was not checked")


__all__ = ["Monitor"]
