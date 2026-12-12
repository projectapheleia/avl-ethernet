# Copyright 2026 Apheleia
#
# Description:
# Writes stimulus.pcapng, the capture file the gmii-capture example is driven from: a short
# exchange between a station (the MAC under the agent) and its peer, as a capture taken at
# the station would hold it. The frames have no FCS and are not padded, and each is marked
# outbound (sent by the station) or inbound. Run it again to change the stimulus:
#
#     python make_capture.py

import struct

from avl_ethernet import CaptureWriter, mac

STATION, PEER = mac("02-00-00-00-00-01"), mac("02-00-00-00-00-02")
STATION_IP, PEER_IP = bytes([192, 168, 0, 1]), bytes([192, 168, 0, 2])


def checksum(data: bytes) -> int:
    data += bytes(len(data) % 2)  # an odd octet is padded with a zero
    total = sum(struct.unpack(f">{len(data) // 2}H", data))
    while total >> 16:
        total = (total & 0xFFFF) + (total >> 16)
    return ~total & 0xFFFF


def arp(op: int, sha: bytes, spa: bytes, tha: bytes, tpa: bytes) -> bytes:
    dst = bytes([0xFF] * 6) if op == 1 else tha
    return dst + sha + b"\x08\x06" + struct.pack(">HHBBH", 1, 0x0800, 6, 4, op) + sha + spa + tha + tpa


def ipv4(src_mac: bytes, dst_mac: bytes, src: bytes, dst: bytes, protocol: int, data: bytes, vlan: int | None = None) -> bytes:
    header = struct.pack(">BBHHHBBH", 0x45, 0, 20 + len(data), 0, 0x4000, 64, protocol, 0) + src + dst
    header = header[:10] + struct.pack(">H", checksum(header)) + header[12:]
    tag = b"" if vlan is None else b"\x81\x00" + struct.pack(">H", vlan)
    return dst_mac + src_mac + tag + b"\x08\x00" + header + data


def icmp_echo(reply: bool, sequence: int, data: bytes) -> bytes:
    body = struct.pack(">BBHHH", 0 if reply else 8, 0, 0, 1, sequence) + data
    return body[:2] + struct.pack(">H", checksum(body)) + body[4:]


def udp(sport: int, dport: int, data: bytes) -> bytes:
    return struct.pack(">HHHH", sport, dport, 8 + len(data), 0) + data


ping = bytes(range(32))
FRAMES = [  # (time the frame ended in ps, direction, frame)
    (0, "tx", arp(1, STATION, STATION_IP, bytes(6), PEER_IP)),
    (3_000_000, "rx", arp(2, PEER, PEER_IP, STATION, STATION_IP)),
    (5_000_000, "tx", ipv4(STATION, PEER, STATION_IP, PEER_IP, 1, icmp_echo(False, 1, ping))),
    (8_000_000, "rx", ipv4(PEER, STATION, PEER_IP, STATION_IP, 1, icmp_echo(True, 1, ping))),
    (10_000_000, "tx", ipv4(STATION, PEER, STATION_IP, PEER_IP, 17, udp(4000, 5000, b"a datagram of the station"))),
    (19_000_000, "tx", ipv4(STATION, PEER, STATION_IP, PEER_IP, 17, udp(4000, 5000, bytes(1000)), vlan=5)),
    (20_000_000, "rx", ipv4(PEER, STATION, PEER_IP, STATION_IP, 17, udp(5000, 4000, b"and the answer of its peer"))),
]

if __name__ == "__main__":
    writer = CaptureWriter("stimulus.pcapng", interfaces=("station",), speed=1000, fcs=False)
    for time_ps, direction, frame in FRAMES:
        writer.write(frame, time_ps, direction=direction)
    writer.close()
