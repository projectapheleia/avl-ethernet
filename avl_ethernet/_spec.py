# Copyright 2026 Apheleia
#
# Description:
# Apheleia Verification Library Ethernet interface and speed tables.
#
# Everything that differs between the media independent interfaces and their speeds is here:
# the clock, the inter-packet gap, the Start alignment and the PAUSE reaction time, each with
# the clause or table of IEEE Std 802.3-2022 it was taken from. 800 Gb/s is from the amendment
# IEEE Std 802.3df-2024 (Clause 170 and its changes to Clause 4 and Annex 31B).

"""Select the interface type and speed an agent works at.

``Spec`` is shared by every component of an agent. It is built from the interface (MII,
GMII or XGMII with four or eight lanes) and the configured speed, and gives the
transfer period, the inter-packet gap limits, the Start lanes and the PAUSE timing."""

from __future__ import annotations

from ._frame import MAX_ENVELOPE_FRAME_SIZE, MIN_FRAME_SIZE, PAUSE_QUANTUM_BITS

INTER_PACKET_GAP = 12
"""interPacketGap in octets: 96 bit times at every speed (Table 4-2)."""

# kind, lanes -> {speed in Mb/s: (interface name, clause)}
SPEEDS: dict[tuple[str, int], dict[int, tuple[str, str]]] = {
    ("mii", 0): {10: ("MII", "22"), 100: ("MII", "22")},
    ("gmii", 1): {1000: ("GMII", "35")},
    ("xgmii", 4): {2500: ("XGMII", "46"), 5000: ("XGMII", "46"), 10000: ("XGMII", "46"), 25000: ("25GMII", "106")},
    ("xgmii", 8): {2500: ("XGMII (64-bit)", "46"), 5000: ("XGMII (64-bit)", "46"), 10000: ("XGMII (64-bit)", "46"),
                   25000: ("25GMII (64-bit)", "106"), 40000: ("XLGMII", "81"), 50000: ("50GMII", "132"),
                   100000: ("CGMII", "81"), 200000: ("200GMII", "117"), 400000: ("400GMII", "117"),
                   800000: ("800GMII", "170")},
}
"""Speeds each interface runs at, with the interface's name at that speed and its clause."""

DEFAULT_SPEED = {("mii", 0): 100, ("gmii", 1): 1000, ("xgmii", 4): 10000, ("xgmii", 8): 100000}
"""Speed in Mb/s an agent uses when ``cfg.speed`` is not set."""

PAUSE_LATENCY = {10: 1, 100: 1, 1000: 2, 2500: 6, 5000: 12, 10000: 60, 25000: 80, 40000: 118, 50000: 117,
                 100000: 394, 200000: 453, 400000: 905, 800000: 1810}
"""pause_quanta after a PAUSE frame within which a station may still start a frame (31B.3.7).
The 2.5, 5 and 10 Gb/s values are those for PHYs other than BASE-T, which the standard gives
34, 42 and 74."""

MIN_RX_IPG = {10: 6, 100: 6, 1000: 8, 2500: 5, 5000: 5, 10000: 5, 25000: 5, 40000: 1, 50000: 1, 100000: 1,
              200000: 1, 400000: 1, 800000: 1}
"""Smallest inter-packet gap in octets a receiving MAC must accept: 47 bit times at 10 Mb/s
(Table 4-2 NOTE 1, used for the MII at both speeds), 64 at 1 Gb/s (NOTE 3), 40 on the XGMII
and 25GMII (NOTE 4, 46.2.1) and 8 from 40 Gb/s (NOTE 7, 81.2.1)."""

NO_LPI = frozenset({800000})
"""Speeds whose interface has no low power idle: the 800GMII works as the CGMII does, without
Energy-Efficient Ethernet (170.1.7, 170.3)."""


class Spec:
    """Interface type and speed of one agent, with the limits that follow from them."""

    def __init__(self, kind: str, lanes: int = 0, speed: int | None = None, ddr: bool = False) -> None:
        """Select an interface and speed.

        :param kind: ``"mii"``, ``"gmii"`` or ``"xgmii"``.
        :param lanes: Octets per transfer of an ``xgmii_if`` (4 or 8); ignored otherwise.
        :param speed: MAC data rate in Mb/s; None takes the interface's default.
        :param ddr: XGMII transfers on both clock edges (46.3.1.1) rather than on one.
        :raises ValueError: If the interface does not run at ``speed``."""
        key = (kind, lanes if kind == "xgmii" else (0 if kind == "mii" else 1))
        if key not in SPEEDS:
            raise ValueError(f"no interface {kind} with {lanes} lanes")
        speed = DEFAULT_SPEED[key] if speed is None else int(speed)
        if speed not in SPEEDS[key]:
            raise ValueError(f"{kind} does not run at {speed} Mb/s (it runs at {sorted(SPEEDS[key])})")
        self.kind = kind
        """``"mii"``, ``"gmii"`` or ``"xgmii"``."""
        self.speed = speed
        """MAC data rate in Mb/s."""
        self.name, self.clause = SPEEDS[key][speed]
        """Name of the interface at this speed and the clause that specifies it."""
        self.lanes = lanes if kind == "xgmii" else 1
        """Octets per transfer on an XGMII; 1 otherwise."""
        self.bits = {"mii": 4, "gmii": 8}.get(kind, 8 * self.lanes)
        """Data bits per transfer."""
        self.ddr = bool(ddr) and kind == "xgmii"
        """Transfers on both clock edges."""
        self.transfer_ps = self.bits * 1_000_000 // speed
        """Time of one transfer in ps."""
        self.period_ps = self.transfer_ps * (2 if self.ddr else 1)
        """Clock period in ps."""
        self.octet_ps = 8_000_000 / speed
        """Time of one octet in ps."""
        self.is_xgmii = kind == "xgmii"
        """The interface carries control characters (Start, Terminate, Idle, Sequence)."""
        self.lpi = speed not in NO_LPI
        """The interface can signal low power idle; the 800GMII cannot (170.3)."""
        self.align = 1 if not self.is_xgmii else (8 if speed >= 40000 else 4)
        """Lanes between allowed Start positions: Start is in lane 0 of a 4-octet column up to
        25 Gb/s (46.3.1.4) and in lane 0 of the 8-octet transfer from 40 Gb/s (81.3.1.4, 170.3)."""
        self.start_lanes = tuple(range(0, self.lanes, self.align)) if self.is_xgmii else (0,)
        """Lanes a Start control character may be in."""
        self.dic_max = self.align - 1 if self.is_xgmii else 0
        """Largest Deficit Idle Count: 3 with four-octet alignment, 7 with eight (46.3.1.4, 81.3.1.4)."""
        self.ipg = INTER_PACKET_GAP
        """Inter-packet gap a transmitter leaves, in octets (Table 4-2)."""
        self.min_ipg_tx = INTER_PACKET_GAP - self.dic_max
        """Smallest gap on the transmit path: 12 octets, less the idles the Deficit Idle Count
        allows a Reconciliation Sublayer to delete."""
        self.min_ipg_rx = MIN_RX_IPG[speed]
        """Smallest gap on the receive path, in octets."""
        self.min_frame = MIN_FRAME_SIZE
        """minFrameSize in octets."""
        self.max_frame = MAX_ENVELOPE_FRAME_SIZE
        """maxEnvelopeFrameSize in octets."""
        self.pause_quantum_ps = PAUSE_QUANTUM_BITS * 1_000_000 // speed
        """One pause_quantum in ps (31B.2)."""
        self.pause_latency = PAUSE_LATENCY[speed]
        """pause_quanta a station has to stop starting frames after a PAUSE (31B.3.7)."""
        self.tx_clock = "tx_clk" if kind != "gmii" else "gtx_clk"
        """Name of the transmit clock signal."""
        self.tx_clock_source = "phy" if kind == "mii" else "mac"
        """Side that sources the transmit clock (22.2.2.1, 35.2.2.1, 46.3.1.1); the receive
        clock always comes from the PHY."""

    def octets(self, transfers: float) -> float:
        """Octets carried by a number of transfers."""
        return transfers * self.bits / 8

    def __str__(self) -> str:
        rate = f"{self.speed // 1000} Gb/s" if self.speed >= 1000 and self.speed % 1000 == 0 else \
            (f"{self.speed / 1000:g} Gb/s" if self.speed >= 1000 else f"{self.speed} Mb/s")
        return f"{self.name} {rate} (Clause {self.clause}){' DDR' if self.ddr else ''}"


__all__ = ["Spec", "SPEEDS", "INTER_PACKET_GAP"]
