# Copyright 2026 Apheleia
#
# Description:
# Apheleia Verification Library Ethernet sequences.
#
# Two levels of stimulus:
#
# 1. item(): one sequence item with every field explicit
# 2. send(), pause(), pfc(), idle(), lpi(), fault(): one packet or inter-frame request
#
# body() sends n_items random frames, so a test that only sets Factory variables still
# exercises the link; override body() for directed stimulus.

"""Build stimulus for the MAC and PHY drivers.

``Sequence`` sends frames and inter-frame requests through a driver. ``MacSequence``
runs on the MAC driver (transmit path) and ``PhySequence`` on the PHY driver (receive
path); they differ only in name, so a test overrides each side on its own."""

from __future__ import annotations

import random

import avl

from ._bus import now_ps
from ._capture import Record, keep, read_capture
from ._frame import PREAMBLE, Frame
from ._item import SequenceItem
from ._spec import INTER_PACKET_GAP


class Sequence(avl.Sequence):
    """Stimulus for one driver: :meth:`send` and the MAC Control and inter-frame helpers.
    The default :meth:`body` sends ``n_items`` random frames."""

    def __init__(self, name: str, parent: avl.Sequencer) -> None:
        """Initialize the sequence.

        Factory variables (``<path>.<name>``): ``n_items`` (random frames in the default
        body, default 0), ``min_size`` and ``max_size`` (their sizes in octets, default 64
        and 1518), ``capture`` (a pcap or pcapng file the default body sends first, default
        None: of a pcapng file that marks directions the MAC sequence sends the outbound
        frames and the PHY sequence the inbound ones) and ``capture_gap`` (``"time"`` keeps
        the spacing of its timestamps, default None).

        :param name: Name of the sequence.
        :param parent: Sequencer."""
        super().__init__(name, parent)
        path = self.get_full_name()
        self.n_items = avl.Factory.get_variable(f"{path}.n_items", 0)
        self.min_size = avl.Factory.get_variable(f"{path}.min_size", 64)
        self.max_size = avl.Factory.get_variable(f"{path}.max_size", 1518)
        self.capture = avl.Factory.get_variable(f"{path}.capture", None)
        self.capture_gap = avl.Factory.get_variable(f"{path}.capture_gap", None)
        self.spec = avl.Factory.get_variable(f"{path}.spec", None)
        self.cfg = avl.Factory.get_variable(f"{path}.cfg", None)
        self.driver = avl.Factory.get_variable(f"{path}.driver", None)
        self.sent: list[SequenceItem] = []
        """Frame items this sequence has sent, in order."""
        self._n = 0

    # ------------------------------------------------------------------ level 1
    async def item(self, kind: str = "frame", **fields) -> SequenceItem:
        """Send one item and wait until the driver has put it on the pins.

        :param kind: ``"frame"``, ``"idle"``, ``"lpi"``, ``"fault"``, ``"carrier_extend"``
            (GMII) or ``"false_carrier"`` (the PHY of an MII or GMII).
        :param fields: Attributes of :class:`~avl_ethernet._item.SequenceItem` to set.
        :return: The item, with its start and end times."""
        item = SequenceItem(f"item_{self._n}", self)
        self._n += 1
        item.kind = kind
        for k, v in fields.items():
            if not hasattr(item, k):
                raise AttributeError(f"SequenceItem has no field '{k}'")
            setattr(item, k, v)
        await self.start_item(item)
        await self.finish_item(item)
        if kind == "frame":
            self.sent.append(item)
        return item

    # ------------------------------------------------------------------ level 2
    async def send(self, frame: Frame | bytes, **fields) -> SequenceItem:
        """Send one packet.

        :param frame: A :class:`~avl_ethernet._frame.Frame`, or the octets to send after the
            SFD exactly as given (no pad or FCS added).
        :param fields: Item fields: ``ipg``, ``preamble``, ``sfd``, ``error_at``,
            ``extra_nibble``, ``start_lane``, ``terminate``, ``force``."""
        if isinstance(frame, Frame):
            return await self.item("frame", frame=frame, **fields)
        octets = bytes(frame)
        try:
            parsed = Frame.unpack(octets)
        except ValueError:
            parsed = None
        return await self.item("frame", octets=octets, frame=parsed, **fields)

    async def replay(self, capture: str | list[Record], gap: str | None = None, scale: float = 1.0,
                     interface: str | int | None = None, direction: str | None = None,
                     fcs: bool | None = None, unmarked: bool = False, **fields) -> list[SequenceItem]:
        """Send the frames of a pcap or pcapng capture file, in file order.

        Each frame is sent as it is on the wire. A frame the file holds without its FCS is
        padded to the minimum size and given a correct one; a frame held with its FCS is
        sent as it is, a wrong FCS included. A record a pcapng file marks as having had no
        SFD is not sent, as the scoreboard does not expect it.

        :param capture: The file, or records from :func:`~avl_ethernet._capture.read_capture`.
        :param gap: None sends the frames back to back at the inter-packet gap. ``"time"``
            spaces them as the timestamps of the file do. A timestamp is taken as the time
            its frame ended, which is how the trace writes them. Every frame is placed from
            the first timestamp of the whole capture, so sequences sending different frames
            of one capture keep in step; a frame that would start before the one ahead of
            it has ended waits for the inter-packet gap (``ipg`` in ``fields``, if given).
        :param scale: With ``gap="time"``, multiplies the times of the file: 0.001 replays
            a capture a thousand times faster than it was taken.
        :param interface: Send only the frames of this interface of the file (pcapng).
        :param direction: Send only the frames the file marks ``"tx"`` or ``"rx"`` (pcapng).
        :param fcs: Whether the frames of the file end with their FCS; None finds out.
        :param unmarked: With ``direction``, also send the frames the file gives no direction.
        :param fields: Item fields for every frame, as for :meth:`send`.
        :return: The items sent.
        :raises ValueError: If there is nothing to send."""
        if gap not in (None, "time"):
            raise ValueError(f"gap is '{gap}': it is None or 'time'")
        whole = capture if isinstance(capture, list) else read_capture(capture, fcs=fcs)
        records = [r for r in whole if keep(r, interface, direction, unmarked) and "sfd" not in r.errors]
        if not records:
            raise ValueError(f"no frames to replay from {capture if isinstance(capture, str) else 'the records given'}")
        ipg = fields.get("ipg")
        if ipg is None:
            ipg = self.cfg.ipg if self.cfg is not None else INTER_PACKET_GAP
        octet_ps = 8e6 / self.spec.speed if self.spec is not None else None
        if gap == "time" and not octet_ps:
            raise ValueError("gap='time' needs the speed of the interface: the sequence has no agent")
        timed = gap == "time"

        preamble = fields.get("preamble", PREAMBLE)
        preamble = preamble if isinstance(preamble, int) else len(preamble)

        def wire(rec: Record) -> int:
            return len(rec.octets) + preamble + 1  # with preamble and SFD

        # Times count from the earliest timestamp of the whole capture, and every frame ends
        # `lead` octets later than its timestamp says, which leaves room for the frames that
        # end soonest. Records keep the file they were read from, so a list selected from
        # one gives the same origin and lead as the file: sequences sending different
        # frames of a capture keep in step.
        frames = records[0].capture or whole
        origin = min(r.time_ps for r in frames) if timed else 0

        def end(rec: Record) -> float:
            return (rec.time_ps - origin) * scale / octet_ps

        lead = max(wire(r) - end(r) for r in frames) if timed else 0
        items, at = [], 0  # at: octets since the replay began, where the last frame ended
        began = now_ps() if timed else 0
        for rec in records:
            each = dict(fields)
            if timed:
                if items:
                    # where the last frame really ended: later than planned if the driver held
                    # it back (a PAUSE, a link fault), sooner if it was given a short preamble.
                    # The driver has been sending the gap since, which is not part of the frame.
                    at = (now_ps() - began) / octet_ps - (getattr(self.driver, "_gap", None) or 0)
                idle = int(lead + end(rec) - wire(rec) - at)
                if not items:
                    idle = max(0, idle)
                    if idle:
                        await self.idle(idle)
                else:
                    idle = max(ipg, idle)
                    each["ipg"] = idle
                at += idle + wire(rec)
            items.append(await self.send(rec.octets, **each))
        return items

    async def pause(self, quanta: int, **fields) -> SequenceItem:
        """Send a PAUSE frame (Annex 31B).

        :param quanta: pause_time in pause_quanta of 512 bit times; 0 ends a pause."""
        return await self.send(Frame.pause(quanta, src=self.address), **fields)

    async def pfc(self, times: dict[int, int], **fields) -> SequenceItem:
        """Send a priority-based flow control frame (Annex 31D).

        :param times: ``{priority: time}`` in pause_quanta for each priority to enable."""
        return await self.send(Frame.pfc(times, src=self.address), **fields)

    async def idle(self, octets: int) -> SequenceItem:
        """Leave ``octets`` of inter-frame, on top of the inter-packet gap."""
        return await self.item("idle", count=octets)

    async def lpi(self, octets: int) -> SequenceItem:
        """Signal low power idle for ``octets`` (Clause 78; set ``cfg.eee``). The 800GMII has
        none (170.3), and the checker reports it there."""
        return await self.item("lpi", count=octets)

    async def fault(self, kind: str | int = "local", columns: int = 4) -> SequenceItem:
        """Send Sequence ordered sets on an XGMII (46.3.4).

        :param kind: ``"local"``, ``"remote"``, ``"link_interruption"`` or the value of
            lanes 1 to 3.
        :param columns: Ordered sets to send, one per column; four in a row set the fault."""
        return await self.item("fault", fault=kind, count=columns)

    async def carrier_extend(self, octets: int) -> SequenceItem:
        """Send ``octets`` of Carrier Extend on a GMII (35.2.3.5)."""
        return await self.item("carrier_extend", count=octets)

    async def false_carrier(self, octets: int = 1) -> SequenceItem:
        """Signal ``octets`` of false carrier from the PHY of an MII or GMII (22.2.2.10, 35.2.2.9)."""
        return await self.item("false_carrier", count=octets)

    # ------------------------------------------------------------------ helpers
    @property
    def address(self) -> str:
        """The UVC MAC's address (``cfg.address``)."""
        return self.cfg.address if self.cfg is not None else "02-00-00-00-00-01"

    def random_frame(self, size: int | None = None, **kwargs) -> Frame:
        """Build a frame with random client data and a random destination.

        :param size: Frame size in octets; None picks ``min_size`` to ``max_size``.
        :param kwargs: Passed to :meth:`Frame.random <avl_ethernet._frame.Frame.random>`."""
        if size is None:
            size = random.randint(self.min_size, self.max_size)
        kwargs.setdefault("src", self.address)
        return Frame.random(size, **kwargs)

    async def body(self) -> None:
        """Send the frames of ``capture``, if set, then ``n_items`` random frames."""
        if self.capture:
            # a capture may hold nothing for this side: frames of one direction only
            whole, direction = read_capture(self.capture), getattr(self.driver, "direction", None)
            if any(keep(r, None, direction, True) and "sfd" not in r.errors for r in whole):
                await self.replay(whole, gap=self.capture_gap, direction=direction, unmarked=True)
        for _ in range(self.n_items):
            await self.send(self.random_frame())


class MacSequence(Sequence):
    """Stimulus of the MAC driver: packets and inter-frame requests on the transmit path."""


class PhySequence(Sequence):
    """Stimulus of the PHY driver: packets and inter-frame requests on the receive path."""


__all__ = ["Sequence", "MacSequence", "PhySequence"]
