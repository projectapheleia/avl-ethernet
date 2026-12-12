.. _examples:

Examples
========

Every example is a directory under ``examples/ethernet`` with an ``rtl`` directory (the top
level and any DUT) and a ``cocotb/example.py`` test.

The waveforms on this page are taken from the examples, run with Verilator: each shows the
property the example is there to demonstrate. Long stretches of frame data are cut short
(the wavy breaks). They are generated from an example's ``dump.vcd`` with
``doc/tools/wavedrom_from_sim.py``; its header explains how to pick a window.

Running an Example
------------------

.. code-block:: bash

    cd examples/ethernet/gmii-loopback
    make sim

``make sim`` in ``examples`` runs them all, saves each example's output to ``sim.log`` and
prints a pass / fail summary. With Verilator every example also writes ``dump.vcd``.

A complete example is short. This is the XGMII loopback, where the agent is both the MAC and
the PHY and the default sequence sends random frames:

.. literalinclude:: ../../../examples/ethernet/xgmii-loopback/cocotb/example.py
    :language: python
    :lines: 10-

Loopback
--------

The loopback examples have no design under test: the top level is one interface, the agent's
MAC drives the transmit path and its PHY returns each packet on the receive path. They show
each interface at work and are the quickest way to try a sequence.

=========================  ================================================================
Example                    Shows
=========================  ================================================================
``mii-loopback``           MII at 100 Mb/s
``mii-10mbps``             MII at 10 Mb/s (``cfg.speed``)
``gmii-loopback``          GMII, with a directed sequence: the smallest and largest frames,
                           a VLAN tag, a frame built field by field
``xgmii-loopback``         32-bit XGMII at 10 Gb/s, with coverage and trace
``xgmii-ddr-loopback``     XGMII with a transfer on each clock edge (``cfg.ddr``)
``25gmii-loopback``        25GMII (``cfg.speed`` 25000)
``xgmii-64bit-loopback``   10 Gb/s on a 64-bit interface: Start in lane 0 or lane 4
``cgmii-loopback``         CGMII at 100 Gb/s: 64-bit, Start in lane 0
``800gmii-loopback``       800GMII at 800 Gb/s (``cfg.speed`` 800000): an 80 ps clock
=========================  ================================================================

A packet on the GMII is seven octets of preamble, the SFD (``D5``) and the frame, an octet
per clock with ``TX_EN`` high throughout. Twelve octets of gap follow the FCS:

.. wavedrom::

    {"signal": [{"name": "GTX_CLK", "wave": "p............|p...................."}, {"name": "TX_EN", "wave": "01...........|1...0...........1...."}, {"name": "TXD", "wave": "==......===.=|=====...........=....", "data": ["00", "55", "D5", "4C", "22", "08", "24", "0C", "DC", "CC", "00", "55"]}, {"name": "TX_ER", "wave": "0............|0...................."}], "config": {"hscale": 1}}

On the XGMII the Start control character (``FB``) takes the place of the first preamble
octet and Terminate (``FD``) follows the FCS. Here a frame ends in lane 3 of one column,
Terminate takes lane 0 of the next, and the following packet starts in lane 0 two columns
later: a gap of 12 octets, the Terminate included.

.. wavedrom::

    {"signal": [{"name": "TX_CLK", "wave": "p....|p.........."}, {"name": "TXC", "wave": "===..|=.=..==....", "data": ["F", "1", "0", "0", "F", "1", "0"]}, {"name": "TXD", "wave": "=====|====.======", "data": ["07 07 07 07", "FB 55 55 55", "55 55 55 D5", "96 07 60 BC", "9D 04 02 00", "64 3B 8C 0C", "17 04 D1 DC", "FD 07 07 07", "07 07 07 07", "FB 55 55 55", "55 55 55 D5", "16 D3 5C 7D", "F0 96 02 00", "00 00 00 01", "88 B5 97 C5"]}], "config": {"hscale": 2}}

Each column is shown lane 0 first, the order the octets take on the wire.

Connecting a DUT
----------------

These examples are the starting point for bringing up a design. Each DUT is a minimal
SystemVerilog design, written from the standard independently of the Python library. They
are small bring-up designs, not reference implementations.

=========================  ================================================================
Example                    Shows
=========================  ================================================================
``gmii-dut-mac``           A Gigabit MAC DUT. The agent is the PHY. The test plays the MAC
                           client: it gives the scoreboard the frames it hands to the DUT
                           and compares what the DUT delivers with what the PHY sent,
                           a frame with a wrong FCS and one with ``RX_ER`` included
``xgmii-dut-mac``          A 10 Gb/s MAC DUT with a Reconciliation Sublayer. As above, and
                           the PHY also signals Local Fault and Remote Fault: the checker
                           judges the DUT's response
``mii-dut-phy``            A PHY DUT in loopback that sources both MII clocks. The agent is
                           the MAC
=========================  ================================================================

With a MAC as the DUT the agent needs one role, and the test tells the scoreboard what the
DUT has been asked to send:

.. literalinclude:: ../../../examples/ethernet/gmii-dut-mac/cocotb/example.py
    :language: python
    :pyobject: test

The MII PHY returns the transmit path on the receive path four clocks later, a nibble per
clock and the low nibble of each octet first, so the SFD arrives as ``5`` then ``D``:

.. wavedrom::

    {"signal": [{"name": "TX_CLK", "wave": "p............................."}, {"name": "TX_EN", "wave": "01............................"}, {"name": "TXD", "wave": "==..............==.======.====", "data": ["0", "5", "D", "2", "8", "0", "6", "0", "6", "1", "6", "E", "5", "2"]}, {"name": "RX_DV", "wave": "0....1........................"}, {"name": "RXD", "wave": "=....=..............==.======.", "data": ["0", "5", "D", "2", "8", "0", "6", "0", "6", "1"]}], "config": {"hscale": 1}}

Link Faults
-----------

In ``xgmii-dut-mac`` the PHY sequence sends Local Fault ordered sets (``9C 00 00 01``) on the
receive path. The DUT finishes the frame it is sending and answers with Remote Fault
(``9C 00 00 02``) on the transmit path:

.. wavedrom::

    {"signal": [{"name": "RX_CLK", "wave": "p.....|p........."}, {"name": "RXC", "wave": "===...|=.........", "data": ["8", "F", "1", "1"]}, {"name": "RXD", "wave": "===...|=.........", "data": ["99 77 0C FD", "07 07 07 07", "9C 00 00 01", "9C 00 00 01"]}, {"name": "TXC", "wave": "=.....|===.......", "data": ["0", "0", "F", "1"]}, {"name": "TXD", "wave": "======|===.......", "data": ["09 C8 6F 2D", "98 E5 64 D5", "01 72 3D 5D", "F3 7E 0E 22", "C9 98 35 BB", "40 A4 22 89", "F4 17 56 96", "FD 07 07 07", "9C 00 00 02"]}], "config": {"hscale": 2}}

.. literalinclude:: ../../../examples/ethernet/xgmii-dut-mac/cocotb/example.py
    :language: python
    :pyobject: PhySequence.body

Because this DUT completes its frame first, the test gives the checker the time that takes:

.. literalinclude:: ../../../examples/ethernet/xgmii-dut-mac/cocotb/example.py
    :language: python
    :start-at: # This DUT finishes the frame
    :end-at: link_fault_latency

Flow Control
------------

``gmii-pause`` runs two links side by side. On each the MAC sends a stream of frames and the
PHY sends PAUSE frames back. The MAC of the first link obeys them; the MAC of the second
does not (``cfg.pause_rx`` False), and the checker reports each frame that starts during the
pause. The test makes that rule a warning and checks that it was reported:

.. literalinclude:: ../../../examples/ethernet/gmii-pause/cocotb/example.py
    :language: python
    :pyobject: PhySequence

.. literalinclude:: ../../../examples/ethernet/gmii-pause/cocotb/example.py
    :language: python
    :pyobject: example_env.report_phase

Capture Files
-------------

``gmii-capture`` is driven from ``stimulus.pcapng``: the MAC and the PHY each send their
side of an exchange the file holds, the scoreboard expects the same frames, and the trace
writes what the monitor saw to ``frames.pcapng``. Both files open in Wireshark.
:ref:`Capture files <capture>` walks through it.

Error Injection
---------------

``gmii-errors`` and ``xgmii-errors`` send packets that each break one rule, with good frames
between them, and check that the checker reports exactly those rules. The same item fields
inject errors into a design.

.. literalinclude:: ../../../examples/ethernet/xgmii-errors/cocotb/example.py
    :language: python
    :pyobject: MacSequence.body

``error_at`` on a GMII raises ``TX_ER`` for one octet of the frame:

.. wavedrom::

    {"signal": [{"name": "GTX_CLK", "wave": "p...|p........."}, {"name": "TX_EN", "wave": "01..|1........."}, {"name": "TXD", "wave": "==..|====.=====", "data": ["00", "55", "80", "78", "5B", "89", "DE", "D5", "C3", "C1", "B7"]}, {"name": "TX_ER", "wave": "0...|0..10....."}], "config": {"hscale": 1}}
