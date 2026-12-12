.. _configuration:

Configuration
=============

The agent is configured through the AVL factory before the environment is built. The
interface handle is the only required setting:

.. code-block:: python

    avl.Factory.set_variable("*.agent.hdl", dut.gmii_if)

Everything else is a field of :any:`AgentCfg <avl_ethernet._agent_cfg.AgentCfg>`, set as ``<agent>.cfg.<field>``:

.. code-block:: python

    avl.Factory.set_variable("*.agent.cfg.has_phy", True)
    avl.Factory.set_variable("*.agent.cfg.speed", 2500)

The interface type is not configured. The agent recognises ``mii_if``, ``gmii_if`` and
``xgmii_if`` from their signals and reads the lane count of an ``xgmii_if`` from its
``LANES`` parameter.

Roles
-----

==================  ========  ==============================================================
Field               Default   Description
==================  ========  ==============================================================
``has_mac``         False     The agent is the MAC: it drives the transmit path of a PHY
``has_phy``         False     The agent is the PHY: it drives the receive path of a MAC
``has_monitor``     True      Passive monitor of both directions
``has_checker``     True      Protocol checker
``has_scoreboard``  True      Frame scoreboard
``has_coverage``    False     Functional coverage, written to ``coverage.json``
``has_trace``       False     CSV trace and text log of every packet and event
==================  ========  ==============================================================

With both ``has_mac`` and ``has_phy`` the agent drives both ends of an interface with no
design on it, which is how the loopback examples run.

Link
----

==================  ===================  ====================================================
Field               Default              Description
==================  ===================  ====================================================
``speed``           by interface         MAC data rate in Mb/s (see the table below)
``ddr``             False                XGMII: a transfer on each clock edge
``clocks``          ``"auto"``           Clocks the drivers generate: ``"auto"`` (those their
                                         side sources), ``"all"`` or ``"none"``
``ipg``             12                   Gap the drivers leave before a packet, in octets
``dic``             True                 XGMII drivers keep a Deficit Idle Count
``address``         02-00-00-00-00-01    The agent's own MAC address
``peer_address``    None                 The design's MAC address, for PAUSE frames sent to
                                         it rather than to the group address
==================  ===================  ====================================================

===========================  ==========================================  ============
Interface                    Speeds (Mb/s)                               Default
===========================  ==========================================  ============
``mii_if``                   10, 100                                     100
``gmii_if``                  1000                                        1000
``xgmii_if #(.LANES(4))``    2500, 5000, 10000, 25000                    10000
``xgmii_if #(.LANES(8))``    2500, 5000, 10000, 25000, 40000, 50000,     100000
                             100000, 200000, 400000, 800000
===========================  ==========================================  ============

Flow Control and Link State
---------------------------

==================  ========  ==============================================================
Field               Default   Description
==================  ========  ==============================================================
``pause_rx``        True      Drivers obey the PAUSE frames sent to them
``link_fault``      True      XGMII MAC driver answers link faults as a Reconciliation
                              Sublayer does
``phy_loopback``    False     PHY driver returns every transmit packet on the receive path
``eee``             False     The link supports Energy-Efficient Ethernet: low power idle is
                              expected and not reported. Refused at 800 Gb/s
==================  ========  ==============================================================

Checking
--------

=======================  ===============  ====================================================
Field                    Default          Description
=======================  ===============  ====================================================
``max_frame_size``       2000             Largest frame the checker accepts, in octets
``min_ipg_tx``           by interface     Smallest gap on the transmit path: 12 octets, less
                                          what the Deficit Idle Count may remove
``min_ipg_rx``           by speed         Smallest gap on the receive path
``check_frames``         True             Size, FCS, length field, MAC Control format
``check_ipg``            True             Gap and Deficit Idle Count
``check_pause``          True             PAUSE frames are obeyed
``check_link_fault``     True             XGMII: response to link faults
``check_clock``          True             Clock periods against the speed
``clock_tolerance_ppm``  100              Clock frequency tolerance
``pause_latency``        by speed         pause_quanta within which a frame may still start
                                          after a PAUSE
``link_fault_latency``   32               Columns the transmit path has to react to a change
                                          of link fault status
``expected_errors``      0                Checker errors a negative test expects
=======================  ===============  ====================================================

Component Settings
------------------

A few settings belong to one component and are set on its own path:

.. code-block:: python

    avl.Factory.set_variable("*.agent.scoreboard.loopback", "tx")
    avl.Factory.set_variable("*.agent.scoreboard.min_compares", 40)
    avl.Factory.set_variable("*.agent.checker.ignore", ["PAUSE_RESPONSE"])
    avl.Factory.set_variable("*.agent.trace.pcap", "frames.pcap")
    avl.Factory.set_variable("*.mac_seq.n_items", 40)

They are described with each component: :ref:`sequences`, :ref:`checker`, :ref:`scoreboard`
and :ref:`trace`.
