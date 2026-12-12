Ethernet at the Media Independent Interface
===========================================

This page summarises the parts of IEEE Std 802.3-2022 the library works with, and says what
the agent does with each. It is a guide to the library, not a replacement for the standard:
clause numbers are given so the text can be found there.

The Frame
---------

A MAC frame (Clause 3) is a destination address, a source address, optional tags, a
Length/Type field, the MAC client data, a pad that brings a short frame up to 64 octets, and
a 32-bit frame check sequence. On the interface it travels as a *packet*: seven octets of
preamble and a start frame delimiter (SFD), then the frame.

.. list-table::
   :header-rows: 1
   :widths: 24 12 64

   * - Field
     - Octets
     - In the library
   * - Preamble and SFD
     - 7 + 1
     - Added by the drivers and removed by the monitor; an item's ``preamble`` and ``sfd``
       change them
   * - Destination, source
     - 6 + 6
     - ``Frame.dst``, ``Frame.src``; given as ``"01-80-c2-00-00-01"``, bytes or an int
   * - Tags
     - 4 each
     - ``Frame.tags``, a list of ``(TPID, tag control)``: ``(0x8100, 5)`` is a C-tag
   * - Length/Type
     - 2
     - ``Frame.ethertype``. None sends the length of the client data (values up to 1500
       are lengths, from 0x0600 they are types)
   * - MAC client data and pad
     - 46 to 1500
     - ``Frame.payload``; the pad is added when the frame is packed unless ``pad=False``
   * - FCS
     - 4
     - Computed when the frame is packed; ``Frame.fcs`` overrides it

A frame is 64 to 1518 octets, 1522 with a Q-tag, and up to 2000 as an envelope frame (3.2.7).
The checker's upper limit is ``cfg.max_frame_size``.

.. code-block:: python

    from avl_ethernet import Frame

    f = Frame(dst="ff-ff-ff-ff-ff-ff", src="02-00-00-00-00-01", ethertype=0x0800, payload=data)
    octets = f.pack()                # destination address through FCS
    g = Frame.unpack(octets)         # and back; g.fcs_ok says whether the FCS matches
    r = Frame.random(128, tags=[(0x8100, 5)])

Between packets a MAC leaves an inter-packet gap of 96 bit times, 12 octets, at every speed
(Table 4-2). A receiver must accept less, because the gap can shrink on the way: the
checker's lower limit on the receive path is the figure the standard gives for the speed.
The standard gives none for 100 Mb/s; the checker uses the 10 Mb/s figure there, and
``cfg.min_ipg_rx`` sets another.

MII
---

The MII (Clause 22) carries a nibble per clock at 25 MHz for 100 Mb/s or 2.5 MHz for
10 Mb/s. Both clocks come from the PHY. Each octet goes low nibble first.

==========  ==========================================================================
Signal      Meaning
==========  ==========================================================================
``tx_clk``  Transmit clock, from the PHY
``tx_en``   High from the first nibble of the preamble to the last nibble of the frame
``txd``     Transmit data, 4 bits
``tx_er``   Transmit error: the PHY corrupts the frame on the medium
``rx_clk``  Receive clock, from the PHY
``rx_dv``   Receive data valid
``rxd``     Receive data, 4 bits
``rx_er``   Receive error
``crs``     Carrier sense. The PHY driver raises it while it sends (full duplex)
``col``     Collision. The PHY driver holds it low
==========  ==========================================================================

On the receive path the PHY may deliver fewer than seven octets of preamble. A frame that
ends with an odd number of nibbles breaks the ``ALIGNMENT`` rule on the transmit path, and
on the receive path when its FCS is also wrong.

GMII
----

The GMII (Clause 35) carries an octet per clock at 125 MHz. ``gtx_clk`` comes from the MAC
and ``rx_clk`` from the PHY; the other signals are those of the MII with 8-bit data.

With ``tx_en`` or ``rx_dv`` low, ``tx_er`` or ``rx_er`` high gives the data lines a second
meaning (Tables 35-1 and 35-2). The monitor reports each as an event:

=====================  ==========  ===================================================
Data with the error    Path        Event
signal alone
=====================  ==========  ===================================================
``0x01``               both        ``lpi``: low power idle (Clause 78)
``0x0F``               both        ``carrier_extend``
``0x1F``               both        ``carrier_extend_error``
``0x0E``               receive     ``false_carrier``
``0x00``               receive     none: normal inter-frame
anything else                      ``reserved``
=====================  ==========  ===================================================

XGMII and the Faster Interfaces
-------------------------------

From 2.5 Gb/s the interface (Clause 46) is organised in *lanes*: each lane is an octet of
data with one control bit. Four lanes make a column on the 32-bit XGMII and 25GMII; the
40 Gb/s and faster interfaces (Clauses 81, 117, 132, 170) carry eight lanes per transfer. With
the control bit low the octet is data. With it high it is a control character:

==========  =========  ================================================================
Character   Value      Meaning
==========  =========  ================================================================
Idle        ``0x07``   Between packets
Start       ``0xFB``   Takes the place of the first preamble octet
Terminate   ``0xFD``   Follows the last octet of the frame, in any lane
Error       ``0xFE``   Inside a packet: the frame is corrupt
Sequence    ``0x9C``   In lane 0, starts an ordered set (link fault signaling)
LPI         ``0x06``   Low power idle, on every lane; not on the 800GMII (170.3)
==========  =========  ================================================================

Start is only allowed in lane 0 of a 32-bit column (lane 0 of the 64-bit transfer from
40 Gb/s), so the gap before a packet cannot always be exactly 12 octets. A MAC either only
adds idles, or keeps a *Deficit Idle Count* and removes up to three idles (seven from
40 Gb/s) so that the gap averages 12 (46.3.1.4). The MAC driver does the second by default
(``cfg.dic``), and the checker keeps its own count of a design's gaps and reports the
``DIC`` rule when the count would pass its bound.

Clause 46 defines the XGMII with a transfer on each edge of a 156.25 MHz clock. Most designs
build it with one transfer per rising edge of a clock at twice that, and that is the
agent's default; ``cfg.ddr`` selects a transfer on each edge.

Link Fault Signaling
~~~~~~~~~~~~~~~~~~~~

A PHY that loses the link sends *Local Fault* ordered sets up the receive path: Sequence in
lane 0 and the value 1 in lane 3. The Reconciliation Sublayer that receives them stops
sending frames and sends *Remote Fault* (value 2) instead, which tells the far end. A
sublayer that receives Remote Fault, or Link Interruption (value 3), sends Idle and holds
its frames back (46.3.4).

The status changes when four ordered sets of one kind have arrived with fewer than 128
columns between each and no other fault ordered set among them, and returns to OK after 128
columns without one. The monitor follows this for both directions
and reports each change as a ``link_fault`` event. The MAC driver responds as a
Reconciliation Sublayer does (``cfg.link_fault``), and the checker judges a design's
response with the ``LINK_FAULT_RESPONSE`` and ``RS_FAULT_TX`` rules.

Flow Control
------------

MAC Control frames (Clause 31) have the type 88-08 and are always 64 octets. A PAUSE frame
(Annex 31B) carries a time in pause_quanta of 512 bit times, and goes to the group address
01-80-C2-00-00-01 or to the address of the station to pause. The station that receives it
finishes the frame it is sending and then holds its data frames back for that time; a PAUSE
with a time of zero ends the pause early. MAC Control frames are still sent during a pause.

.. code-block:: python

    await self.pause(100)     # in a sequence: ask the other side for 100 pause_quanta
    await self.pause(0)       # and release it

A driver obeys the PAUSE frames it sees on the other direction (``cfg.pause_rx``). The
checker reports the ``PAUSE_RESPONSE`` rule when a design starts a data frame during a pause
it was asked for, later than the reaction time the standard allows at the speed (31B.3.7).

Priority-based flow control frames (Annex 31D) are built with ``Frame.pfc`` and decoded by
the monitor (``Frame.pfc_times``); the drivers do not act on them.
