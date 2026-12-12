# Copyright 2026 Apheleia
#
# Description:
# Apheleia Verification Library Ethernet capture files.
#
# Reads and writes the two capture file formats packet analysers use: pcap and pcapng. A
# capture is where a test can take its frames from (the sequences and the scoreboard read
# one) and where the trace can put the frames it saw, so that stimulus and results are both
# files Wireshark opens. The file formats themselves are handled by two libraries: dpkt for
# pcap and python-pcapng for pcapng.

"""Read and write pcap and pcapng capture files.

:func:`read_capture` returns the Ethernet frames of a file as :class:`Record` objects, each
with the octets the frame has on the wire. :class:`CaptureWriter` writes frames to a file
in either format; in pcapng each record carries its interface, direction, errors and a
comment."""

from __future__ import annotations

import os
import struct
from decimal import Decimal
from fractions import Fraction

import dpkt
import pcapng.blocks as blocks
from pcapng import FileScanner, FileWriter
from pcapng.exceptions import PcapngException

from ._frame import crc32

LINKTYPE_ETHERNET = 1
_PCAPNG_MAGIC = b"\x0a\x0d\x0d\x0a"
_MIN_NO_FCS = 60

# The link type word of a pcap file header: bit 26 says that the top four bits give the
# length of the FCS each frame ends with, in 16-bit words
_PCAP_FCS_PRESENT, _PCAP_FCS_SHIFT = 1 << 26, 28

# Bits of the pcapng packet flags word (epb_flags)
_INBOUND, _OUTBOUND = 1, 2
ERROR_FLAGS = {"fcs": 1 << 24, "long": 1 << 25, "short": 1 << 26, "gap": 1 << 27, "alignment": 1 << 28,
               "sfd": 1 << 29, "preamble": 1 << 30, "symbol": 1 << 31}
"""Link-layer errors a pcapng record can be marked with, and their bits in the flags word."""


class _Capture(list):
    """The records of one file, with their earliest timestamp kept until a timestamp or the
    number of records changes."""

    earliest: int | None = None
    _size = -1

    def origin(self) -> int:
        if self.earliest is None or self._size != len(self):
            self.earliest, self._size = min(r.time_ps for r in self), len(self)
        return self.earliest


class Record:
    """One Ethernet frame of a capture file."""

    def __init__(self, raw: bytes, time_ps: int = 0, has_fcs: bool = False) -> None:
        """Create a record.

        :param raw: The octets as the file holds them, from the destination address on.
        :param time_ps: Timestamp in ps.
        :param has_fcs: Whether ``raw`` ends with the frame check sequence."""
        self.raw = bytes(raw)
        self.capture: list[Record] | None = None
        """Every record of the file this one was read from, whatever was selected of it."""
        self.time_ps = time_ps
        self.has_fcs = has_fcs
        self.interface: str | None = None
        """Name of the interface it was captured on (pcapng), else None."""
        self.interface_id: int = 0
        """Index of that interface in the file."""
        self.direction: str | None = None
        """``"tx"`` or ``"rx"`` if the file says which way the frame went (pcapng), else None."""
        self.comment: str = ""
        """Comment of the record (pcapng)."""
        self.errors: tuple[str, ...] = ()
        """Link-layer errors the record is marked with (pcapng): keys of :data:`ERROR_FLAGS`."""

    @property
    def time_ps(self) -> int:
        """Timestamp in ps."""
        return self._time_ps

    @time_ps.setter
    def time_ps(self, value: int) -> None:
        self._time_ps = value
        if isinstance(self.capture, _Capture):
            self.capture.earliest = None

    @property
    def since_ps(self) -> int:
        """Time since the earliest frame of the file it was read from, whichever interface
        that one was on, in ps; 0 for a record that was not read from a file."""
        if not self.capture:
            return 0
        return self.time_ps - (self.capture.origin() if isinstance(self.capture, _Capture) else min(r.time_ps for r in self.capture))

    @property
    def octets(self) -> bytes:
        """The frame as it is on the wire, destination address through FCS. A record without
        an FCS is padded to the minimum frame size and given a correct one, as the MAC that
        sent it would have done (4.2.3.3, 3.2.9)."""
        if self.has_fcs:
            return self.raw
        body = self.raw + bytes(max(0, _MIN_NO_FCS - len(self.raw)))
        return body + crc32(body).to_bytes(4, "little")

    def __repr__(self) -> str:
        where = "".join(f" {v}" for v in (self.interface, self.direction) if v)
        return f"<Record {len(self.raw)} octets at {self.time_ps} ps{where}>"


def _ends_with_fcs(raw: bytes) -> bool:
    return len(raw) >= 18 and crc32(raw[:-4]) == int.from_bytes(raw[-4:], "little")


def keep(rec: Record, interface: str | int | None, direction: str | None, unmarked: bool) -> bool:
    """Whether a record passes the ``interface``, ``direction`` and ``unmarked`` selection of
    :func:`read_capture`."""
    if interface is not None and interface not in (rec.interface, rec.interface_id):
        return False
    return direction is None or rec.direction == direction or (unmarked and rec.direction is None)


def _resolution(intf) -> Fraction:
    """Seconds per timestamp unit of a pcapng interface: a power of ten, or of two if the top
    bit of the option is set; microseconds without the option."""
    option = intf.options.get("if_tsresol")
    code = option[0] if isinstance(option, bytes | bytearray) and option else 6 if option is None else int(option)
    return Fraction(1, 2 ** (code & 0x7F) if code & 0x80 else 10 ** code)


def _whole_blocks(f) -> int:
    """Check that a pcapng file is a run of whole blocks. The scanner takes a file that ends
    inside a block for one that ends before it, and the frame would go missing unnoticed."""
    order, count = "<", 0
    while head := f.read(8):
        if len(head) < 8:
            raise ValueError("the file ends inside a block")
        if head[:4] == _PCAPNG_MAGIC:  # a section header: the byte-order magic follows the length
            magic = f.read(4)
            order = "<" if magic == b"\x4d\x3c\x2b\x1a" else ">"
            f.seek(-4, os.SEEK_CUR)
        length = struct.unpack(order + "I", head[4:])[0]
        if length < 12 or length % 4:
            raise ValueError(f"a block gives its length as {length}")
        rest = f.read(length - 8)
        if len(rest) < length - 8 or struct.unpack(order + "I", rest[-4:])[0] != length:
            raise ValueError("the file ends inside a block")
        count += 1
    f.seek(0)
    return count


def _read_pcapng(f, fcs) -> tuple[list[Record], int]:
    left = _whole_blocks(f)
    out, other = [], 0
    for b in FileScanner(f):
        left -= 1
        if not isinstance(b, blocks.EnhancedPacket | blocks.ObsoletePacket | blocks.SimplePacket):
            continue
        intf = b.interface
        if intf.link_type != LINKTYPE_ETHERNET:
            other += 1
            continue
        if b.captured_len < b.packet_len:
            raise ValueError(f"a frame of {b.packet_len} octets was captured only to {b.captured_len}: capture whole frames")
        simple = isinstance(b, blocks.SimplePacket)  # no timestamp, flags or options
        flags = None if simple else b.options.get("pack_flags" if isinstance(b, blocks.ObsoletePacket) else "epb_flags")
        flags = 0 if flags is None else int(getattr(flags, "_value", flags))
        time_ps = 0
        if not simple:
            ticks = (b.timestamp_high << 32) | b.timestamp_low
            time_ps = int(ticks * _resolution(intf) * 10**12)
            time_ps += int(intf.options.get("if_tsoffset") or 0) * 10**12
        rec = Record(b.packet_data, time_ps)
        # the record gives the FCS length in octets (0: not said), the interface in bits
        fcs_len = (flags >> 5 & 0xF) or intf.options.get("if_fcslen")
        rec.has_fcs = fcs if fcs is not None else fcs_len > 0 if fcs_len is not None else _ends_with_fcs(rec.raw)
        rec.interface = intf.options.get("if_name")
        rec.direction = {_INBOUND: "rx", _OUTBOUND: "tx"}.get(flags & 3)
        rec.comment = "" if simple else b.options.get("opt_comment") or ""
        rec.errors = tuple(k for k, bit in ERROR_FLAGS.items() if flags & bit)
        rec.interface_id = b.interface_id
        out.append(rec)
    if left:  # the scanner stops without a word at a block whose contents overrun it
        raise ValueError(f"a block is not laid out as its type says: {left} of the file's blocks were not read")
    return out, other


def _read_pcap(f, fcs) -> tuple[list[Record], int]:
    magic = dpkt.pcap.FileHdr(f.read(dpkt.pcap.FileHdr.__hdr_len__)).magic
    f.seek(0)
    reader = dpkt.pcap.Reader(f)  # checks the file header; leaves the file at the first record
    link = reader.datalink()  # the link type, with the length of the FCS above it if the file says
    if link & 0xFFFF != LINKTYPE_ETHERNET:
        return [], 1
    if fcs is None and link & _PCAP_FCS_PRESENT:
        fcs = link >> _PCAP_FCS_SHIFT > 0
    # dpkt's own iteration drops the original length of each record, which is what says
    # whether a frame was cut off, so the records are walked here with its header classes
    header = dpkt.pcap.MAGIC_TO_PKT_HDR[magic]
    fraction_ps = 10**3 if magic in (dpkt.pcap.TCPDUMP_MAGIC_NANO, dpkt.pcap.PMUDPCT_MAGIC_NANO) else 10**6
    out = []
    while buf := f.read(header.__hdr_len__):
        if len(buf) < header.__hdr_len__:
            raise ValueError("the file ends inside a record")
        hdr = header(buf)
        if hdr.caplen < hdr.len:
            raise ValueError(f"a frame of {hdr.len} octets was captured only to {hdr.caplen}: capture whole frames")
        raw = f.read(hdr.caplen)
        if len(raw) < hdr.caplen:
            raise ValueError("the file ends inside a record")
        rec = Record(raw, hdr.tv_sec * 10**12 + hdr.tv_usec * fraction_ps)
        rec.has_fcs = _ends_with_fcs(raw) if fcs is None else fcs
        out.append(rec)
    return out, 0


def read_capture(path: str, interface: str | int | None = None, direction: str | None = None,
                 fcs: bool | None = None, unmarked: bool = False) -> list[Record]:
    """Read the Ethernet frames of a pcap or pcapng file, in file order.

    :param path: The file. Its format is taken from its contents, not its name.
    :param interface: Keep only the frames of this interface, by name or index (pcapng).
    :param direction: Keep only the frames marked ``"tx"`` (outbound) or ``"rx"`` (inbound)
        (pcapng).
    :param fcs: Whether the frames of the file end with their FCS. None finds out: from
        the file where it says (pcapng, or the link type word of a pcap file), else a
        frame whose last four octets are its correct FCS is taken to have one.
    :param unmarked: With ``direction``, also keep the frames the file gives no direction
        (every frame of a pcap file).
    :return: The records.
    :raises ValueError: If the file holds no frames or none of Ethernet, holds cut-off
        ones, or is not a capture file. A selection that leaves nothing returns an empty list."""
    with open(path, "rb") as f:
        magic = f.read(4)
        f.seek(0)
        try:
            records, other = (_read_pcapng if magic == _PCAPNG_MAGIC else _read_pcap)(f, fcs)
        except (dpkt.Error, PcapngException, EOFError, KeyError, struct.error) as err:
            raise ValueError(f"{path} is not a whole pcap or pcapng file: {err or type(err).__name__}") from err
    if not records:
        raise ValueError(f"{path} holds no {'Ethernet frames (its link type is not Ethernet)' if other else 'frames'}")
    records = _Capture(records)
    for rec in records:
        rec.capture = records
    return [r for r in records if keep(r, interface, direction, unmarked)]


class CaptureWriter:
    """Write Ethernet frames to a pcap or pcapng file.

    A pcapng file has one interface for each name given, with the frames stamped in ps and
    marked with their direction, errors and a comment. A pcap file has none of that: frames
    of every interface go in one list, stamped in ns."""

    def __init__(self, path: str, interfaces: tuple[str, ...] = ("tx", "rx"), speed: int | None = None,
                 pcapng: bool | None = None, fcs: bool = True) -> None:
        """Open the file.

        :param path: The file to write.
        :param interfaces: Names of the interfaces (pcapng).
        :param speed: Speed of the interfaces in Mb/s (pcapng).
        :param pcapng: The format; None takes it from the name (``.pcapng``, else pcap).
        :param fcs: Whether the frames written end with their FCS; the file says so."""
        self.path = path
        self.pcapng = os.path.splitext(path)[1].lower() == ".pcapng" if pcapng is None else pcapng
        self.interfaces = tuple(interfaces)
        self.records = 0
        """Records written."""
        self._fcs_flag = 4 << 5 if fcs else 0  # FCS length in octets, in each record's flags
        self._f = open(path, "wb")
        if self.pcapng:
            self._shb = blocks.SectionHeader(options={"shb_userappl": "avl-ethernet"})
            for name in self.interfaces:
                options = {"if_name": name, "if_tsresol": bytes([12]), "if_fcslen": 32 if fcs else 0}  # in bits
                if speed:
                    options["if_speed"] = speed * 10**6
                self._shb.new_member(blocks.InterfaceDescription, link_type=LINKTYPE_ETHERNET, snaplen=262144, options=options)
            self._w = FileWriter(self._f, self._shb)
        else:
            # a pcap file says whether its frames end with their FCS above the link type
            linktype = LINKTYPE_ETHERNET | _PCAP_FCS_PRESENT | (2 if fcs else 0) << _PCAP_FCS_SHIFT
            self._w = dpkt.pcap.Writer(self._f, snaplen=262144, linktype=linktype, nano=True)

    def write(self, octets: bytes, time_ps: int, interface: int | str = 0, direction: str | None = None,
              comment: str = "", errors: tuple[str, ...] = ()) -> None:
        """Write one frame.

        :param octets: The frame, from the destination address on.
        :param time_ps: Its timestamp in ps.
        :param interface: Index or name of its interface (pcapng).
        :param direction: ``"tx"`` (outbound) or ``"rx"`` (inbound), or None (pcapng).
        :param comment: Comment for the record (pcapng).
        :param errors: Link-layer errors to mark it with: keys of :data:`ERROR_FLAGS` (pcapng)."""
        self.records += 1
        if not self.pcapng:
            self._w.writepkt(bytes(octets), Decimal(time_ps // 1000) / 10**9)  # whole ns: nothing to round
            return
        flags = {"tx": _OUTBOUND, "rx": _INBOUND}.get(direction, 0) | self._fcs_flag
        for e in errors:
            flags |= ERROR_FLAGS[e]
        options = {"epb_flags": flags}
        if comment:
            options["opt_comment"] = comment
        index = interface if isinstance(interface, int) else self.interfaces.index(interface)
        block = self._shb.new_member(blocks.EnhancedPacket, interface_id=index, packet_data=bytes(octets), options=options)
        block.timestamp_high, block.timestamp_low = time_ps >> 32, time_ps & 0xFFFFFFFF
        self._w.write_block(block)

    def flush(self) -> None:
        """Flush what has been written."""
        self._f.flush()

    def close(self) -> None:
        """Close the file."""
        self._f.close()


__all__ = ["Record", "CaptureWriter", "read_capture", "keep", "ERROR_FLAGS", "LINKTYPE_ETHERNET"]
