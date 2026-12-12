# Copyright 2026 Apheleia
#
# Description:
# Apheleia Verification Library Ethernet drivers.
#
# One driver class serves both sides of the interface. As the MAC it drives the transmit
# path; as the PHY it drives the receive path. Either way it sends the packets and
# inter-frame requests of its sequencer and fills the time between them with idle.

"""Drive one direction of a media independent interface.

``MacDriver`` plays the MAC and Reconciliation Sublayer on the transmit path, and
``PhyDriver`` the PHY on the receive path. Both keep the inter-packet gap, and both
watch the other direction through the monitor: for PAUSE frames, and on the MAC side
for link faults."""

from __future__ import annotations

import avl
import cocotb

from ._bus import Tick, clock, now_ps
from ._codec import FALSE_CARRIER, FAULT_CODES, IDLE, LPI, REMOTE_FAULT, gmii_symbols, ordered_set, xgmii_symbols
from ._frame import MAC_CONTROL_ADDRESS, mac
from ._interface import other
from ._item import SequenceItem
from ._rs import OK, PauseTimer
from ._spec import Spec

_CARRIER_EXTEND = 0x0F
_GMII_LPI = 0x01


class Driver(avl.Driver):
    """Driver of one direction; see :class:`MacDriver` and :class:`PhyDriver`."""

    side = "mac"
    """``"mac"`` (drives the transmit path) or ``"phy"`` (drives the receive path)."""

    def __init__(self, name: str, parent: avl.Component) -> None:
        """Initialize the driver.

        :param name: Name of the driver.
        :param parent: Parent component (the agent)."""
        super().__init__(name, parent)
        path = self.get_full_name()
        self.i_f = avl.Factory.get_variable(f"{path}.i_f", None)
        self.cfg = avl.Factory.get_variable(f"{path}.cfg", None)
        self.spec: Spec = avl.Factory.get_variable(f"{path}.spec", None)
        self.direction = "tx" if self.side == "mac" else "rx"
        """Direction this driver drives."""
        self.path = self.i_f.path(self.direction)
        self.tick = Tick(self.path.clk, self.spec.ddr, self.spec.transfer_ps)
        self.frame_port = avl.List()
        """Packets from the monitor, both directions."""
        self.event_port = avl.List()
        """Events from the monitor."""
        self.pause = PauseTimer(self.spec.pause_quantum_ps)
        """The pause the other side has asked of this driver."""
        self.link_fault = OK
        """MAC side, XGMII: link fault status of the receive path."""
        self.dic = 0
        """XGMII: the Deficit Idle Count (46.3.1.4)."""
        self.sent = 0
        """Packets sent."""
        self.held = 0
        """Packets that waited for a PAUSE or a link fault to end."""
        self.truncated = 0
        """MAC side, XGMII: frames cut short by a link fault that began while they were sent."""
        self.busy = False
        """An item is being sent."""
        self._in_frame = False
        self._pause_during_frame = False
        self._gap: float | None = None
        self._col: list[tuple[int, int]] = []
        self._addresses = (MAC_CONTROL_ADDRESS, mac(self.cfg.address))

    # ------------------------------------------------------------------ clocks and pins
    def clock_names(self) -> list[str]:
        """Names of the clocks this driver generates (``cfg.clocks``)."""
        if self.cfg.clocks == "none":
            return []
        tx, src = self.spec.tx_clock, self.spec.tx_clock_source
        mine = ([tx] if src == "mac" else []) if self.side == "mac" else (["rx_clk"] + ([tx] if src == "phy" else []))
        theirs = [c for c in (tx, "rx_clk") if c not in mine]
        alone = not (self.cfg.has_phy if self.side == "mac" else self.cfg.has_mac)
        return mine + (theirs if self.cfg.clocks == "all" and alone else [])

    def _idle_pins(self) -> None:
        """Put the driven path into normal inter-frame."""
        if self.spec.is_xgmii:
            self.path.data.value = sum(IDLE << (8 * i) for i in range(self.spec.lanes))
            self.path.ctrl.value = (1 << self.spec.lanes) - 1
        else:
            self.path.data.value = 0
            self.path.en.value = 0
            self.path.er.value = 0
            if self.side == "phy":
                self.i_f.crs.value = 0
                self.i_f.col.value = 0

    # ------------------------------------------------------------------ MII / GMII
    async def _cycle(self, d: int, en: int, er: int) -> None:
        """Drive one MII or GMII transfer."""
        await self.tick.wait()
        self.path.data.value = d
        self.path.en.value = en
        self.path.er.value = er
        if self.side == "phy":
            self.i_f.crs.value = en  # carrier sense follows receive activity (full duplex)
        if en:
            self._gap = 0
        elif self._gap is not None:
            self._gap += self.spec.bits / 8

    async def _send_gmii(self, item: SequenceItem) -> None:
        bits = self.spec.bits
        per = 8 // bits
        if item.kind == "frame":
            ipg = self.cfg.ipg if item.ipg is None else item.ipg
            while self._gap is not None and self._gap < ipg:
                await self._cycle(0, 0, 0)
            await self._hold(item)  # a PAUSE may have arrived during the gap
            self._in_frame = True
            preamble = item.preamble if not isinstance(item.preamble, int) else bytes([0x55] * item.preamble)
            for d, en, er in gmii_symbols(bits, preamble, item.sfd, item.data(), item.error_at, item.extra_nibble):
                await self._cycle(d, en, er)
            self._gap = 0
        elif item.kind == "lpi":
            for _ in range(item.count * per):
                await self._cycle(_GMII_LPI, 0, 1)
        elif item.kind == "false_carrier" and self.side == "phy":
            while self._gap is not None and self._gap < self.cfg.ipg:
                await self._cycle(0, 0, 0)  # a carrier is detected only once the line has been idle
            for _ in range(item.count * per):
                await self._cycle(FALSE_CARRIER, 0, 1)
            self._gap = 0
        elif item.kind == "carrier_extend" and bits == 8:
            for _ in range(item.count * per):
                await self._cycle(_CARRIER_EXTEND, 0, 1)
            self._gap = 0
        elif item.kind == "idle":
            for _ in range(item.count * per):
                await self._cycle(0, 0, 0)
            if self._gap is not None:
                self._gap -= item.count  # extra idle: it does not count towards the gap
        else:
            raise ValueError(f"{self.spec.name} has no '{item.kind}' item")

    # ------------------------------------------------------------------ XGMII
    async def _put(self, lanes: list[tuple[int, int]], item: SequenceItem | None = None) -> bool:
        """Send ``(octet, control)`` lanes, one transfer each time a column fills.

        :param item: The frame these lanes belong to. A link fault that begins while it is
            sent cuts it short at the next transfer, as a Reconciliation Sublayer may (46.3.4).
        :return: False if the frame was cut short."""
        for o, c in lanes:
            if (item is not None and not item.force and not self._col and self.side == "mac"
                    and self.cfg.link_fault and self.link_fault != OK):
                self.truncated += 1
                return False
            self._col.append((o, c))
            if len(self._col) == self.spec.lanes:
                await self.tick.wait()
                self.path.data.value = sum(x[0] << (8 * i) for i, x in enumerate(self._col))
                self.path.ctrl.value = sum(x[1] << i for i, x in enumerate(self._col))
                self._col = []
        return True

    async def _idles(self, n: int) -> None:
        """Send ``n`` Idle control characters."""
        await self._put([(IDLE, 1)] * n)
        if self._gap is not None:
            self._gap += n

    def _fault_column(self) -> list[tuple[int, int]] | None:
        """What a link fault puts in the next inter-frame column in place of the item's own:
        Remote Fault for Local Fault, Idle for the other faults, None with no fault (46.3.4.3)."""
        if self.side != "mac" or not self.cfg.link_fault or self.link_fault == OK:
            return None
        if self.link_fault == "local":
            return ordered_set(REMOTE_FAULT, self.spec.align)
        return [(IDLE, 1)] * self.spec.align

    async def _column_boundary(self) -> None:
        """Fill the column in progress with Idle."""
        r = len(self._col) % self.spec.align
        if r:
            await self._idles(self.spec.align - r)

    async def _send_xgmii(self, item: SequenceItem) -> None:
        align = self.spec.align
        if item.kind == "frame":
            ipg = self.cfg.ipg if item.ipg is None else item.ipg
            n = 0 if self._gap is None else max(0, int(ipg - self._gap))
            pos = len(self._col)
            if item.start_lane is not None:
                n += (item.start_lane - pos - n) % self.spec.lanes
            elif (pos + n) % align:
                r = (pos + n) % align
                if self.cfg.dic and self.dic + r <= self.spec.dic_max and n >= r:
                    n -= r  # delete idles: the gap is shorter than asked for
                    self.dic += r
                else:
                    n += align - r
                    if self.cfg.dic:
                        self.dic = max(0, self.dic - (align - r))
            await self._idles(n)
            if self._is_held(item):  # a PAUSE or a fault may have arrived during the gap
                await self._hold(item)
                await self._column_boundary()
                if self._col:
                    await self._idles(self.spec.lanes - len(self._col))
            self._in_frame = True
            preamble = item.preamble if not isinstance(item.preamble, int) else bytes([0x55] * item.preamble)
            whole = await self._put(xgmii_symbols(preamble, item.sfd, item.data(), item.error_at, item.terminate), item)
            self._gap = 1 if item.terminate and whole else 0
            if self._col:  # put the end of the packet on the pins before the item is done
                await self._idles(self.spec.lanes - len(self._col))
        elif item.kind == "fault":
            await self._column_boundary()
            value = FAULT_CODES.get(item.fault, item.fault)
            for _ in range(item.count):
                await self._put(ordered_set(value, align))
            if self._gap is not None:
                self._gap += item.count * align
        elif item.kind == "lpi":
            await self._column_boundary()
            n = -(-item.count // align) * align
            for _ in range(n // align):
                await self._put(self._fault_column() or [(LPI, 1)] * align)  # a link fault comes first
            if self._gap is not None:
                self._gap += n
        elif item.kind == "idle":
            left = item.count
            while left > 0:
                column = self._fault_column()
                if column:  # a link fault comes first, in whole columns
                    await self._column_boundary()
                await self._put(column or [(IDLE, 1)])
                left -= align if column else 1  # extra idle: it does not count towards the gap
        else:
            raise ValueError(f"{self.spec.name} has no '{item.kind}' item")

    # ------------------------------------------------------------------ common
    async def _idle(self) -> None:
        """Send one transfer of inter-frame: Idle, or what the link fault status calls for."""
        if not self.spec.is_xgmii:
            await self._cycle(0, 0, 0)
            return
        await self._column_boundary()
        if self._col:
            while self._col:  # the rest of a transfer begun: a link fault still comes first
                await self._put(self._fault_column() or [(IDLE, 1)] * self.spec.align)
                if self._gap is not None:
                    self._gap += self.spec.align
        elif self.side == "mac" and self.cfg.link_fault and self.link_fault == "local":
            # Remote Fault ordered sets, continuously (46.3.4.3 b)
            await self._put(ordered_set(REMOTE_FAULT, self.spec.align) * (self.spec.lanes // self.spec.align))
            if self._gap is not None:
                self._gap += self.spec.lanes
        else:
            await self._idles(self.spec.lanes)

    def _is_held(self, item: SequenceItem) -> bool:
        """Whether a PAUSE or a link fault holds this item back."""
        if item.kind != "frame" or item.force:
            return False
        if self.side == "mac" and self.cfg.link_fault and self.link_fault != OK:
            return True
        if item.frame is not None and item.frame.is_mac_control:
            return False  # PAUSE does not inhibit MAC Control frames (31B.1)
        return self.cfg.pause_rx and self.pause.paused(now_ps())

    async def _hold(self, item: SequenceItem) -> None:
        """Send inter-frame for as long as a PAUSE or a link fault holds the item back."""
        if self._is_held(item):
            self.held += 1
            while self._is_held(item):
                await self._idle()

    async def send(self, item: SequenceItem) -> None:
        """Send one item: wait out a PAUSE or link fault, then drive it.

        :param item: Packet or inter-frame request."""
        self.busy = True
        item.direction = self.direction
        await self._hold(item)
        item.time_ps = now_ps()
        if self.spec.is_xgmii:
            await self._send_xgmii(item)
        else:
            await self._send_gmii(item)
        item.end_ps = now_ps()
        if self._in_frame and self._pause_during_frame:
            self.pause.restart(item.end_ps)  # the timer starts when the transmission has ended
        self._in_frame = self._pause_during_frame = False
        if item.kind == "frame":
            self.sent += 1
        self.busy = False

    async def _frames(self) -> None:
        """Act on packets the monitor saw: PAUSE frames for this driver, and PHY loopback."""
        while True:
            item = await self.frame_port.blocking_pop()
            if item.direction != other(self.direction):
                continue
            f = item.frame
            if (self.cfg.pause_rx and f is not None and f.is_pause and item.fcs_ok and not item.errors
                    and len(item.octets) == self.spec.min_frame and f.dst in self._addresses):
                self.pause.pause(f.pause_time, item.end_ps)
                self._pause_during_frame = self._in_frame
                self.debug(f"PAUSE for {f.pause_time} quanta")
            if self.side == "phy" and self.cfg.phy_loopback and item.sfd_ok and item.aborted is None:
                echo = SequenceItem(f"loop_{item.txn}", None)
                echo.octets = item.octets
                echo.frame = item.frame
                echo.error_at = list(item.errors) or None
                echo.force = True
                self.seq_item_port.append(echo)

    async def _events(self) -> None:
        """Follow the link fault status of the receive path."""
        while True:
            ev = await self.event_port.blocking_pop()
            if self.side == "mac" and ev.direction == "rx" and ev.kind == "link_fault":
                self.link_fault = ev.value

    def idle(self) -> bool:
        """Whether the driver has nothing left to send."""
        return not self.busy and not self.seq_item_port

    async def run_phase(self) -> None:
        """Start the clocks, then send items from the sequencer with idle between them."""
        self._idle_pins()
        names = self.clock_names()
        if names:
            cocotb.start_soon(clock([getattr(self.i_f, n) for n in names], self.spec.period_ps))
        cocotb.start_soon(self._frames())
        cocotb.start_soon(self._events())
        while True:
            if self.seq_item_port:
                item = self.seq_item_port.pop(0)
                await self.send(item)
                item.set_event("done")
            else:
                await self._idle()


class MacDriver(Driver):
    """The MAC and Reconciliation Sublayer: drives the transmit path.

    It sends each packet with its preamble and SFD after an inter-packet gap of at least
    ``cfg.ipg`` octets. On an XGMII it aligns Start with the Deficit Idle Count
    (``cfg.dic``) and follows link fault signaling (``cfg.link_fault``): Remote Fault ordered
    sets while the receive path reports Local Fault, Idle while it reports Remote Fault,
    and no frames until the fault clears. A PAUSE frame on the receive path holds its data
    frames back (``cfg.pause_rx``). It generates the GMII or XGMII transmit clock."""

    side = "mac"


class PhyDriver(Driver):
    """The PHY: drives the receive path.

    It sends each packet as a PHY would deliver it, and can shorten the preamble, signal a
    receive error, false carrier, low power idle or, on an XGMII, a fault ordered set. With
    ``cfg.phy_loopback`` it returns every whole packet of the transmit path. It generates the
    receive clock, and both clocks of an MII. On an MII or GMII, CRS follows the receive
    activity and COL stays low (full duplex)."""

    side = "phy"


__all__ = ["Driver", "MacDriver", "PhyDriver"]
