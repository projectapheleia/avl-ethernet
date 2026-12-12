# Copyright 2026 Apheleia
#
# Description:
# Apheleia Verification Library Ethernet Agent Configuration

"""Configure the roles, speed and checking of an Ethernet agent.

``AgentCfg`` reads factory settings for component selection, speed, inter-packet gap,
flow control and checking. The interface type and its width come from the HDL
interface."""

import avl


class AgentCfg(avl.Object):
    """Hold factory-configured component roles, link settings and checking controls.

    Configure ``<agent>.cfg.<attribute>`` before constructing the agent. By default the
    monitor, checker and scoreboard are enabled and both active drivers are off."""

    def __init__(self, name: str, parent: avl.Component) -> None:
        """Initialize the avl-ethernet Agent Configuration.

        Every attribute is a Factory variable under ``<agent>.cfg.<attribute>``.

        :param name: Name of the configuration instance.
        :param parent: Parent component."""
        super().__init__(name, parent)

        def var(attr, default):
            """Read a setting below this configuration's factory path, using its default if unset."""
            return avl.Factory.get_variable(f"{self.get_full_name()}.{attr}", default)

        # Roles
        self.has_mac = var("has_mac", False)
        """UVC acts as the MAC and Reconciliation Sublayer: it drives the transmit path of a
        PHY (DUT or the UVC PHY)."""
        self.has_phy = var("has_phy", False)
        """UVC acts as the PHY: it drives the receive path of a MAC (DUT or the UVC MAC)."""
        self.has_monitor = var("has_monitor", True)
        """Passive monitor decoding both directions."""
        self.has_checker = var("has_checker", True)
        """Protocol checker (needs the monitor)."""
        self.has_scoreboard = var("has_scoreboard", True)
        """Frame scoreboard (needs the monitor)."""
        self.has_coverage = var("has_coverage", False)
        """Functional coverage of both directions (needs the monitor); written to
        coverage.json at the end of the run."""
        self.has_trace = var("has_trace", False)
        """CSV trace and text log of every packet and event (needs the monitor)."""

        # Link
        self.speed = var("speed", None)
        """MAC data rate in Mb/s. Default: 100 on an MII, 1000 on a GMII, 10000 on a four-lane
        and 100000 on an eight-lane ``xgmii_if``."""
        self.ddr = var("ddr", False)
        """XGMII: one transfer on each clock edge, as Clause 46 defines the interface
        (46.3.1.1), with the clock at half the transfer rate. Default: one transfer per clock
        period, on the rising edge, as most designs build it."""
        self.clocks = var("clocks", "auto")
        """Clocks the drivers generate: ``"auto"``, each driver the clocks its side sources
        (the MAC the GMII and XGMII transmit clock; the PHY the receive clock and both MII
        clocks); ``"all"``, also the other side's when the UVC does not play it, for a DUT that
        takes its clock from the testbench; ``"none"``, the testbench or the DUT drives them."""
        self.ipg = var("ipg", 12)
        """Inter-packet gap the drivers leave before a packet, in octets (interPacketGap is 96
        bit times, Table 4-2). An item's ``ipg`` overrides it."""
        self.dic = var("dic", True)
        """XGMII drivers align Start with the Deficit Idle Count: idles are deleted as well as
        inserted, keeping the average gap (46.3.1.4 method 2). False: idles are only inserted
        (method 1)."""
        self.address = var("address", "02-00-00-00-00-01")
        """The UVC MAC's own address: the default source address of the frames its sequences
        build, and an address at which it accepts PAUSE frames."""

        self.peer_address = var("peer_address", None)
        """The MAC address of the design under test, when it has one: a PAUSE frame sent to
        it is one the design must obey (31B.3.3). Without it the checker takes the source
        addresses the design has sent from."""

        # Flow control and link state
        self.pause_rx = var("pause_rx", True)
        """Drivers obey PAUSE frames: a driver that sees one on the other direction holds its
        data frames back for pause_time (Annex 31B). MAC Control frames still go out."""
        self.link_fault = var("link_fault", True)
        """XGMII MAC driver follows link fault signaling (46.3.4): Remote Fault ordered sets
        while Local Fault is received, Idle while Remote Fault or Link Interruption is, and no
        frames in either case."""
        self.phy_loopback = var("phy_loopback", False)
        """PHY driver sends every packet it sees on the transmit path back on the receive
        path, as a PHY in loopback does (22.2.4.1.2)."""
        self.eee = var("eee", False)
        """The link supports Energy-Efficient Ethernet: low power idle on the interface is
        expected rather than reported (Clause 78). Not at 800 Gb/s: the 800GMII has no low power
        idle (170.3)."""

        # Checking
        self.max_frame_size = var("max_frame_size", 2000)
        """Largest frame the checker accepts, in octets: 2000 (envelope frames, the default),
        1522 (Q-tagged) or 1518 (basic frames) (3.2.7, Table 4-2)."""
        self.min_ipg_tx = var("min_ipg_tx", None)
        """Smallest inter-packet gap on the transmit path in octets. Default: 12, less the
        idles the Deficit Idle Count allows an XGMII to delete."""
        self.min_ipg_rx = var("min_ipg_rx", None)
        """Smallest inter-packet gap on the receive path in octets. Default: what a receiving
        MAC must accept at the speed (Table 4-2 NOTEs)."""
        self.check_frames = var("check_frames", True)
        """Check each frame: size, FCS, length field, MAC Control format."""
        self.check_ipg = var("check_ipg", True)
        """Check the inter-packet gap and the Deficit Idle Count."""
        self.check_pause = var("check_pause", True)
        """Check that no data frame starts while a PAUSE holds its sender (31B.3.7)."""
        self.check_link_fault = var("check_link_fault", True)
        """XGMII: check the transmit path's response to faults on the receive path (46.3.4)."""
        self.check_clock = var("check_clock", True)
        """Check the period of both clocks against the speed."""
        self.clock_tolerance_ppm = var("clock_tolerance_ppm", 100)
        """Clock frequency tolerance in ppm (22.2.2.1, 46.3.1.1)."""
        self.pause_latency = var("pause_latency", None)
        """pause_quanta after a PAUSE frame within which a frame may still start. Default: the
        standard's value for the speed (31B.3.7)."""
        self.link_fault_latency = var("link_fault_latency", 32)
        """XGMII: columns the transmit path has to react to a link fault status change before
        the checker judges it. The standard gives no figure."""
        self.expected_errors = var("expected_errors", 0)
        """Number of checker errors a negative test expects; the test fails if the count differs."""


__all__ = ["AgentCfg"]
