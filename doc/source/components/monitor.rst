.. _monitor:

AVL-Ethernet Monitor
====================

.. inheritance-diagram:: avl_ethernet._monitor
    :parts: 2

The :any:`Monitor <avl_ethernet._monitor.Monitor>` is passive. It decodes both directions of the interface and
publishes what it sees on two exports. It reports; it does not judge. That is the
:ref:`checker`'s job.

Packets
-------

``item_export`` carries a :any:`SequenceItem <avl_ethernet._item.SequenceItem>` for each packet, when the packet ends:

==================  ==========================================================================
Field               Content
==================  ==========================================================================
``direction``       ``"tx"`` (MAC to PHY) or ``"rx"`` (PHY to MAC)
``txn``             Number of the packet, counted over both directions
``octets``          The frame, destination address through FCS
``frame``           The parsed ``Frame``, or None if the octets do not make one
``preamble``        Preamble octets seen
``ipg``             Gap before the packet, in octets
``sfd_ok``          The SFD was found
``fcs_ok``          The FCS matches
``errors``          Octets of the frame at which an error was signalled
``start_lane``      XGMII: lane of Start
``term_lane``       XGMII: lane of Terminate
``time_ps``         Time of the first octet; ``end_ps`` is the end
==================  ==========================================================================

To use the packets in your own component, connect a list to the export:

.. code-block:: python

    self.frames = avl.List()
    self.agent.monitor.item_export.connect(self.frames)

    item = await self.frames.blocking_pop()

Events
------

``event_export`` carries a :any:`BusEvent <avl_ethernet._item.BusEvent>` for what happens between packets: low
power idle beginning and ending, Sequence ordered sets, a change of link fault status, false
carrier, carrier extension, and encodings that do not belong (a reserved code, data between
frames). Each has a ``direction``, a ``kind``, a ``value`` and a ``time_ps``. The kinds are
listed in the :any:`Monitor <avl_ethernet._monitor.Monitor>` class.

X or Z between packets gives one ``unknown`` event for as long as it lasts, and on an XGMII
the columns it is in are decoded as Idle. X or Z in a packet marks the packet instead
(``known`` is False), and the checker reports it with the packet.
