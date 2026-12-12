# Copyright 2026 Apheleia
#
# Description:
# Apheleia Verification Library Ethernet Sequence Item

"""Define the transactions exchanged by Ethernet stimulus and analysis components.

``SequenceItem`` is one packet, or one stretch of inter-frame signaling, on one direction
of the interface. The drivers send it; the monitor creates one for each packet it sees
and the checker annotates it. ``BusEvent`` is what the monitor reports between packets."""

from __future__ import annotations

import avl

from ._frame import PREAMBLE, SFD_OCTET, Frame


class SequenceItem(avl.SequenceItem):
    """Carry one packet, or one inter-frame request, through stimulus, driving and analysis."""

    def __init__(self, name: str, parent_sequence: avl.Sequence | None = None) -> None:
        """One packet with its frame, or an inter-frame request (idle, LPI, fault).

        :param name: Name of the item.
        :param parent_sequence: Parent sequence."""
        super().__init__(name, parent_sequence)

        self.kind: str = "frame"
        """``"frame"``: a packet. ``"idle"``: ``count`` octets of extra inter-frame.
        ``"lpi"``: low power idle for ``count`` octets. ``"fault"``: ``count`` columns of the
        Sequence ordered set ``fault`` (XGMII). ``"carrier_extend"``: ``count`` octets of
        Carrier Extend (GMII). ``"false_carrier"``: ``count`` octets of false carrier (the PHY of
        an MII or GMII)."""
        self.frame: Frame | None = None
        """The MAC frame. The monitor leaves it None when the packet cannot be parsed as one."""
        self.octets: bytes = b""
        """The frame as octets, destination address through FCS. A driver sends these when
        they are set, otherwise ``frame.pack()``; the monitor always fills them."""
        self.preamble: bytes | int = PREAMBLE
        """Driver: the preamble octets (on an XGMII the first becomes the Start). Monitor: the
        number of preamble octets seen."""
        self.sfd: int | None = SFD_OCTET
        """Start frame delimiter octet; None sends none (for negative tests)."""
        self.ipg: int | None = None
        """Driver: inter-packet gap before this packet in octets, which the Deficit Idle Count
        of an XGMII may shorten (``cfg.dic``); None takes ``cfg.ipg``. Monitor: the gap seen before it (None for the first packet)."""
        self.error_at: int | list[int] | None = None
        """Driver: octet of the frame, or a list of them, at which an error is signalled (TX_ER or RX_ER on the MII
        and GMII, an Error control character on the XGMII)."""
        self.extra_nibble: bool = False
        """Driver, MII: send one nibble too many (22.2.3.5)."""
        self.start_lane: int | None = None
        """Driver, XGMII: put Start in this lane whether or not it is allowed there. Monitor:
        the lane Start was in."""
        self.terminate: bool = True
        """Driver, XGMII: end the packet with Terminate; False runs straight into Idle."""
        self.count: int = 0
        """Length of an ``idle``, ``lpi``, ``fault``, ``carrier_extend`` or ``false_carrier`` item."""
        self.fault: str | int = "local"
        """Ordered set of a ``fault`` item: ``"local"``, ``"remote"``, ``"link_interruption"``
        or the value of lanes 1 to 3."""
        self.force: bool = False
        """Driver: send even while a PAUSE or a link fault holds data frames back."""

        # Filled in by the driver or the monitor
        self.direction: str = "tx"
        """``"tx"`` (MAC to PHY) or ``"rx"`` (PHY to MAC)."""
        self.txn: int = -1
        """Monitor: number of the packet, counted from 0 over both directions."""
        self.time_ps: int = -1
        """Time the packet began, in ps (the transfer that carried its first octet)."""
        self.end_ps: int = -1
        """Time the packet ended, in ps."""
        self.sfd_ok: bool = True
        """Monitor: the SFD was found."""
        self.fcs_ok: bool | None = None
        """Monitor: the FCS matches (None when there is no whole frame to check)."""
        self.errors: list[int] = []
        """Monitor: octets of the frame at which an error was signalled."""
        self.excess_nibble: bool = False
        """Monitor, MII: an odd number of nibbles followed the SFD."""
        self.term_lane: int | None = None
        """Monitor, XGMII: lane of the Terminate control character."""
        self.sfd_lane: int | None = None
        """Monitor, XGMII: lane of the SFD."""
        self.aborted: int | None = None
        """Monitor, XGMII: control character other than Terminate that ended the packet."""
        self.known: bool = True
        """Monitor: no X or Z on the pins while the packet was sampled."""
        self.symbols: list[int] = []
        """Monitor: the packet as it was on the pins, preamble included (nibbles on the MII)."""
        self.violations: list[str] = []
        """Checker: names of the rules this packet broke."""
        self.dic: int | None = None
        """Checker, XGMII transmit path: the Deficit Idle Count after this packet's gap."""

    def data(self) -> bytes:
        """The octets a driver sends for this item: ``octets`` if set, else the packed frame."""
        if self.octets:
            return bytes(self.octets)
        return self.frame.pack() if self.frame is not None else b""

    def __len__(self) -> int:
        """Frame size in octets, destination address through FCS."""
        return len(self.data())

    def __str__(self) -> str:
        """Direction, number and what the item is."""
        if self.kind != "frame":
            what = f"{self.kind} x{self.count}" + (f" {self.fault}" if self.kind == "fault" else "")
            return f"{self.direction} {what}"
        s = f"{self.direction} #{self.txn} " if self.txn >= 0 else f"{self.direction} "
        if self.frame is not None:
            return s + str(self.frame)
        return s + f"{len(self.data())} octets (not a MAC frame)"


class BusEvent:
    """Something the monitor saw between packets: an inter-frame indication or a state change."""

    def __init__(self, direction: str, kind: str, value=None, time_ps: int = 0) -> None:
        """Record one event.

        :param direction: ``"tx"`` or ``"rx"``.
        :param kind: What happened; see :class:`~avl_ethernet._monitor.Monitor` for the list.
        :param value: Its value, if it has one.
        :param time_ps: Time it was seen, in ps."""
        self.direction = direction
        self.kind = kind
        self.value = value
        self.time_ps = time_ps

    def __str__(self) -> str:
        v = "" if self.value is None else f" {self.value:#x}" if isinstance(self.value, int) and not isinstance(self.value, bool) \
            else f" {self.value}"
        return f"{self.direction} {self.kind}{v}"


__all__ = ["SequenceItem", "BusEvent"]
