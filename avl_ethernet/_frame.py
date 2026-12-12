# Copyright 2026 Apheleia
#
# Description:
# Apheleia Verification Library Ethernet MAC frame (IEEE Std 802.3 Clause 3).
#
# A Frame is the MAC frame of Figure 3-1: destination address, source address, optional
# tags, Length/Type, MAC client data, pad and frame check sequence. The preamble and the
# start frame delimiter belong to the packet around it and are the sequence item's business.

"""Build, pack and parse Ethernet MAC frames.

``Frame`` holds the fields of one MAC frame and converts between them and the octets
on the wire, with the pad and frame check sequence of Clause 3. It also builds and
recognises the MAC Control frames of Clause 31: PAUSE (Annex 31B) and priority-based
flow control (Annex 31D)."""

from __future__ import annotations

import random
import zlib

MIN_FRAME_SIZE = 64
"""minFrameSize in octets, destination address through FCS (Table 4-2)."""
MAX_BASIC_FRAME_SIZE = 1518
"""maxBasicFrameSize in octets (Table 4-2)."""
MAX_QTAGGED_FRAME_SIZE = 1522
"""Largest Q-tagged frame: a basic frame plus one 4-octet tag (3.2.7 b)."""
MAX_ENVELOPE_FRAME_SIZE = 2000
"""maxEnvelopeFrameSize in octets (Table 4-2)."""
MAX_LENGTH = 1500
"""Largest Length/Type value that is a length (3.2.6 a)."""
MIN_TYPE = 0x0600
"""Smallest Length/Type value that is an EtherType (3.2.6 b)."""

PREAMBLE_OCTET = 0x55
"""One preamble octet: 10101010 in transmission order, least significant bit first (3.2.1)."""
SFD_OCTET = 0xD5
"""Start frame delimiter: 10101011 in transmission order (3.2.2)."""
PREAMBLE = bytes([PREAMBLE_OCTET] * 7)
"""The 7-octet preamble."""

ETHERTYPE_MAC_CONTROL = 0x8808
"""Length/Type of every MAC Control frame (31.4.1.3)."""
ETHERTYPE_CTAG = 0x8100
"""Customer VLAN tag (IEEE Std 802.1Q)."""
ETHERTYPE_STAG = 0x88A8
"""Service VLAN tag (IEEE Std 802.1Q)."""
TAG_TYPES = (ETHERTYPE_CTAG, ETHERTYPE_STAG)
"""Length/Type values this library parses as a 4-octet tag."""

OPCODE_PAUSE = 0x0001
"""MAC Control opcode of PAUSE (Table 31A-1)."""
OPCODE_PFC = 0x0101
"""MAC Control opcode of priority-based flow control (Table 31A-1)."""
MAC_CONTROL_ADDRESS = bytes.fromhex("0180C2000001")
"""01-80-C2-00-00-01, the multicast address of PAUSE and PFC frames (31B.1, 31D.1)."""
BROADCAST = bytes([0xFF] * 6)
"""The broadcast address (3.2.3.1)."""
PAUSE_QUANTUM_BITS = 512
"""One pause_quantum in bit times (31B.2)."""


def crc32(data: bytes) -> int:
    """Compute the CRC-32 of Clause 3.2.9 over ``data``.

    :param data: The protected fields, destination address through pad.
    :return: The CRC as the integer whose least significant octet is transmitted first."""
    return zlib.crc32(bytes(data)) & 0xFFFFFFFF


def fcs_octets(data: bytes) -> bytes:
    """Return the four FCS octets of ``data`` in transmission order.

    :param data: The protected fields, destination address through pad."""
    return crc32(data).to_bytes(4, "little")


def mac(address) -> bytes:
    """Convert a MAC address to its six octets in transmission order.

    :param address: Six octets, an int (the first octet transmitted is the most significant)
        or text such as ``"01-80-C2-00-00-01"`` or ``"01:80:c2:00:00:01"``.
    :raises ValueError: If the address is not 48 bits."""
    if isinstance(address, bytes | bytearray):
        out = bytes(address)
    elif isinstance(address, int):
        out = address.to_bytes(6, "big")
    else:
        out = bytes.fromhex(str(address).replace("-", "").replace(":", "").replace(".", ""))
    if len(out) != 6:
        raise ValueError(f"MAC address {address!r} is not six octets")
    return out


def mac_str(address: bytes) -> str:
    """Format six address octets as ``01-80-C2-00-00-01``."""
    return "-".join(f"{b:02X}" for b in address)


class Frame:
    """One MAC frame: addresses, tags, Length/Type, client data, pad and FCS.

    ``pack()`` gives the octets from the destination address through the FCS; ``unpack()``
    reads them back. The pad and the FCS are computed unless given, so a test overrides
    them only to send something wrong on purpose."""

    def __init__(self, dst=BROADCAST, src=b"\x02\x00\x00\x00\x00\x01", ethertype: int | None = None,
                 payload: bytes = b"", tags: list[tuple[int, int]] | None = None, fcs: int | None = None,
                 pad: bool = True) -> None:
        """Describe one MAC frame.

        :param dst: Destination address (see :func:`mac`).
        :param src: Source address.
        :param ethertype: Length/Type value. None: the length of ``payload`` (3.2.6 a).
        :param payload: MAC client data, without pad.
        :param tags: ``(TPID, TCI)`` of each tag between the source address and Length/Type,
            outermost first, for example ``[(0x8100, 5)]`` for VLAN 5.
        :param fcs: FCS as an int (least significant octet first on the wire). None: computed.
        :param pad: Pad the frame to minFrameSize (3.2.8). False sends it short."""
        self.dst = mac(dst)
        """Destination address, six octets."""
        self.src = mac(src)
        """Source address, six octets."""
        self.tags: list[tuple[int, int]] = list(tags or [])
        """``(TPID, TCI)`` per tag, outermost first."""
        self.ethertype = ethertype
        """Length/Type; None means the payload length."""
        self.payload = bytes(payload)
        """MAC client data, without pad."""
        self.fcs = fcs
        """FCS override; None means the correct FCS."""
        self.pad = pad
        """Pad to minFrameSize when packing."""
        self.padding = b""
        """Pad octets found by ``unpack()`` (frames with a length field only)."""

    # ------------------------------------------------------------------ packing
    @property
    def length_type(self) -> int:
        """The Length/Type value on the wire."""
        return len(self.payload) if self.ethertype is None else self.ethertype

    def header(self) -> bytes:
        """The octets from the destination address through Length/Type."""
        out = self.dst + self.src
        for tpid, tci in self.tags:
            out += tpid.to_bytes(2, "big") + (tci & 0xFFFF).to_bytes(2, "big")
        return out + self.length_type.to_bytes(2, "big")

    def protected(self) -> bytes:
        """The octets the FCS covers: destination address through pad (3.2.9)."""
        out = self.header() + self.payload + self.padding
        if self.pad and len(out) < MIN_FRAME_SIZE - 4:
            out += bytes(MIN_FRAME_SIZE - 4 - len(out))
        return out

    def pack(self) -> bytes:
        """The frame as octets in transmission order, destination address through FCS."""
        body = self.protected()
        fcs = crc32(body) if self.fcs is None else self.fcs
        return body + (fcs & 0xFFFFFFFF).to_bytes(4, "little")

    def __len__(self) -> int:
        """Frame size in octets, destination address through FCS."""
        return len(self.protected()) + 4

    @classmethod
    def unpack(cls, octets: bytes) -> Frame:
        """Parse the octets of a frame, destination address through FCS.

        Tags with TPID 0x8100 or 0x88A8 are split off. With a length in Length/Type the
        octets beyond it are kept as ``padding``; with an EtherType everything up to the
        FCS is payload, pad included (the MAC cannot tell them apart, 3.2.6).

        :param octets: At least 18 octets (two addresses, Length/Type and FCS).
        :raises ValueError: If the frame is too short to hold its header and FCS."""
        octets = bytes(octets)
        if len(octets) < 18:
            raise ValueError(f"{len(octets)} octets cannot hold a MAC frame header and FCS")
        f = cls(octets[0:6], octets[6:12], pad=False)
        pos = 12
        while int.from_bytes(octets[pos:pos + 2], "big") in TAG_TYPES and len(octets) >= pos + 4 + 2 + 4:
            f.tags.append((int.from_bytes(octets[pos:pos + 2], "big"), int.from_bytes(octets[pos + 2:pos + 4], "big")))
            pos += 4
        lt = int.from_bytes(octets[pos:pos + 2], "big")
        body = octets[pos + 2:-4]
        if lt <= MAX_LENGTH and lt <= len(body):
            f.ethertype = None if lt == len(body) else lt
            f.payload, f.padding = body[:lt], body[lt:]
            if f.padding:
                f.ethertype = None  # the pad found is kept as it was: pack() gives the same octets back
        else:
            f.ethertype, f.payload = lt, body
        f.fcs = int.from_bytes(octets[-4:], "little")
        return f

    # ------------------------------------------------------------------ properties
    @property
    def fcs_ok(self) -> bool:
        """Whether the FCS matches the protected fields (3.4 c)."""
        return self.fcs is None or crc32(self.protected()) == self.fcs & 0xFFFFFFFF

    @property
    def is_group(self) -> bool:
        """Destination is a group address: I/G bit set (3.2.3 b)."""
        return bool(self.dst[0] & 1)

    @property
    def is_broadcast(self) -> bool:
        """Destination is the broadcast address (3.2.3.1)."""
        return self.dst == BROADCAST

    @property
    def is_length(self) -> bool:
        """Length/Type is a length (3.2.6 a)."""
        return self.length_type <= MAX_LENGTH

    @property
    def is_mac_control(self) -> bool:
        """A MAC Control frame: Length/Type 88-08 (31.4.1.3)."""
        return not self.tags and self.length_type == ETHERTYPE_MAC_CONTROL

    @property
    def opcode(self) -> int | None:
        """MAC Control opcode (31.4.1.4), None for other frames or a frame too short for one."""
        if not self.is_mac_control or len(self.payload) < 2:
            return None
        return int.from_bytes(self.payload[0:2], "big")

    @property
    def is_pause(self) -> bool:
        """A PAUSE frame (Annex 31B)."""
        return self.opcode == OPCODE_PAUSE and len(self.payload) >= 4

    @property
    def pause_time(self) -> int | None:
        """pause_time of a PAUSE frame in pause_quanta (31B.2), else None."""
        return int.from_bytes(self.payload[2:4], "big") if self.is_pause else None

    @property
    def is_pfc(self) -> bool:
        """A priority-based flow control frame (Annex 31D)."""
        return self.opcode == OPCODE_PFC and len(self.payload) >= 20

    @property
    def pfc_times(self) -> dict[int, int] | None:
        """``{priority: time}`` of the priorities a PFC frame enables (31D.2), else None."""
        if not self.is_pfc:
            return None
        vector = self.payload[3]
        return {n: int.from_bytes(self.payload[4 + 2 * n:6 + 2 * n], "big") for n in range(8) if vector >> n & 1}

    @property
    def kind(self) -> str:
        """Frame class for logs and coverage: ``pause``, ``pfc``, ``mac_control``, ``tagged``
        (one tag), ``double_tagged``, ``length`` or ``type``."""
        if self.is_pause:
            return "pause"
        if self.is_pfc:
            return "pfc"
        if self.is_mac_control:
            return "mac_control"
        if self.tags:
            return "tagged" if len(self.tags) == 1 else "double_tagged"
        return "length" if self.is_length else "type"

    # ------------------------------------------------------------------ constructors
    @classmethod
    def mac_control(cls, opcode: int, parameters: bytes = b"", src=b"\x02\x00\x00\x00\x00\x01",
                    dst=MAC_CONTROL_ADDRESS) -> Frame:
        """Build a MAC Control frame: Length/Type 88-08, the opcode, its parameters and
        zeros up to minFrameSize (31.4.1).

        :param opcode: MAC Control opcode (Annex 31A).
        :param parameters: Opcode-specific parameters.
        :param src: Source address.
        :param dst: Destination address."""
        return cls(dst, src, ETHERTYPE_MAC_CONTROL, opcode.to_bytes(2, "big") + bytes(parameters))

    @classmethod
    def pause(cls, quanta: int, src=b"\x02\x00\x00\x00\x00\x01", dst=MAC_CONTROL_ADDRESS) -> Frame:
        """Build a PAUSE frame (Annex 31B).

        :param quanta: pause_time in pause_quanta of 512 bit times, 0 to 65535; 0 ends a pause.
        :param src: Source address.
        :param dst: Destination address; the standard restricts it to 01-80-C2-00-00-01."""
        if not 0 <= quanta <= 0xFFFF:
            raise ValueError(f"pause_time {quanta} is outside 0 to 65535")
        return cls.mac_control(OPCODE_PAUSE, quanta.to_bytes(2, "big"), src, dst)

    @classmethod
    def pfc(cls, times: dict[int, int], src=b"\x02\x00\x00\x00\x00\x01", dst=MAC_CONTROL_ADDRESS) -> Frame:
        """Build a priority-based flow control frame (Annex 31D).

        :param times: ``{priority: time}`` in pause_quanta for each priority to enable (0 to 7).
        :param src: Source address.
        :param dst: Destination address."""
        vector = 0
        fields = b""
        for n in range(8):
            if n in times:
                vector |= 1 << n
            fields += (times.get(n, 0) & 0xFFFF).to_bytes(2, "big")
        return cls.mac_control(OPCODE_PFC, vector.to_bytes(2, "big") + fields, src, dst)

    @classmethod
    def random(cls, size: int | None = None, rng: random.Random | None = None, dst=None, src=None,
               ethertype: int | None = 0x88B5, tags: list[tuple[int, int]] | None = None) -> Frame:
        """Build a frame with random client data.

        :param size: Frame size in octets, destination address through FCS; None picks 64 to 1518.
        :param rng: Random source; None uses the ``random`` module.
        :param dst: Destination address; None picks a random individual address.
        :param src: Source address; None picks a random individual, locally administered address.
        :param ethertype: Length/Type; the default is the local experimental EtherType 88-B5. None
            sends a length.
        :param tags: Tags to add."""
        rng = rng or random
        tags = list(tags or [])
        overhead = 18 + 4 * len(tags)
        if size is None:
            size = rng.randint(MIN_FRAME_SIZE, MAX_BASIC_FRAME_SIZE)
        n = max(0, size - overhead)
        if ethertype is None and n > MAX_LENGTH:
            raise ValueError(f"a length field cannot describe {n} octets of client data")
        payload = bytes(rng.getrandbits(8) for _ in range(n))
        if dst is None:
            dst = bytes([rng.getrandbits(8) & 0xFE] + [rng.getrandbits(8) for _ in range(5)])
        if src is None:
            src = bytes([(rng.getrandbits(8) & 0xFC) | 0x02] + [rng.getrandbits(8) for _ in range(5)])
        return cls(dst, src, ethertype, payload, tags, pad=size >= MIN_FRAME_SIZE)

    # ------------------------------------------------------------------ comparison and text
    def __eq__(self, other: object) -> bool:
        """Frames are equal when their octets on the wire are."""
        return isinstance(other, Frame) and self.pack() == other.pack()

    def __hash__(self) -> int:
        return hash(self.pack())

    def __str__(self) -> str:
        """Addresses, tags, Length/Type and size, with what a MAC Control frame asks for."""
        s = f"{mac_str(self.dst)} <- {mac_str(self.src)}"
        for tpid, tci in self.tags:
            s += f" tag {tpid:04X}:{tci:04X}"
        lt = self.length_type
        s += f" {'len' if lt <= MAX_LENGTH else 'type'} {lt:04X} {len(self)} octets"
        if self.is_pause:
            s += f" PAUSE {self.pause_time} quanta"
        elif self.is_pfc:
            s += " PFC " + ",".join(f"{p}:{t}" for p, t in self.pfc_times.items())
        return s


__all__ = ["Frame", "crc32", "fcs_octets", "mac", "mac_str"]
