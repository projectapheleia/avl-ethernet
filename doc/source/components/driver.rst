.. _drivers:

AVL-Ethernet Drivers
====================

.. inheritance-diagram:: avl_ethernet._driver
    :parts: 2

The :any:`MacDriver <avl_ethernet._driver.MacDriver>` drives the transmit path and the
:any:`PhyDriver <avl_ethernet._driver.PhyDriver>` the receive path. Both take items from their sequencer, add the
preamble and SFD, encode the packet for the interface and keep the inter-packet gap. With no
item to send they drive idle.

Each driver also generates the clocks its side sources (see ``cfg.clocks``).

The MAC Driver
--------------

The MAC driver stands for the MAC and its Reconciliation Sublayer:

- On an XGMII it keeps Start in lane 0 and, with ``cfg.dic``, keeps the Deficit Idle Count
  so that the gap averages ``cfg.ipg``.
- With ``cfg.link_fault`` it follows the link fault status of the receive path: it sends
  Remote Fault ordered sets while Local Fault is received, Idle while Remote Fault or Link
  Interruption is, and no frames until the status is OK again. A frame it is sending when
  the fault begins is cut short at the next transfer (counted in ``truncated``).
- With ``cfg.pause_rx`` a PAUSE frame on the receive path holds its data frames back for the
  time asked. MAC Control frames still go out.

The PHY Driver
--------------

The PHY driver sends what its sequence gives it: frames from the far end, and whatever else
a PHY can signal (a receive error, low power idle, fault ordered sets). On the MII and GMII
it drives ``crs`` with its own activity and holds ``col`` low.

With ``cfg.phy_loopback`` it returns every whole packet it sees on the transmit path, in order and
with the errors that were signalled in it:

.. code-block:: python

    avl.Factory.set_variable("*.agent.cfg.has_mac", True)
    avl.Factory.set_variable("*.agent.cfg.has_phy", True)
    avl.Factory.set_variable("*.agent.cfg.phy_loopback", True)

Held Frames
-----------

A data frame that waits for a pause or a link fault to end is counted in the driver's
``held``; ``sent`` counts the packets sent. An item with ``force`` set is not held.

Sampling
--------

The drivers change their outputs on the falling edge of the clock and the monitor samples on
the same edge, before the change. A design that samples on the rising edge therefore sees
stable data with half a period of setup and hold. With ``cfg.ddr`` the outputs change a
quarter of a period after each edge.
