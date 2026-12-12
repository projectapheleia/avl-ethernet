.. _sequences:

AVL-Ethernet Sequences
======================

.. inheritance-diagram:: avl_ethernet._sequence
    :parts: 2

.. inheritance-diagram:: avl_ethernet._item
    :parts: 2

Each active side has a sequencer and a sequence: ``mac_seq``, a
:any:`MacSequence <avl_ethernet._sequence.MacSequence>`, on the transmit path and ``phy_seq``, a
:any:`PhySequence <avl_ethernet._sequence.PhySequence>`, on the receive path. The two classes are the same but
for their names, so a test can override each on its own.

The Default Sequence
--------------------

The default body sends random frames. Three factory variables control it:

==============  ========  ===========================================
Variable        Default   Description
==============  ========  ===========================================
``n_items``     0         Random frames to send
``min_size``    64        Smallest frame, in octets
``max_size``    1518      Largest frame, in octets
==============  ========  ===========================================

.. code-block:: python

    avl.Factory.set_variable("*.mac_seq.n_items", 40)
    avl.Factory.set_variable("*.mac_seq.max_size", 200)

Directed Sequences
------------------

A directed sequence overrides ``body`` and is installed with a type override:

.. literalinclude:: ../../../examples/ethernet/gmii-loopback/cocotb/example.py
    :language: python
    :pyobject: DirectedSequence

.. code-block:: python

    avl.Factory.set_override_by_type(avl_ethernet.MacSequence, DirectedSequence)

Each call returns when the driver has put the packet on the interface.

==============================  ==============================================================
Method                          Sends
==============================  ==============================================================
``send(frame, **fields)``       One packet. ``frame`` is a ``Frame``, or octets to send after
                                the SFD exactly as given
``random_frame(size, ...)``     Builds a random frame from the agent's address (does not send)
``replay(capture, ...)``        The frames of a pcap or pcapng file (:ref:`capture`)
``pause(quanta)``               A PAUSE frame
``pfc({priority: time})``       A priority-based flow control frame
``idle(octets)``                Extra idle, on top of the inter-packet gap
``lpi(octets)``                 Low power idle
``fault(kind, columns)``        XGMII: Sequence ordered sets (``"local"``, ``"remote"``,
                                ``"link_interruption"`` or a value)
``carrier_extend(octets)``      GMII: Carrier Extend
``false_carrier(octets)``       MII and GMII, PHY sequence: false carrier indication
==============================  ==============================================================

Changing a Packet
-----------------

The keyword arguments of ``send`` are fields of the
:any:`SequenceItem <avl_ethernet._item.SequenceItem>`. They change how one packet is put on the interface, and
are how a test injects errors:

==================  ==========================================================================
Field               Effect
==================  ==========================================================================
``ipg``             Gap before this packet in octets, in place of ``cfg.ipg``
``preamble``        The preamble octets to send
``sfd``             The SFD octet; None sends none
``error_at``        Signal an error at this octet of the frame: TX_ER or RX_ER on the MII and
                    GMII, an Error control character on the XGMII
``extra_nibble``    MII: send one nibble too many
``start_lane``      XGMII: the lane Start goes in, allowed there or not
``terminate``       XGMII: False ends the packet without Terminate
``force``           Send even while a PAUSE or a link fault holds data frames back
==================  ==========================================================================

A frame that is wrong in itself needs no item field: build it with the
:any:`Frame <avl_ethernet._frame.Frame>` arguments (``fcs`` for a wrong check sequence, ``pad=False`` for a
runt) or send the octets you want.

.. literalinclude:: ../../../examples/ethernet/gmii-errors/cocotb/example.py
    :language: python
    :pyobject: MacSequence.body
