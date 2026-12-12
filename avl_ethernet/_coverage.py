# Copyright 2026 Apheleia
#
# Description:
# Apheleia Verification Library Ethernet functional coverage.
#
# Fed by the checker (each packet once checked, so with the rules it broke) and by the
# monitor's events, so it measures what crossed the interface whichever side the DUT is on.
# The covergroups are named <agent>_<group>: frames (per direction), gap, errors and link.

"""Collect functional coverage from observed Ethernet traffic.

``Coverage`` groups frame, gap, error and link observations into AVL covergroups,
one set per direction where it matters."""

from __future__ import annotations

import avl

from ._checker import RULES
from ._codec import FAULT_NAMES
from ._interface import DIRECTIONS
from ._item import BusEvent, SequenceItem
from ._spec import Spec

SIZES = (("64 (minimum)", range(64, 65)), ("65-127", range(65, 128)), ("128-255", range(128, 256)),
         ("256-511", range(256, 512)), ("512-1023", range(512, 1024)), ("1024-1517", range(1024, 1518)),
         ("1518 (basic maximum)", range(1518, 1519)), ("1519-1522 (Q-tagged)", range(1519, 1523)),
         ("1523-2000 (envelope)", range(1523, 2001)))
"""Frame size bins in octets."""
KINDS = ("type", "length", "tagged", "double_tagged", "pause", "pfc", "mac_control")
"""Frame kinds (:attr:`Frame.kind <avl_ethernet._frame.Frame.kind>`)."""
EVENTS = ("lpi", "false_carrier", "carrier_extend", "carrier_extend_error", "sequence", "link_fault")
"""Inter-frame events covered."""


_XGMII_RULES = ("START_LANE", "DIC", "CONTROL_IN_FRAME", "DATA_OUTSIDE_FRAME", "TERMINATE", "SEQUENCE_LANE",
                "SEQUENCE_RESERVED", "LPI_LANES", "RS_FAULT_TX", "LINK_FAULT_RESPONSE")
"""Rules that only an XGMII can break."""


def _is(value):
    """A coverbin condition matching one value."""
    return lambda x: x == value


class Coverage(avl.Component):
    """Functional coverage of the interface.

    * ``<agent>_frames_tx`` / ``_frames_rx``: ``size``, ``kind`` (type, length, tagged,
      PAUSE, PFC ...), ``destination`` (individual, group, broadcast), ``size_x_kind``
    * ``<agent>_gap_tx`` / ``_gap_rx``: ``ipg`` (the gap before each packet), ``preamble``
      (its length) and, on an XGMII, ``start_lane``, ``terminate_lane`` and on the transmit
      path ``dic`` (the Deficit Idle Count)
    * ``<agent>_errors``: ``rule``, every checker rule seen broken (the bins a negative
      test fills)
    * ``<agent>_link``: ``event`` per direction (low power idle, false carrier, carrier
      extension, Sequence ordered sets), ``fault`` (link fault status reached) and
      ``pause`` (PAUSE with a time, PAUSE of zero)"""

    def __init__(self, name: str, parent: avl.Component) -> None:
        """Initialize the covergroups.

        :param name: Name of the coverage component.
        :param parent: Parent component (the agent)."""
        super().__init__(name, parent)
        path = self.get_full_name()
        self.spec: Spec = avl.Factory.get_variable(f"{path}.spec", None)
        self.item_port = avl.List()
        self.event_port = avl.List()
        self._v: dict = {}
        self._groups: list[avl.Covergroup] = []
        prefix = self.get_parent().get_full_name().replace(".", "_") + "_"
        spec = self.spec
        self.cg_frames, self.cg_gap = {}, {}
        for d in DIRECTIONS:
            cg = self.cg_frames[d] = self._group(f"{prefix}frames_{d}")
            size = cg.add_coverpoint("size", lambda: self._v.get("size"))
            for label, rng in SIZES:
                size.add_bin(label, rng)
            kind = cg.add_coverpoint("kind", lambda: self._v.get("kind"))
            for k in KINDS:
                kind.add_bin(k, _is(k))
            dst = cg.add_coverpoint("destination", lambda: self._v.get("dst"))
            for k in ("individual", "group", "broadcast"):
                dst.add_bin(k, _is(k))
            # The cross, without the combinations no legal frame has: a MAC Control frame is
            # 64 octets (31.4.1) and a length is at most 1500 (3.2.6)
            cross = cg.add_coverpoint("size_x_kind", lambda: (self._v.get("size"), self._v.get("kind")))
            for n, (label, rng) in enumerate(SIZES):
                for k in KINDS:
                    if (k in ("pause", "pfc", "mac_control") and n != 0) or (k == "length" and rng[0] > 1518):
                        continue
                    cross.add_bin(f"{label} x {k}", lambda v, rng=rng, k=k: v[0] is not None and v[0] in rng and v[1] == k)

            cg = self.cg_gap[d] = self._group(f"{prefix}gap_{d}")
            ipg = cg.add_coverpoint("ipg", lambda: self._v.get("ipg"))
            low = spec.min_ipg_tx if d == "tx" else spec.min_ipg_rx
            if low < 12:
                ipg.add_bin(f"{low}-11 (shortened)", range(low, 12))
            ipg.add_bin("12 (minimum sent)", range(12, 13))
            ipg.add_bin("13-15", range(13, 16))
            ipg.add_bin("16-63", range(16, 64))
            ipg.add_bin("64 or more", lambda x: x is not None and x >= 64)
            pre = cg.add_coverpoint("preamble", lambda: self._v.get("preamble"))
            pre.add_bin("7 octets", _is(7))
            if d == "rx" and not spec.is_xgmii:
                pre.add_bin("1-6 octets", range(1, 7))
                pre.add_bin("none", _is(0))
            if spec.is_xgmii:
                cp = cg.add_coverpoint("start_lane", lambda: self._v.get("start_lane"))
                for lane in spec.start_lanes:
                    cp.add_bin(f"lane {lane}", _is(lane))
                cp = cg.add_coverpoint("terminate_lane", lambda: self._v.get("term_lane"))
                for lane in range(spec.lanes):
                    cp.add_bin(f"lane {lane}", _is(lane))
                if d == "tx":
                    cp = cg.add_coverpoint("dic", lambda: self._v.get("dic"))
                    for n in range(spec.dic_max + 1):
                        cp.add_bin(str(n), _is(n))

        self.cg_errors = self._group(f"{prefix}errors")
        cp = self.cg_errors.add_coverpoint("rule", lambda: self._v.get("rule"))
        for rule in RULES:
            if rule in _XGMII_RULES and not spec.is_xgmii:
                continue
            if (rule == "ALIGNMENT" and spec.bits != 4) or (rule == "CARRIER_EXTEND" and (spec.is_xgmii or spec.bits != 8)):
                continue
            cp.add_bin(rule, _is(rule))

        self.cg_link = self._group(f"{prefix}link")
        for d in DIRECTIONS:
            cp = self.cg_link.add_coverpoint(f"event_{d}", lambda d=d: self._v.get(f"event_{d}"))
            for k in EVENTS:
                if k == "lpi" and not spec.lpi:
                    continue  # the 800GMII has no low power idle
                if spec.is_xgmii == (k in ("sequence", "link_fault")) or k == "lpi":
                    if not (spec.bits == 4 and k.startswith("carrier")) and not (d == "tx" and k == "false_carrier"):
                        cp.add_bin(k, _is(k))
        if spec.is_xgmii:
            cp = self.cg_link.add_coverpoint("fault", lambda: self._v.get("fault"))
            for k in ("ok", *FAULT_NAMES.values()):
                cp.add_bin(k, _is(k))
        cp = self.cg_link.add_coverpoint("pause", lambda: self._v.get("pause"))
        cp.add_bin("PAUSE with a time", _is("pause"))
        cp.add_bin("PAUSE of zero", _is("resume"))

    def _group(self, name: str) -> avl.Covergroup:
        cg = avl.Covergroup(name, self)
        self._groups.append(cg)
        return cg

    def _sample(self, cg: avl.Covergroup, **values) -> None:
        self._v = values
        cg.sample()
        self._v = {}

    def packet(self, item: SequenceItem) -> None:
        """Sample one checked packet.

        :param item: The packet, with the checker's annotations."""
        d, f = item.direction, item.frame
        if f is not None and item.sfd_ok:
            dst = "broadcast" if f.is_broadcast else "group" if f.is_group else "individual"
            self._sample(self.cg_frames[d], size=len(item.octets), kind=f.kind, dst=dst)
            if f.is_pause:
                self._sample(self.cg_link, pause="pause" if f.pause_time else "resume")
        self._sample(self.cg_gap[d], ipg=None if item.ipg is None else int(item.ipg), preamble=item.preamble,
                     start_lane=item.start_lane, term_lane=item.term_lane, dic=item.dic)
        for rule in item.violations:
            self._sample(self.cg_errors, rule=rule)

    def event(self, ev: BusEvent) -> None:
        """Sample one inter-frame event.

        :param ev: The event."""
        self._sample(self.cg_link, **{f"event_{ev.direction}": ev.kind},
                     fault=ev.value if ev.kind == "link_fault" else None)

    def violation(self, v: tuple) -> None:
        """Sample a violation that belongs to no packet (the checker's ``violation_export``)."""
        rule, _, item = v
        if item is None:
            self._sample(self.cg_errors, rule=rule)

    async def _pump(self, port, fn) -> None:
        while True:
            fn(await port.blocking_pop())

    async def run_phase(self) -> None:
        """Sample packets, events and violations as they arrive."""
        import cocotb
        self.violation_port = getattr(self, "violation_port", avl.List())
        cocotb.start_soon(self._pump(self.event_port, self.event))
        cocotb.start_soon(self._pump(self.violation_port, self.violation))
        await self._pump(self.item_port, self.packet)

    async def report_phase(self) -> None:
        """Log each covergroup's covered-bin percentage; avl writes coverage.json at exit."""
        for cg in self._groups:
            total, covered = cg.get_bins()
            self.info(f"coverage {cg.get_name()}: {cg.get_coverage():.1f}% ({covered}/{total} bins)")


__all__ = ["Coverage", "SIZES", "KINDS"]
