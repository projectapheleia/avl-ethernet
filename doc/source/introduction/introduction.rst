Welcome to AVL-Ethernet's Documentation
=======================================

What is AVL?
------------

**AVL** is the Apheleia Verification Library.

For full details see `AVL Documentation <https://avl-core.readthedocs.io/en/latest/>`_.

What is Ethernet?
-----------------

**Ethernet** is the family of local area network standards defined by IEEE Std 802.3. A MAC
builds frames and hands them to a PHY across a *media independent interface*, which is the
same whatever medium the PHY drives. AVL-Ethernet works at that interface:

- **MII**, 10 Mb/s and 100 Mb/s (Clause 22).
- **GMII**, 1000 Mb/s (Clause 35).
- **XGMII** at 2.5, 5 and 10 Gb/s (Clause 46) and **25GMII** (Clause 106).
- **XLGMII** and **CGMII**, 40 and 100 Gb/s (Clause 81), **50GMII** (Clause 132), **200GMII**
  and **400GMII** (Clause 117).
- **800GMII**, 800 Gb/s (Clause 170).

The clause numbers in this documentation and in the checker's messages are those of
IEEE Std 802.3-2022; Clause 170 and the 800 Gb/s parameters are those of its amendment
IEEE Std 802.3df-2024. The standard is a licensed document, available from the
`IEEE <https://standards.ieee.org>`_.

Why Use AVL-Ethernet?
---------------------

AVL-Ethernet provides MAC, PHY and passive checking components for AVL testbenches. One
agent connects to one interface and can play either side of it:

- To verify a **MAC**, the agent acts as the PHY. It drives the receive path from a sequence
  and watches what the MAC transmits.
- To verify a **PHY** (or anything else with a MAC-facing interface, such as a PCS or a
  bridge), the agent acts as the MAC and Reconciliation Sublayer. It drives the transmit
  path from a sequence and watches what comes back.

In both cases a passive monitor decodes both directions into frames, a checker reports
violations of the rules it implements with the clause each comes from, and a scoreboard
compares the frames seen with the frames expected. Coverage, a trace and a capture file
(pcap or pcapng) are optional, and a test can take its frames from a capture file.

The interfaces differ in width, clocking and encoding, but a test does not: it sends and
expects :any:`Frame <avl_ethernet._frame.Frame>` objects, and the agent takes the interface type from the RTL
interface it is given and the speed from its :ref:`configuration`.

A first test needs one interface and a few factory settings. The
:doc:`/quickstart/quickstart` shows the steps, and the :doc:`/examples/examples` include
two minimal MACs and a minimal PHY written in RTL, to use as connection templates.
