# Copyright 2026 Apheleia
#
# Description:
# Python view of the mii_if, gmii_if and xgmii_if SystemVerilog interfaces
# (avl_ethernet/rtl/avl_ethernet.sv).

"""Expose the SystemVerilog media independent interfaces to cocotb components.

``Interface`` works out which interface a handle is, binds its signals by name and
gives each direction (transmit and receive) one view: its clock, data and control
signals. Its read methods say whether every bit was a known 0 or 1."""

from __future__ import annotations

from typing import Any

from cocotb.handle import HierarchyObject

_UNKNOWN_TO_0 = str.maketrans("xXzZuUwW-", "000000000")

SIGNALS = {
    "mii": ["tx_clk", "txd", "tx_en", "tx_er", "rx_clk", "rxd", "rx_dv", "rx_er", "crs", "col"],
    "gmii": ["gtx_clk", "txd", "tx_en", "tx_er", "rx_clk", "rxd", "rx_dv", "rx_er", "crs", "col"],
    "xgmii": ["tx_clk", "txd", "txc", "rx_clk", "rxd", "rxc"],
}
"""Signals of each interface."""

DIRECTIONS = ("tx", "rx")
"""``"tx"``: MAC to PHY. ``"rx"``: PHY to MAC."""


def other(direction: str) -> str:
    """The opposite direction."""
    return "rx" if direction == "tx" else "tx"


class Path:
    """One direction of an interface: its clock, data and control signal handles."""

    def __init__(self, i_f: Interface, direction: str) -> None:
        """Bind the signals of one direction.

        :param i_f: The interface.
        :param direction: ``"tx"`` or ``"rx"``."""
        self.direction = direction
        tx = direction == "tx"
        self.clk = getattr(i_f, ("gtx_clk" if i_f.kind == "gmii" else "tx_clk") if tx else "rx_clk")
        """Clock the path is synchronous to."""
        self.clk_name = ("gtx_clk" if i_f.kind == "gmii" else "tx_clk") if tx else "rx_clk"
        self.data = i_f.txd if tx else i_f.rxd
        """TXD or RXD."""
        if i_f.kind == "xgmii":
            self.ctrl = i_f.txc if tx else i_f.rxc
            """TXC or RXC (XGMII)."""
            self.names = ("txd", "txc") if tx else ("rxd", "rxc")
        else:
            self.en = i_f.tx_en if tx else i_f.rx_dv
            """TX_EN or RX_DV (MII, GMII)."""
            self.er = i_f.tx_er if tx else i_f.rx_er
            """TX_ER or RX_ER (MII, GMII)."""
            self.names = ("txd", "tx_en", "tx_er") if tx else ("rxd", "rx_dv", "rx_er")


class Interface:
    """Bind one ``mii_if``, ``gmii_if`` or ``xgmii_if`` instance."""

    def __init__(self, hdl: HierarchyObject) -> None:
        """Wrap one interface instance.

        The interface type is recognised from its signals: ``txc`` makes it an XGMII,
        ``gtx_clk`` a GMII, anything else an MII. Signals are looked up by name because
        some simulators do not list the members of an interface.

        :param hdl: Handle to the interface instance.
        :raises ValueError: If an ``xgmii_if`` has neither four nor eight lanes."""
        self.hdl = hdl
        if getattr(hdl, "txc", None) is not None:
            self.kind = "xgmii"
        elif getattr(hdl, "gtx_clk", None) is not None:
            self.kind = "gmii"
        else:
            self.kind = "mii"
        """``"mii"``, ``"gmii"`` or ``"xgmii"``."""
        for s in SIGNALS[self.kind]:
            setattr(self, s, getattr(hdl, s))
        self.LANES = int(hdl.LANES.value) if self.kind == "xgmii" else 0
        """Octets per transfer of an ``xgmii_if``; 0 on the other interfaces."""
        if self.kind == "xgmii" and self.LANES not in (4, 8):
            raise ValueError(f"xgmii_if LANES must be 4 or 8, got {self.LANES}")
        self.tx = Path(self, "tx")
        """The transmit path, MAC to PHY."""
        self.rx = Path(self, "rx")
        """The receive path, PHY to MAC."""

    def path(self, direction: str) -> Path:
        """The path of one direction.

        :param direction: ``"tx"`` or ``"rx"``."""
        return self.tx if direction == "tx" else self.rx

    def set(self, name: str, value: int) -> None:
        """Drive a signal if the interface has it.

        :param name: Signal attribute name.
        :param value: Value to drive; ignored if the signal is absent."""
        sig = getattr(self, name, None)
        if sig is not None:
            sig.value = value

    def get(self, name: str, default: Any = None) -> int:
        """Read a signal, replacing unknown bits with zero.

        :param name: Signal attribute name.
        :param default: Value returned if the signal is absent."""
        return self.get_checked(name, default)[0]

    def get_checked(self, name: str, default: Any = None) -> tuple[int, bool]:
        """Read a signal as an int and say whether every bit was a known 0 or 1.

        :param name: Signal attribute name.
        :param default: Value returned if the signal is absent.
        :return: ``(value, known)``; unknown bits read as zero and make ``known`` false."""
        sig = getattr(self, name, None)
        if sig is None:
            return default, True
        return read(sig)


def read(sig) -> tuple[int, bool]:
    """Read a signal handle as ``(value, known)``; unknown bits read as zero."""
    v = sig.value
    try:
        return int(v), True
    except ValueError:
        return int(str(v).translate(_UNKNOWN_TO_0), 2), False


def unknown(sig) -> int:
    """Mask of the bits of a signal handle that are not 0 or 1."""
    return int("".join("0" if b in "01" else "1" for b in str(sig.value)), 2)


__all__ = ["Interface", "Path", "DIRECTIONS", "other", "read", "unknown"]
