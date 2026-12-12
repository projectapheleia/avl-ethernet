Feature Status
==============

This page gives each feature's depth in four columns:

- **Driven**: the MAC and PHY drivers can produce it from a sequence.
- **Checked**: the monitor decodes it and the checker reports an interface that breaks its
  rules.
- **Example**: an example runs it, with the deliberate errors that show the checks work
  marked "neg".
- **Limits**: what is left out.

.. list-table::
   :header-rows: 1
   :widths: 22 10 10 26 32

   * - Feature
     - Driven
     - Checked
     - Example
     - Limits
   * - MAC frames: basic, Q-tagged and envelope frames, length or type, pad, FCS
     - Yes
     - Yes
     - all; neg ``gmii-errors``
     - The MAC client data is opaque: no protocol above the MAC is decoded
   * - MII, 10 and 100 Mb/s
     - Yes
     - Yes
     - ``mii-loopback``, ``mii-10mbps``, ``mii-dut-phy``
     - Full duplex only: CRS follows activity and COL stays low. No management interface
       (MDC / MDIO)
   * - GMII, 1000 Mb/s
     - Yes
     - Yes
     - ``gmii-loopback``, ``gmii-dut-mac``, neg ``gmii-errors``
     - Full duplex only. Carrier extension can be driven and its position is checked;
       half duplex, collisions and frame bursting are not modelled
   * - XGMII at 2.5, 5 and 10 Gb/s, 25GMII (32-bit or 64-bit)
     - Yes
     - Yes
     - ``xgmii-loopback``, ``xgmii-ddr-loopback``, ``25gmii-loopback``,
       ``xgmii-64bit-loopback``, ``xgmii-dut-mac``, neg ``xgmii-errors``
     - One transfer per clock by default, or one per edge (``cfg.ddr``). A digital
       interface: no setup, hold or electrical checks
   * - XLGMII, CGMII, 50GMII, 200GMII, 400GMII (64-bit)
     - Yes
     - Yes
     - ``cgmii-loopback``
     - As a 64-bit interface with Start in lane 0. No PCS below it (64B/66B, lane
       markers, FEC)
   * - 800GMII (64-bit, IEEE Std 802.3df-2024)
     - Yes
     - Yes
     - ``800gmii-loopback``
     - As the CGMII, without low power idle: ``cfg.eee`` is refused and LPI on the
       interface is reported. No 800GMII Extender (800GXS) or PCS below it
   * - Start alignment and the Deficit Idle Count
     - Yes
     - Yes
     - ``xgmii-loopback``, ``xgmii-dut-mac``; neg ``xgmii-errors``
     -
   * - Link fault signaling (Local Fault, Remote Fault, Link Interruption)
     - Yes
     - Yes
     - ``xgmii-dut-mac``; neg ``xgmii-errors``
     - The standard gives no response time: the checker uses ``cfg.link_fault_latency``
   * - PAUSE flow control (Annex 31B)
     - Yes
     - Yes
     - ``gmii-pause`` (and neg)
     - The latency allowed is the standard's figure for the speed, in whole pause_quanta
   * - Priority-based flow control (Annex 31D)
     - Frames
     - Format
     - ``gmii-errors`` (MAC Control format)
     - PFC frames are built and decoded; the drivers do not pause by priority
   * - Low power idle (Clause 78)
     - Yes
     - Presence
     - neg ``gmii-errors``, ``xgmii-errors``
     - LPI can be signalled and is reported; sleep, refresh and wake times are not checked
   * - Error injection: preamble, SFD, size, FCS, TX_ER / RX_ER / Error, gap, lanes
     - Yes
     - Yes
     - neg ``gmii-errors``, ``xgmii-errors``, ``gmii-dut-mac``, ``xgmii-dut-mac``,
       ``mii-dut-phy``
     -
   * - Clock frequency
     - Yes
     - Yes
     - all
     - Period against the speed and ``cfg.clock_tolerance_ppm``; no jitter or duty cycle
   * - Stimulus, expected frames and trace as pcap and pcapng files
     -
     -
     - ``gmii-capture``, ``xgmii-loopback``
     -
   * - Coverage, trace
     -
     -
     - ``xgmii-loopback``, ``gmii-errors``, ``xgmii-errors``
     -

Not Supported
-------------

- Half duplex operation: collisions, backoff, carrier extension semantics and bursting.
- The management interface (MDC / MDIO, Clauses 22 and 45) and auto-negotiation.
- The PCS, PMA and PMD sublayers: the agent stops at the media independent interface.
- Reduced and serial interfaces that IEEE Std 802.3 does not define (RMII, RGMII, SGMII).
- The examples have been run with Verilator and Icarus Verilog; other simulators have not
  been run. ``+define+AVL_ETHERNET_IF_AS_MODULE`` compiles the interfaces as modules for
  simulators that do not show an interface's signals to cocotb (the examples set it for
  Icarus).
