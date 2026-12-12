# Copyright 2026 Apheleia
#
# Description:
# Apheleia Verification Library Ethernet protocol checker.
#
# Judges what the monitor reports against IEEE Std 802.3-2022. Every rule has a stable name
# (RULES), which a violation message starts with, ``counts`` is keyed by, and a test can
# put in ``ignore``.

"""Check packets and inter-frame signaling against IEEE Std 802.3.

``Checker`` consumes the monitor's packets and events. It reports each broken rule with
its name and clause, annotates the packet, and fails the test in the report phase when
the number of errors differs from ``cfg.expected_errors``."""

from __future__ import annotations

import avl
import cocotb
from cocotb.triggers import RisingEdge, Timer

from ._bus import now_ps
from ._codec import CONTROL_NAMES, FAULT_NAMES, IDLE, REMOTE_FAULT, SEQUENCE
from ._frame import MAC_CONTROL_ADDRESS, MAX_LENGTH, crc32, mac
from ._interface import DIRECTIONS, other
from ._item import BusEvent, SequenceItem
from ._rs import OK, PauseTimer
from ._spec import Spec

RULES: dict[str, tuple[str, str]] = {
    "PREAMBLE": ("the preamble is 7 octets of 10101010 (on an XGMII the first is the Start)",
                 "22.2.3.2.1, 35.2.3.2.1, 46.2.2"),
    "SFD": ("a packet carries a start frame delimiter", "3.2.2, 22.2.2.8, 35.2.2.8"),
    "MIN_FRAME": ("a frame is at least minFrameSize (64 octets)", "4.2.3.3, Table 4-2"),
    "MAX_FRAME": ("a frame is no longer than the largest frame size supported", "3.2.7, Table 4-2"),
    "FCS": ("the frame check sequence matches the frame", "3.2.9, 3.4 c"),
    "LENGTH": ("a length in Length/Type agrees with the MAC client data", "3.2.6, 3.4 a"),
    "ALIGNMENT": ("a frame is a whole number of octets", "3.4 b, 22.2.3.5"),
    "ERROR": ("no error is signalled inside a frame", "22.2.2.5, 22.2.2.10, 35.2.2.5, 35.2.2.9, 46.3.3"),
    "IPG": ("the inter-packet gap is at least the minimum", "Table 4-2, 46.2.1, 81.2.1"),
    "DIC": ("the Deficit Idle Count stays within its bound", "46.3.1.4, 81.3.1.4"),
    "START_LANE": ("the Start control character is in lane 0", "46.2.2, 46.3.1.4, 81.2.2"),
    "CONTROL_IN_FRAME": ("a frame ends with Terminate, not another control character", "46.3.3.1"),
    "DATA_OUTSIDE_FRAME": ("no data octets between frames", "46.2, 46.3.1.2"),
    "TERMINATE": ("Terminate ends a frame only", "46.2.4"),
    "RESERVED_CODE": ("no reserved encoding", "Tables 22-1, 22-2, 35-1, 35-2, 46-3, 46-4"),
    "SEQUENCE_LANE": ("a Sequence control character is in lane 0", "Table 46-3, 81.3.4"),
    "SEQUENCE_RESERVED": ("a Sequence ordered set is one of those defined", "Table 46-5, Table 81-5"),
    "LPI_LANES": ("LPI is signalled on all lanes together", "Table 46-3"),
    "LPI": ("low power idle only on a link with Energy-Efficient Ethernet, and never on the 800GMII",
            "22.2.2.4, 35.2.2.4, 46.3.1.5, 78, 170.3"),
    "CARRIER_EXTEND": ("carrier extension directly follows a frame", "35.2.2.4, 35.2.2.8"),
    "MAC_CONTROL_SIZE": ("a MAC Control frame is minFrameSize long", "31.4.1"),
    "PAUSE_DA": ("a PAUSE or PFC frame goes to 01-80-C2-00-00-01 or to an individual address", "31B.1, 31B.3.3, 31D.1"),
    "PAUSE_RESPONSE": ("no data frame starts while a PAUSE holds its sender", "31B.3.7"),
    "RS_FAULT_TX": ("a Reconciliation Sublayer sends Remote Fault only", "46.3.4"),
    "LINK_FAULT_RESPONSE": ("the transmit path answers a link fault: Remote Fault for Local Fault, Idle "
                            "otherwise, and no frames", "46.3.4.3"),
    "CLOCK": ("the clock runs at the frequency of the speed", "22.2.2.1, 35.2.2.1, 46.3.1.1, 81.3.1.1, 106.3"),
    "UNKNOWN": ("no X or Z on the interface", "22.2.2, 35.2.2, 46.3"),
}
"""Every rule: name -> (what the standard requires, where in IEEE Std 802.3-2022; Clause 170 is
in IEEE Std 802.3df-2024)."""

_EVENT_RULES = {"reserved": "RESERVED_CODE", "data_outside_frame": "DATA_OUTSIDE_FRAME",
                "sequence_lane": "SEQUENCE_LANE", "lpi_partial": "LPI_LANES",
                "terminate_outside_frame": "TERMINATE", "unknown": "UNKNOWN"}


class Checker(avl.Component):
    """Protocol checker fed by the monitor.

    Each packet is checked for its preamble and SFD, size, FCS, length field, alignment,
    signalled errors, inter-packet gap and, on an XGMII, Start lane, ending and Deficit
    Idle Count. Between packets it checks the encodings, the Sequence ordered sets, the
    response of the transmit path to link faults, PAUSE frames being obeyed and the clocks.

    The transmit path is held to what a MAC must send; the receive path to what a MAC
    must accept, so there a shorter preamble (MII, GMII) and a shorter gap are legal.

    A violation is logged as an error starting with the rule's name, counted in ``counts``
    and added to the packet's ``violations``. Names in ``ignore`` are logged as warnings
    and not counted as errors."""

    def __init__(self, name: str, parent: avl.Component) -> None:
        """Initialize the checker.

        Factory variable: ``<path>.ignore`` (list of rule names to report as warnings).

        :param name: Name of the checker.
        :param parent: Parent component (the agent)."""
        super().__init__(name, parent)
        path = self.get_full_name()
        self.i_f = avl.Factory.get_variable(f"{path}.i_f", None)
        self.cfg = avl.Factory.get_variable(f"{path}.cfg", None)
        self.spec: Spec = avl.Factory.get_variable(f"{path}.spec", None)
        self.ignore: list[str] = avl.Factory.get_variable(f"{path}.ignore", [])
        self.item_port = avl.List()
        self.event_port = self.item_port  # one queue: packets and events are judged in the order seen
        self.checked_export = avl.Port("checked_export", self)
        """Each packet again, once checked (with ``violations`` and ``dic`` filled)."""
        self.violation_export = avl.Port("violation_export", self)
        """``(rule, message, item or None)`` for every violation, ignored ones included."""
        self.errors = 0
        """Violations counted as errors."""
        self.counts: dict[str, int] = {}
        """Violations per rule name, ignored ones included."""
        self.violations: list[str] = []
        """Every violation message, in order."""
        self.checked = {d: 0 for d in DIRECTIONS}
        """Packets checked per direction."""
        self.truncated = 0
        """XGMII transmit frames cut short by a link fault, which is not an error (46.3.4)."""
        self.dic = 0
        """Deficit Idle Count of the transmit path, as the gaps seen imply it."""
        self.pause = {d: PauseTimer(self.spec.pause_quantum_ps) for d in DIRECTIONS}
        """Per direction, the pause its sender was last asked to keep."""
        self._pauses: dict[str, list[list[int]]] = {d: [] for d in DIRECTIONS}  # [received, until, quanta, deadline]
        self._sources: dict[str, set[bytes]] = {d: set() for d in DIRECTIONS}
        self._fault_flagged = -1
        self._lpi = {d: False for d in DIRECTIONS}
        self._faults: list[list] = []  # [since, until or None, status] of the receive path
        # One column of an XGMII: a 64-bit interface below 40 Gb/s carries two per transfer
        self._column_ps = self.spec.transfer_ps * self.spec.align // max(1, self.spec.lanes) if self.spec.is_xgmii else self.spec.transfer_ps
        self.link_fault = {d: OK for d in DIRECTIONS}
        """Link fault status per direction (XGMII)."""
        self._seq: dict[str, int | None] = {d: None for d in DIRECTIONS}
        self._fault_since = 0
        self._periods: dict[str, int | None] = {}
        self._edges: dict[str, int] = {}

    # ------------------------------------------------------------------ reporting
    def violation(self, rule: str, msg: str, item: SequenceItem | None = None) -> None:
        """Report a broken rule.

        :param rule: Rule name, a key of :data:`RULES`.
        :param msg: What was seen.
        :param item: The packet concerned, if any."""
        text = f"[{rule}] {msg} [IEEE 802.3 {RULES[rule][1]}]"
        self.counts[rule] = self.counts.get(rule, 0) + 1
        if item is not None:
            item.violations.append(rule)
        self.violation_export.write((rule, text, item))
        if rule in self.ignore:
            self.warning(f"(ignored) {text}")
            return
        self.violations.append(text)
        self.errors += 1
        self.error(text)

    # ------------------------------------------------------------------ packets
    def check(self, item: SequenceItem) -> None:
        """Check one packet from the monitor.

        :param item: The packet; ``violations`` and ``dic`` are filled in."""
        spec, cfg, d = self.spec, self.cfg, item.direction
        who = f"{d} packet #{item.txn}"
        self.checked[d] += 1
        if not item.known:
            self.violation("UNKNOWN", f"{who}: X or Z while it was on the pins", item)

        # A Reconciliation Sublayer may cut a frame short when a link fault begins (46.3.4)
        # and then sends what the fault calls for: Remote Fault for Local Fault, Idle otherwise (46.3.4.3)
        # The fault may be any in force during the time allowed to respond before the frame ended
        cut = False
        if spec.is_xgmii and d == "tx" and item.aborted in (SEQUENCE, IDLE):
            allowed = cfg.link_fault_latency * self._column_ps
            cut = any(since <= item.end_ps + 2 * self._column_ps and (until is None or until >= item.end_ps - allowed)
                      and item.aborted == (SEQUENCE if status == "local" else IDLE)
                      for since, until, status in self._faults)

        # Start, preamble and SFD
        if spec.is_xgmii and item.start_lane not in spec.start_lanes:
            self.violation("START_LANE", f"{who}: Start in lane {item.start_lane}", item)
        if cut:
            pass  # what was sent of the preamble is not judged
        elif not item.sfd_ok:
            self.violation("SFD", f"{who}: no start frame delimiter in {len(item.symbols)} "
                           f"{'nibbles' if spec.bits == 4 else 'octets'}", item)
        else:
            short_ok = d == "rx" and (not spec.is_xgmii or (spec.speed == 2500 and item.preamble == 6))
            if item.preamble != 7 and not (short_ok and item.preamble < 7):
                self.violation("PREAMBLE", f"{who}: {item.preamble} preamble octets before the SFD", item)

        # How it ended, and errors signalled inside it
        if cut:
            self.truncated += 1
        elif item.aborted is not None:
            name = CONTROL_NAMES.get(item.aborted, "a reserved control character")
            self.violation("CONTROL_IN_FRAME", f"{who}: ended by {name} ({item.aborted:#04x})", item)
        if item.errors and not cut:  # a frame being cut short may be marked with Error (46.3.3.2)
            self.violation("ERROR", f"{who}: error signalled at octet {item.errors[0]}"
                           + (f" and {len(item.errors) - 1} more" if len(item.errors) > 1 else ""), item)
        # A receiver drops the odd nibble and takes the frame if its FCS is good (4.2.4.2.1)
        if item.excess_nibble and (d == "tx" or not item.fcs_ok):
            self.violation("ALIGNMENT", f"{who}: an odd number of nibbles after the SFD", item)

        if item.sfd_ok and cfg.check_frames and not cut:
            self._check_frame(item, who)
        if cfg.check_ipg:
            self._check_gap(item, who)
        if cfg.check_pause:
            self._check_pause(item, who)
        if spec.is_xgmii and cfg.check_link_fault and d == "tx":
            allowed = cfg.link_fault_latency * self._column_ps
            # No part of a frame may lie in a fault once the time allowed to respond has passed,
            # whether the frame began before the fault, inside that time or after it
            for since, until, status in self._faults:
                if max(item.time_ps, since + allowed + 1) < min(item.end_ps, until or item.end_ps):
                    how = "started" if item.time_ps > since + allowed else "still sent"
                    self.violation("LINK_FAULT_RESPONSE", f"{who}: frame {how} more than {cfg.link_fault_latency} "
                                   f"columns after the receive path reported {status} fault", item)
                    break
            # Frames come in order: a fault that ended well before this one began is not needed again
            self._faults = [f for f in self._faults if f[1] is None or f[1] + allowed >= item.time_ps]
        self.checked_export.write(item)

    def _fault_at(self, time_ps: int, after_ps: int = 0) -> str | None:
        """The link fault status of the receive path at a time, if it was not OK and had been
        so for longer than ``after_ps``."""
        for since, until, status in reversed(self._faults):
            if since + after_ps <= time_ps and (until is None or time_ps <= until):
                return status
        return None

    def _check_frame(self, item: SequenceItem, who: str) -> None:
        """Size, FCS, length field and MAC Control format of one frame."""
        n = len(item.octets)
        if n < self.spec.min_frame:
            self.violation("MIN_FRAME", f"{who}: {n} octets", item)
        if n > self.cfg.max_frame_size:
            self.violation("MAX_FRAME", f"{who}: {n} octets, more than {self.cfg.max_frame_size}", item)
        # An error already reported says the octets are not to be trusted (an XGMII Error replaces one)
        if n >= 5 and not item.errors and crc32(item.octets[:-4]) != int.from_bytes(item.octets[-4:], "little"):
            self.violation("FCS", f"{who}: FCS {int.from_bytes(item.octets[-4:], 'little'):08x}, expected "
                           f"{crc32(item.octets[:-4]):08x}", item)
        f = item.frame
        if f is None:
            return
        lt = f.length_type
        if lt <= MAX_LENGTH and not f.tags:  # 3.4 a) is about the field at octet 12, a TPID in a tagged frame
            body = n - len(f.header()) - 4
            if body < lt:
                self.violation("LENGTH", f"{who}: length field {lt} but {body} octets of client data", item)
            elif body > lt and n > self.spec.min_frame:
                self.violation("LENGTH", f"{who}: length field {lt} but {body} octets before the FCS in a frame "
                               f"that needs no pad", item)
        if f.is_mac_control:
            if n != self.spec.min_frame:
                self.violation("MAC_CONTROL_SIZE", f"{who}: MAC Control frame of {n} octets", item)
            if (f.is_pause or f.is_pfc) and f.is_group and f.dst != MAC_CONTROL_ADDRESS:
                self.violation("PAUSE_DA", f"{who}: {f.kind.upper()} frame to group address {f.dst.hex('-')}", item)

    def _check_gap(self, item: SequenceItem, who: str) -> None:
        """The gap before a packet and, on an XGMII transmit path, the Deficit Idle Count."""
        if item.ipg is None:
            return
        spec, tx = self.spec, item.direction == "tx"
        least = self.cfg.min_ipg_tx if tx else self.cfg.min_ipg_rx
        if least is None:
            least = spec.min_ipg_tx if tx else spec.min_ipg_rx
        if item.ipg < least:
            self.violation("IPG", f"{who}: gap of {item.ipg:g} octets, less than {least}", item)
        if tx and spec.is_xgmii:
            # Idles deleted raise the count, idles inserted lower it; it never goes below zero
            self.dic = max(0, self.dic + spec.ipg - int(item.ipg))
            if self.dic > spec.dic_max:
                if item.ipg >= least:
                    self.violation("DIC", f"{who}: gap of {item.ipg:g} octets takes the Deficit Idle Count to "
                                   f"{self.dic}, more than {spec.dic_max}", item)
                self.dic = spec.dic_max
            item.dic = self.dic

    def _check_pause(self, item: SequenceItem, who: str) -> None:
        """A data frame against the pause its sender was asked for; a PAUSE frame starts one."""
        d, f = item.direction, item.frame
        quantum = self.spec.pause_quantum_ps
        if f is not None:
            self._sources[d].add(f.src)
        if f is None or not f.is_mac_control:
            latency = self.spec.pause_latency if self.cfg.pause_latency is None else self.cfg.pause_latency
            # The pause in force when the frame started: a later PAUSE frame replaces an earlier one
            # and a frame inside the reaction time of the latest is still held by the one before
            # A PAUSE that refreshes one already in force keeps that one's deadline (p[3])
            asked = [p for p in self._pauses[d] if p[0] <= item.time_ps]
            if asked:
                received, until, quanta, deadline = asked[-1]
                if deadline < item.time_ps < until:
                    late = (item.time_ps - received) / quantum
                    self.violation("PAUSE_RESPONSE", f"{who}: started {late:.1f} pause_quanta after a PAUSE that "
                                   f"runs {quanta} (allowed within {latency})", item)
                # Frames come in order: nothing older than the pause in force is needed again
                del self._pauses[d][:len(asked) - 1]
        elif (f.is_pause and item.fcs_ok and not item.errors and len(item.octets) == self.spec.min_frame
              and (f.dst == MAC_CONTROL_ADDRESS or f.dst in self._sources[other(d)]
                   or (self.cfg.peer_address is not None and f.dst == mac(self.cfg.peer_address)))):
            # Addressed to the station at the other end: the reserved group address, its
            # address (cfg.peer_address) or an address it has sent from (31B.3.3)
            self.pause[other(d)].pause(f.pause_time, item.end_ps)
            latency = self.spec.pause_latency if self.cfg.pause_latency is None else self.cfg.pause_latency
            deadline = item.end_ps + latency * quantum
            log = self._pauses[other(d)]
            if log and log[-1][2] and log[-1][0] <= item.end_ps < log[-1][1]:
                deadline = log[-1][3]  # a pause is already asked for: no new reaction time
            log.append([item.end_ps, item.end_ps + f.pause_time * quantum, f.pause_time, deadline])
        # A PAUSE received during this frame, data or MAC Control, takes effect when the frame has
        # ended (Figures 31B-1 and 31B-2)
        log = self._pauses[d]
        for p in log:
            if item.time_ps < p[0] < item.end_ps:
                p[1] = item.end_ps + p[2] * quantum
        for before, p in zip(log, log[1:], strict=False):
            if before[2] and before[0] <= p[0] < before[1]:
                p[3] = min(p[3], before[3])  # the earlier pause was still in force: its deadline stands

    # ------------------------------------------------------------------ events
    def event(self, ev: BusEvent) -> None:
        """Check one inter-frame event from the monitor.

        :param ev: The event."""
        d, k, v = ev.direction, ev.kind, ev.value
        if k == "error_outside_frame" and d == "tx":
            self._judge_tx(ev, "Error control characters")
        if k in _EVENT_RULES:
            what = {"reserved": f"reserved code {v:#04x}" if isinstance(v, int) else "reserved code",
                    "data_outside_frame": f"data octet {v:#04x} between frames" if isinstance(v, int) else "data",
                    "sequence_lane": f"Sequence in lane {v}", "lpi_partial": f"LPI in lane {v} but not in the "
                    f"whole column", "terminate_outside_frame": f"Terminate in lane {v} outside a frame",
                    "unknown": "X or Z between frames"}[k]
            self.violation(_EVENT_RULES[k], f"{d}: {what}")
        elif k in ("lpi", "lpi_end"):
            self._lpi[d] = k == "lpi"
            if k == "lpi" and not self.spec.lpi:
                self.violation("LPI", f"{d}: low power idle signalled, and the {self.spec.name} has none")
            elif k == "lpi" and not self.cfg.eee:
                self.violation("LPI", f"{d}: low power idle signalled, and cfg.eee is off")
            if d == "tx":
                self._judge_tx(ev)
        elif k in ("carrier_extend", "carrier_extend_error") and not v:
            self.violation("CARRIER_EXTEND", f"{d}: {k.replace('_', ' ')} that does not follow a frame")
        elif k == "sequence":
            self._seq[d] = v
            if v not in FAULT_NAMES:
                self.violation("SEQUENCE_RESERVED", f"{d}: Sequence ordered set {v:#08x}")
            elif d == "tx" and v != REMOTE_FAULT:
                self.violation("RS_FAULT_TX", f"tx: {FAULT_NAMES[v]} fault ordered set on the transmit path")
            if d == "tx":
                if self.spec.is_xgmii and self.cfg.check_link_fault:
                    cocotb.start_soon(self._judge_later(ev.time_ps))
                if self.link_fault["rx"] != OK:
                    self._judge_tx(ev)
        elif k == "sequence_end":
            self._seq[d] = None
            if d == "tx":
                self._judge_tx(ev)
        elif k == "link_fault":
            self.link_fault[d] = v
            self.info(f"{d} link fault status: {v}")
            if d == "rx":
                if self._faults and self._faults[-1][1] is None:
                    self._faults[-1][1] = ev.time_ps
                if v != OK:
                    self._faults.append([ev.time_ps, None, v])
                del self._faults[:-4096]
            if d == "rx" and self.spec.is_xgmii and self.cfg.check_link_fault:
                self._fault_since = ev.time_ps
                cocotb.start_soon(self._fault_response(v, ev.time_ps))

    async def _fault_response(self, status: str, since: int) -> None:
        """After the latency allowed, the transmit path must show the response to ``status``."""
        await Timer(self.cfg.link_fault_latency * self._column_ps + 1, "ps")
        if self.link_fault["rx"] != status or self._fault_since != since:
            return  # the status moved on
        self._judge_fault_response()

    async def _judge_later(self, began: int) -> None:
        """Sequence ordered sets that began on the transmit path belong to a fault on the
        receive path: one in force then, one reported in the same instant (so this waits two
        columns) or one that ended no longer ago than the time allowed to respond (46.3.4.3 a)."""
        await Timer(2 * self._column_ps, "ps")
        allowed = self.cfg.link_fault_latency * self._column_ps
        for since, until, _ in self._faults:
            if since - 2 * self._column_ps <= began and (until is None or began <= until + allowed):
                return
        self.violation("LINK_FAULT_RESPONSE", "tx: Sequence ordered sets sent while the receive path reports no fault")

    def _judge_tx(self, ev: BusEvent, other: str | None = None) -> None:
        """Judge the transmit path after a change on it, a column on: a response can change in the
        same instant the receive path reports its new status, and that status's own timer judges it."""
        if self.spec.is_xgmii and self.cfg.check_link_fault:
            # what the path carries now is kept: it may change again before the column has passed
            cocotb.start_soon(self._judge_tx_later(ev.time_ps, other, (self._seq["tx"], self._lpi["tx"])))

    async def _judge_tx_later(self, at: int, other: str | None, state: tuple) -> None:
        await Timer(self._column_ps, "ps")
        if self._fault_since < at:
            self._judge_fault_response(other, state)

    def _judge_fault_response(self, other: str | None = None, state: tuple | None = None) -> None:
        """What the transmit path sends against the link fault status of the receive path:
        judged once the latency has passed and again whenever the transmit path changes, and
        reported once for each fault.

        :param other: Something else seen on the transmit path, named for the report.
        :param state: The Sequence value and low power idle state to judge, if not the present ones."""
        status = self.link_fault["rx"]
        if (not self.spec.is_xgmii or not self.cfg.check_link_fault
                or self._fault_flagged == self._fault_since
                or now_ps() <= self._fault_since + self.cfg.link_fault_latency * self._column_ps):
            return
        sending, lpi = state or (self._seq["tx"], self._lpi["tx"])
        if status == OK:
            if sending is not None:  # with no fault the transmit path carries frames and Idle (46.3.4.3 a)
                self._fault_flagged = self._fault_since
                self.violation("LINK_FAULT_RESPONSE", "tx: Sequence ordered sets sent while the receive path "
                               f"reports no fault ({self.cfg.link_fault_latency} columns allowed to respond)")
        elif status == "local" and sending != REMOTE_FAULT:
            self._fault_flagged = self._fault_since
            self.violation("LINK_FAULT_RESPONSE", "tx: Remote Fault ordered sets not sent while the receive path "
                           f"reports Local Fault ({self.cfg.link_fault_latency} columns allowed to respond)")
        elif other is not None or (status != "local" and (sending is not None or lpi)):
            self._fault_flagged = self._fault_since
            what = other or ("Sequence ordered sets" if sending is not None else "low power idle")
            self.violation("LINK_FAULT_RESPONSE", f"tx: {what} sent while the receive path reports "
                           f"{status} ({self.cfg.link_fault_latency} columns allowed to respond)")

    # ------------------------------------------------------------------ clocks
    async def _clock(self, name: str) -> None:
        """Measure one clock and report a period outside the tolerance, once per period seen."""
        clk = getattr(self.i_f, name)
        nominal = self.spec.period_ps
        slack = nominal * self.cfg.clock_tolerance_ppm / 1e6 + 1  # 1 ps: the simulation's resolution
        await RisingEdge(clk)
        last = self._edges[name] = now_ps()
        reported = None
        long = 0
        # A PHY may stretch a period of a receive clock when it changes source (22.2.2.2, 35.2.2.2)
        # and a clock may stop during low power idle (22.2.2.1, 35.2.2.1, 46.3.1.5)
        stretch = name == "rx_clk" and not self.spec.is_xgmii
        while True:
            await RisingEdge(clk)
            t = now_ps()
            period, last = t - last, t
            self._edges[name] = t
            if self.cfg.eee and period > 2 * nominal:
                continue  # the clock was stopped
            self._periods[name] = period
            long = long + 1 if period > nominal + slack else 0
            if stretch and long == 1:
                continue  # one long period is a stretch; a second one is a slow clock
            if abs(period - nominal) > slack and period != reported:
                reported = period
                self.violation("CLOCK", f"{name} period {period} ps; {self.spec} needs {nominal} ps "
                               f"+/- {self.cfg.clock_tolerance_ppm} ppm")

    async def _pump(self) -> None:
        while True:
            seen = await self.item_port.blocking_pop()
            if isinstance(seen, BusEvent):
                self.event(seen)
            elif self.spec.is_xgmii and seen.direction == "tx" and seen.aborted is not None:
                cocotb.start_soon(self._check_later(seen))
            else:
                self.check(seen)

    async def _check_later(self, item: SequenceItem) -> None:
        """Check a transmit frame that did not end with Terminate two columns on, so that a link
        fault reported in the same instant or just after is known: it may be why the frame was cut short."""
        await Timer(2 * self._column_ps, "ps")
        self.check(item)

    async def run_phase(self) -> None:
        """Check packets and events as the monitor reports them, and watch the clocks."""
        if self.cfg.check_clock:
            for name in (self.spec.tx_clock, "rx_clk"):
                cocotb.start_soon(self._clock(name))
        await self._pump()

    async def report_phase(self) -> None:
        """Report the totals.

        :raises AssertionError: If the error count differs from ``cfg.expected_errors``."""
        if self.cfg.check_clock and not self.cfg.eee:
            for name in (self.spec.tx_clock, "rx_clk"):
                if name not in self._edges:
                    self.violation("CLOCK", f"{name} never ran")
                elif now_ps() - self._edges[name] > 2 * self.spec.period_ps:
                    self.violation("CLOCK", f"{name} stopped at {self._edges[name]} ps")
        rules = ", ".join(f"{k} x{v}" for k, v in sorted(self.counts.items())) or "none"
        self.info(f"{self.checked['tx']} tx and {self.checked['rx']} rx packets checked, {self.errors} errors "
                  f"(rules broken: {rules})")
        if self.errors != self.cfg.expected_errors:
            raise AssertionError(f"{self.get_full_name()}: {self.errors} protocol errors, "
                                 f"{self.cfg.expected_errors} expected")


__all__ = ["Checker", "RULES"]
