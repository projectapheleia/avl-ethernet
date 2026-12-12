# Copyright 2026 Apheleia
#
# Description:
# Apheleia Verification Library Ethernet Agent

"""Assemble an AVL verification agent for one media independent interface.

``Agent`` builds the MAC, PHY and passive components selected by ``AgentCfg`` and
connects their transaction streams. It shares the interface and the speed
specification across those components."""

import avl
import cocotb
from cocotb.handle import HierarchyObject
from cocotb.triggers import NextTimeStep, Timer

from ._agent_cfg import AgentCfg
from ._checker import Checker
from ._coverage import Coverage
from ._driver import MacDriver, PhyDriver
from ._interface import Interface
from ._monitor import Monitor
from ._scoreboard import Scoreboard
from ._sequence import MacSequence, PhySequence
from ._spec import Spec
from ._trace import Trace


class Agent(avl.Agent):
    """Build and connect the components for one MII, GMII or XGMII link.

    Component roles come from ``cfg``; passive analysis requires the monitor."""

    def __init__(self, name: str, parent: avl.Component) -> None:
        """Initialize the avl-ethernet Agent.

        One agent serves one ``mii_if``, ``gmii_if`` or ``xgmii_if``. Factory variables:
        ``<agent>.hdl`` (the interface handle, required) and ``<agent>.cfg.*`` (see AgentCfg).

        :param name: Name of the agent instance.
        :param parent: Parent component."""
        super().__init__(name, parent)
        path = self.get_full_name()

        self.cfg = avl.Factory.get_variable(f"{path}.cfg", AgentCfg("cfg", self))
        avl.Factory.set_variable(f"{path}.*.cfg", self.cfg)

        self._bind_(avl.Factory.get_variable(f"{path}.hdl", None))

        cfg = self.cfg
        self.spec = Spec(self.i_f.kind, self.i_f.LANES, cfg.speed, cfg.ddr)
        cfg.speed = self.spec.speed
        if cfg.clocks not in ("auto", "none", "all"):
            raise ValueError(f"cfg.clocks is '{cfg.clocks}': it is 'auto', 'none' or 'all'")
        if cfg.eee and not self.spec.lpi:
            raise ValueError(f"cfg.eee is on, and the {self.spec.name} has no low power idle")
        if cfg.ddr and not self.spec.is_xgmii:
            raise ValueError(f"cfg.ddr is for the XGMII family, not {self.spec.name}")
        if cfg.phy_loopback and not (cfg.has_phy and cfg.has_monitor):
            raise ValueError("cfg.phy_loopback needs the PHY driver and the monitor (cfg.has_phy, cfg.has_monitor)")
        avl.Factory.set_variable(f"{path}.*.spec", self.spec)
        self.info(f"{self.spec}")

        if cfg.has_mac:
            self.mac_sqr = avl.Sequencer("mac_sqr", self)
            self.mac = MacDriver("mac", self)
            self._sequence_vars("mac_sqr", self.mac)
            self.mac_seq = MacSequence("mac_seq", self.mac_sqr)
            self.mac_sqr.seq_item_export.connect(self.mac.seq_item_port)

        if cfg.has_phy:
            self.phy_sqr = avl.Sequencer("phy_sqr", self)
            self.phy = PhyDriver("phy", self)
            self._sequence_vars("phy_sqr", self.phy)
            self.phy_seq = PhySequence("phy_seq", self.phy_sqr)
            self.phy_sqr.seq_item_export.connect(self.phy.seq_item_port)

        passive = [n for n in ("checker", "scoreboard", "coverage", "trace") if getattr(cfg, f"has_{n}")]
        if not cfg.has_monitor:
            explicit = [n for n in ("coverage", "trace") if n in passive]
            if explicit:
                self.warning(f"cfg.has_{' and cfg.has_'.join(explicit)} need cfg.has_monitor; not built")
            if cfg.has_mac or cfg.has_phy:
                self.warning("no monitor (cfg.has_monitor): the drivers do not act on PAUSE frames or link faults")
            return
        self.monitor = Monitor("monitor", self)
        for drv in (getattr(self, "mac", None), getattr(self, "phy", None)):
            if drv is not None:
                self.monitor.item_export.connect(drv.frame_port)
                self.monitor.event_export.connect(drv.event_port)
        if cfg.has_checker:
            self.checker = Checker("checker", self)
            self.monitor.item_export.connect(self.checker.item_port)
            self.monitor.event_export.connect(self.checker.event_port)
        if cfg.has_scoreboard:
            self.scoreboard = Scoreboard("scoreboard", self)
            self.monitor.item_export.connect(self.scoreboard.item_port)
        if cfg.has_coverage:
            self.coverage = Coverage("coverage", self)
            self.coverage.violation_port = avl.List()
            self.monitor.event_export.connect(self.coverage.event_port)
            if cfg.has_checker:
                # after the checker, so each packet carries the rules it broke
                self.checker.checked_export.connect(self.coverage.item_port)
                self.checker.violation_export.connect(self.coverage.violation_port)
            else:
                self.monitor.item_export.connect(self.coverage.item_port)
        if cfg.has_trace:
            self.trace = Trace("trace", self)
            self.monitor.item_export.connect(self.trace.item_port)
            self.monitor.event_export.connect(self.trace.event_port)
            if cfg.has_checker:
                self.checker.violation_export.connect(self.trace.error_port)
            if cfg.has_scoreboard:
                self.scoreboard.check_export.connect(self.trace.check_port)

    def _sequence_vars(self, sqr: str, driver) -> None:
        """Give the sequences of one sequencer their driver, specification and configuration."""
        path = f"{self.get_full_name()}.{sqr}"
        avl.Factory.set_variable(f"{path}.*.driver", driver)
        avl.Factory.set_variable(f"{path}.*.spec", self.spec)
        avl.Factory.set_variable(f"{path}.*.cfg", self.cfg)

    def _bind_(self, hdl) -> None:
        """Bind the agent to an interface instance.

        :param hdl: The interface handle.
        :raises TypeError: If ``hdl`` is not a ``HierarchyObject``"""
        if not isinstance(hdl, HierarchyObject):
            raise TypeError(f"Expected HierarchyObject, got {type(hdl)}")
        self.i_f = Interface(hdl)
        avl.Factory.set_variable(f"{self.get_full_name()}.*.i_f", self.i_f)

    async def run_phase(self) -> None:
        """Run the sequences of the active sides to completion, then let the link drain."""
        seqs = [getattr(self, n) for n in ("mac_seq", "phy_seq") if hasattr(self, n)]
        if not seqs:
            return
        self.raise_objection()
        await NextTimeStep()
        tasks = [cocotb.start_soon(s.start()) for s in seqs]
        for t in tasks:
            await t
        # Run-off: every driver idle (loopback echoes included) and the last packet through the monitor
        drivers = [getattr(self, n) for n in ("mac", "phy") if hasattr(self, n)]
        monitor = getattr(self, "monitor", None)
        quiet = stuck = 0
        while quiet < 4:
            await Timer(16 * self.spec.transfer_ps, "ps")
            idle = all(d.idle() for d in drivers)
            busy = monitor is not None and any(monitor.active.values())
            quiet = quiet + 1 if idle and not busy else 0
            stuck = stuck + 1 if idle and busy else 0
            if stuck > 1024:  # longer than any frame: a packet that never ends
                self.warning("run-off ended with a packet still in progress: "
                             + ", ".join(d for d, a in monitor.active.items() if a))
                break
        self.drop_objection()


__all__ = ["Agent"]
