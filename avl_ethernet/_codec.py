# Copyright 2026 Apheleia
#
# Description:
# Apheleia Verification Library Ethernet pin codecs.
#
# Turns the transfers of one direction of a media independent interface into packets and
# inter-frame indications, and back:
#
# * MII (Clause 22) and GMII (Clause 35): data with an enable and an error signal. The
#   decoder takes one (data, enable, error) per clock.
# * XGMII and the interfaces built like it (Clauses 46, 81, 106, 117, 132): data octets and
#   control characters in lanes. The decoder takes one (data, control) column per transfer.
#
# The decoders do not judge anything: they report what was on the pins, and the checker
# decides what is wrong with it.

"""Encode packets onto, and decode them from, the pins of an interface.

``GmiiDecoder`` and ``XgmiiDecoder`` are fed one transfer at a time and return the
packets that end and the inter-frame indications that begin. ``gmii_symbols`` and
``xgmii_symbols`` give the transfers of one packet for the drivers."""

from __future__ import annotations

from ._frame import PREAMBLE_OCTET, SFD_OCTET

# XGMII control characters (Table 46-3, Table 81-3)
LPI = 0x06
IDLE = 0x07
SEQUENCE = 0x9C
START = 0xFB
TERMINATE = 0xFD
ERROR = 0xFE
CONTROL_NAMES = {LPI: "LPI", IDLE: "Idle", SEQUENCE: "Sequence", START: "Start", TERMINATE: "Terminate", ERROR: "Error"}
"""Names of the control characters the standard defines; every other code is reserved."""

# Sequence ordered sets (Table 46-5, Table 81-5): the value of lanes 1 to 3
LOCAL_FAULT = 0x000001
REMOTE_FAULT = 0x000002
LINK_INTERRUPTION = 0x000003
FAULT_NAMES = {LOCAL_FAULT: "local", REMOTE_FAULT: "remote", LINK_INTERRUPTION: "link_interruption"}
"""Names of the fault ordered sets, as sequences and the checker use them."""
FAULT_CODES = {v: k for k, v in FAULT_NAMES.items()}

# MII / GMII inter-frame encodings with the error signal asserted (Tables 22-1, 22-2, 35-1, 35-2)
GMII_LPI = 0x01
MII_PLCA_BEACON = 0x02
MII_PLCA_COMMIT = 0x03
FALSE_CARRIER = 0x0E
CARRIER_EXTEND = 0x0F
CARRIER_EXTEND_ERROR = 0x1F


class RawPacket:
    """What a decoder saw between the start and the end of one packet."""

    def __init__(self) -> None:
        self.octets = b""
        """The octets after the SFD: destination address through FCS when the packet is whole."""
        self.preamble = 0
        """Preamble octets before the SFD (on an XGMII the Start counts as the first)."""
        self.preamble_ok = True
        """Every preamble octet was 0x55."""
        self.sfd_ok = False
        """The SFD was found."""
        self.sfd_lane: int | None = None
        """XGMII: lane of the SFD."""
        self.errors: list[int] = []
        """Octet positions (0 is the destination address; negative in the preamble) at which the
        error signal was asserted or an Error control character was sent."""
        self.excess_nibble = False
        """MII: an odd number of nibbles from the SFD to the end of the packet (22.2.3.5)."""
        self.start_lane: int | None = None
        """XGMII: lane of the Start control character."""
        self.term_lane: int | None = None
        """XGMII: lane of the Terminate control character."""
        self.aborted: int | None = None
        """XGMII: the control character, other than Terminate, that ended the packet (46.3.3.1)."""
        self.gap: float | None = None
        """Octets of inter-frame before the packet; None for the first packet seen."""
        self.symbols: list[int] = []
        """Everything between start and end as it was on the pins: nibbles (MII) or octets."""


def split_preamble(octets: list[int], pkt: RawPacket, first: int = 0) -> None:
    """Find the SFD in a packet's octets and fill ``pkt.preamble``, ``pkt.sfd_ok`` and ``pkt.octets``.

    The SFD is the first octet that is not a preamble octet, if it is 0xD5. A receiver needs
    only the SFD, so any number of preamble octets is accepted here (35.2.3.2.2).

    :param octets: The packet from its first octet on the pins.
    :param pkt: Packet to fill.
    :param first: Preamble octets already consumed (1 for the Start of an XGMII)."""
    i = 0
    while i < len(octets) and octets[i] == PREAMBLE_OCTET:
        i += 1
    pkt.preamble = i + first
    if i < len(octets) and octets[i] == SFD_OCTET:
        pkt.sfd_ok = True
        pkt.octets = bytes(octets[i + 1:])
        pkt.errors = [e - (i + 1) for e in pkt.errors]


class GmiiDecoder:
    """Decoder for one direction of an MII or a GMII."""

    def __init__(self, bits: int, rx: bool) -> None:
        """Start between frames.

        :param bits: Data width: 4 (MII) or 8 (GMII).
        :param rx: The receive path, whose inter-frame encodings differ (Tables 22-2, 35-2)."""
        self.bits = bits
        self.rx = rx
        self._sym: list[int] | None = None
        self._er: list[int] = []
        self._gap: int | None = None
        self._ind: str | None = None
        self._code = 0
        self._gap_at_start: float | None = None

    def _indication(self, d: int, er: int) -> str | None:
        """Name of the inter-frame encoding of one transfer; None for normal inter-frame."""
        if not er:
            return None
        if d == GMII_LPI:
            return "lpi"
        if self.bits == 4:
            if d == MII_PLCA_BEACON:
                return "plca_beacon"
            if d == MII_PLCA_COMMIT:
                return "plca_commit"
        else:
            if d == CARRIER_EXTEND:
                return "carrier_extend"
            if d == CARRIER_EXTEND_ERROR:
                return "carrier_extend_error"
        if self.rx:
            if d == 0:
                return None
            if d == FALSE_CARRIER:
                return "false_carrier"
        return "reserved"

    def push(self, d: int, en: int, er: int) -> list[tuple]:
        """Take one transfer.

        :param d: TXD or RXD.
        :param en: TX_EN or RX_DV.
        :param er: TX_ER or RX_ER.
        :return: ``("start", gap)`` when a packet begins (``gap`` in octets, None before the
            first), ``("packet", RawPacket)`` when one ends and ``("event", kind, value)`` when an
            inter-frame indication begins: ``lpi``, ``lpi_end``, ``plca_beacon``, ``plca_commit``,
            ``false_carrier``, ``carrier_extend`` / ``carrier_extend_error`` (value: whether it
            follows a frame directly) or ``reserved`` (value: the data code)."""
        out: list[tuple] = []
        if en:
            if self._sym is None:
                if self._ind == "lpi":
                    out.append(("event", "lpi_end", None))
                self._ind = None
                self._sym, self._er = [], []
                self._gap_at_start = None if self._gap is None else self._gap * self.bits / 8
                out.append(("start", self._gap_at_start))
            if er and (not self._er or self._er[-1] != len(self._sym)):
                self._er.append(len(self._sym))
            self._sym.append(d)
            return out
        after = self._sym is not None
        if after:
            out.append(("packet", self._finish()))
            self._gap = 0
        ind = self._indication(d, er)
        if ind in ("carrier_extend", "carrier_extend_error"):
            self._gap = 0  # carrier extension is not inter-packet gap (35.2.3.5)
        elif self._gap is not None:
            self._gap += 1
        if ind != self._ind:
            if self._ind == "lpi":
                out.append(("event", "lpi_end", None))
            if ind in ("carrier_extend", "carrier_extend_error"):
                out.append(("event", ind, after or self._ind in ("carrier_extend", "carrier_extend_error")))
            elif ind == "reserved":
                out.append(("event", ind, d))
            elif ind is not None:
                out.append(("event", ind, None))
            self._ind = ind
        elif ind == "reserved" and d != self._code:
            out.append(("event", ind, d))
        self._code = d
        return out

    def _finish(self) -> RawPacket:
        """Close the packet in progress: find its SFD and pair nibbles into octets."""
        pkt = RawPacket()
        pkt.symbols = self._sym
        pkt.errors = list(self._er)
        pkt.gap = self._gap_at_start
        sym = self._sym
        self._sym = None
        if self.bits == 8:
            split_preamble(sym, pkt)
            return pkt
        # MII: the preamble is nibbles of 0x5 and the SFD the nibbles 0x5 then 0xD (Table 22-3)
        i = 0
        while i < len(sym) and sym[i] == 0x5:
            i += 1
        nibbles = max(0, i - 1)  # the last 0x5 belongs to the SFD
        pkt.preamble = nibbles // 2 if nibbles % 2 == 0 else nibbles / 2
        if i >= 1 and i < len(sym) and sym[i] == 0xD:
            pkt.sfd_ok = True
            data = sym[i + 1:]
            pkt.excess_nibble = bool(len(data) % 2)
            pkt.octets = bytes(data[k] | (data[k + 1] << 4) for k in range(0, len(data) - 1, 2))
            pkt.errors = sorted({(e - (i + 1)) // 2 for e in pkt.errors})
        return pkt


class XgmiiDecoder:
    """Decoder for one direction of an XGMII, 25GMII, XLGMII, CGMII, 50GMII, 200GMII, 400GMII or
    800GMII."""

    def __init__(self, lanes: int, align: int) -> None:
        """Start between frames.

        :param lanes: Octets per transfer.
        :param align: Octets of one column: a Sequence ordered set fills one, and LPI is valid
            only on a whole one (4 up to 25 Gb/s, 8 from 40 Gb/s)."""
        self.lanes = lanes
        self.align = align
        self.columns: list[int | None] = []
        """After ``push``: for each column of the transfer, in order, the value of its
        Sequence ordered set or None."""
        self._data: list[int] | None = None
        self._er: list[int] = []
        self._gap: int | None = None
        self._gap_at_start: int | None = None
        self._start_lane = 0
        self._lpi = False

    def _finish(self, term_lane: int | None, aborted: int | None) -> RawPacket:
        """Close the packet in progress."""
        pkt = RawPacket()
        pkt.symbols = [START] + self._data
        pkt.errors = list(self._er)
        pkt.gap = self._gap_at_start
        pkt.start_lane = self._start_lane
        pkt.term_lane = term_lane
        pkt.aborted = aborted
        split_preamble(self._data, pkt, first=1)
        if pkt.sfd_ok:
            pkt.sfd_lane = (self._start_lane + pkt.preamble) % self.lanes
        self._data = None
        return pkt

    def push(self, d: int, c: int) -> list[tuple]:
        """Take one transfer.

        :param d: TXD or RXD, lane 0 in the low octet.
        :param c: TXC or RXC, lane 0 in bit 0.
        :return: ``("start", gap)`` when a packet begins (``gap``: octets since the last
            Terminate, it included; None before the first packet), ``("packet", RawPacket)``
            when one ends and ``("event", kind, value)`` for what is seen between frames:
            ``sequence`` (value: lanes 1 to 3 as one number, with bit 24 set when lanes 4 to 7
            of an eight-lane ordered set are not zero), ``lpi``, ``lpi_end``,
            ``sequence_lane`` and ``lpi_partial`` (value: the lane), ``reserved`` and
            ``data_outside_frame`` (value: the code), ``terminate_outside_frame``,
            ``error_outside_frame``. At most one event of a kind per transfer, except
            ``sequence``."""
        out: list[tuple] = []
        seen: set[str] = set()
        octs = [(d >> (8 * i)) & 0xFF for i in range(self.lanes)]
        ctl = [(c >> i) & 1 for i in range(self.lanes)]
        lpi_now = False
        self.columns = [None] * (self.lanes // self.align)

        def note(kind: str, value) -> None:
            if kind not in seen:
                seen.add(kind)
                out.append(("event", kind, value))

        def gap(n: int) -> None:
            if self._gap is not None:
                self._gap += n

        i = 0
        while i < self.lanes:
            o = octs[i]
            if self._data is not None:
                if not ctl[i]:
                    self._data.append(o)
                elif o == TERMINATE:
                    out.append(("packet", self._finish(i, None)))
                    self._gap = 1
                elif o == ERROR:
                    self._er.append(len(self._data))
                    self._data.append(o)
                else:
                    out.append(("packet", self._finish(None, o)))
                    self._gap = 0
                    continue  # the same lane again, between frames
                i += 1
                continue
            if not ctl[i]:
                note("data_outside_frame", o)
            elif o == START:
                self._data, self._er = [], []
                self._start_lane = i
                self._gap_at_start = self._gap
                out.append(("start", self._gap))
                i += 1
                continue
            elif o == SEQUENCE:
                if i % self.align == 0:
                    value = (octs[i + 1] << 16) | (octs[i + 2] << 8) | octs[i + 3]
                    if any(ctl[i + 1:i + self.align]) or any(octs[i + 4:i + self.align]):
                        value |= 1 << 24
                    out.append(("event", "sequence", value))
                    self.columns[i // self.align] = value
                    gap(self.align)
                    i += self.align
                    continue
                note("sequence_lane", i)
            elif o == LPI:
                base = i - i % self.align
                if all(ctl[k] and octs[k] == LPI for k in range(base, base + self.align)):
                    lpi_now = True
                else:
                    note("lpi_partial", i)
            elif o == TERMINATE:
                note("terminate_outside_frame", i)
            elif o == ERROR:
                note("error_outside_frame", i)
            elif o != IDLE:
                note("reserved", o)
            gap(1)
            i += 1
        if lpi_now != self._lpi:
            out.append(("event", "lpi" if lpi_now else "lpi_end", None))
            self._lpi = lpi_now
        return out


def gmii_symbols(bits: int, preamble: bytes, sfd: int | None, octets: bytes, error_at=None,
                 extra_nibble: bool = False) -> list[tuple[int, int, int]]:
    """The transfers of one packet on an MII or a GMII.

    :param bits: Data width: 4 (MII) or 8 (GMII).
    :param preamble: Preamble octets.
    :param sfd: SFD octet, or None to leave it out.
    :param octets: The frame, destination address through FCS.
    :param error_at: Octet of the frame at which the error signal is asserted, several of them, or None.
    :param extra_nibble: MII: add one nibble after the last octet (an excess nibble, 22.2.3.5).
    :return: ``(data, enable, error)`` per clock."""
    errors = {error_at} if isinstance(error_at, int) else set(error_at or ())
    head = bytes(preamble) + (bytes([sfd]) if sfd is not None else b"")
    out = []
    for k, o in enumerate(head + bytes(octets)):
        er = 1 if k - len(head) in errors else 0
        if bits == 8:
            out.append((o, 1, er))
        else:
            out += [(o & 0xF, 1, er), (o >> 4, 1, er)]
    if extra_nibble and bits == 4:
        out.append((0x5, 1, 0))
    return out


def xgmii_symbols(preamble: bytes, sfd: int | None, octets: bytes, error_at=None,
                  terminate: bool = True) -> list[tuple[int, int]]:
    """The lanes of one packet on an XGMII, from Start to Terminate.

    The first preamble octet becomes the Start control character (46.2.2).

    :param preamble: Preamble octets; the first is replaced by Start.
    :param sfd: SFD octet, or None to leave it out.
    :param octets: The frame, destination address through FCS.
    :param error_at: Octet of the frame replaced by an Error control character, several of them, or None.
    :param terminate: End with a Terminate control character.
    :return: ``(octet, control)`` per lane."""
    errors = {error_at} if isinstance(error_at, int) else set(error_at or ())
    out = [(START, 1)] + [(o, 0) for o in bytes(preamble)[1:]]
    if sfd is not None:
        out.append((sfd, 0))
    for k, o in enumerate(bytes(octets)):
        out.append((ERROR, 1) if k in errors else (o, 0))
    if terminate:
        out.append((TERMINATE, 1))
    return out


def ordered_set(value: int, align: int) -> list[tuple[int, int]]:
    """The lanes of one Sequence ordered set (Table 46-5, Table 81-5).

    :param value: Lanes 1 to 3 as one number, for example ``LOCAL_FAULT``.
    :param align: Octets of the ordered set: 4, or 8 with lanes 4 to 7 zero."""
    out = [(SEQUENCE, 1), ((value >> 16) & 0xFF, 0), ((value >> 8) & 0xFF, 0), (value & 0xFF, 0)]
    return out + [(0, 0)] * (align - 4)


__all__ = ["GmiiDecoder", "XgmiiDecoder", "RawPacket", "gmii_symbols", "xgmii_symbols", "ordered_set",
           "LOCAL_FAULT", "REMOTE_FAULT", "LINK_INTERRUPTION", "FAULT_NAMES", "FAULT_CODES",
           "IDLE", "LPI", "START", "TERMINATE", "ERROR", "SEQUENCE"]
