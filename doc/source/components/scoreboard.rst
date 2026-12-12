.. _scoreboard:

AVL-Ethernet Scoreboard
=======================

.. inheritance-diagram:: avl_ethernet._scoreboard
    :parts: 2

The :any:`Scoreboard <avl_ethernet._scoreboard.Scoreboard>` compares the frames the monitor sees with the frames
the test expects, in order, per direction, from the destination address through the FCS. It
is on by default.

Expecting Frames
----------------

With a design under test, the test knows what the design should send and tells the
scoreboard as it hands each frame to the design:

.. literalinclude:: ../../../examples/ethernet/gmii-dut-mac/cocotb/example.py
    :language: python
    :start-at: for size in (64, 65, 300, 1518)
    :end-at: await self.transmit(frame.pack()[:-4])

``expect`` takes a ``Frame`` or its octets. The first argument is the direction the frame
will appear on: ``"tx"`` for what a MAC sends, ``"rx"`` for what a PHY delivers.

The frames expected can also come from a pcap or pcapng file (:ref:`capture`):

.. code-block:: python

    avl.Factory.set_variable("*.agent.scoreboard.capture_tx", "expected.pcapng")

Loopback
--------

When everything sent one way should come back the other, the scoreboard builds the
expectations itself:

.. code-block:: python

    # A PHY in loopback: each transmit frame is expected on the receive path
    avl.Factory.set_variable("*.agent.scoreboard.loopback", "tx")

``"rx"`` is the other way round, for a MAC that echoes what it receives.

Only whole packets are expected back. A packet that did not end as a packet should, such as
a frame cut short by a link fault, is not expected on the other path, and one that comes
back that way is not compared.

Passing and Failing
-------------------

The scoreboard fails the test at the end if a frame differed from the one expected, if
expected frames never arrived, or if fewer than ``min_compares`` frames were compared. The
last guards against a test that passes because nothing happened:

.. code-block:: python

    avl.Factory.set_variable("*.agent.scoreboard.min_compares", 40)

A frame seen on a direction where nothing is expected is not compared. It is counted in
``unexpected`` and, with ``strict`` set, is a mismatch. ``strict`` can name one direction:
with a MAC as the design under test, ``"tx"`` fails the test if the design sends a frame it
was not given, while the frames the agent itself drives on the receive path need no
expectation:

.. code-block:: python

    avl.Factory.set_variable("*.agent.scoreboard.strict", "tx")

==========================  ========  ====================================================
Variable                    Default   Description
==========================  ========  ====================================================
``min_compares``            0         Fewest frames that must be compared
``loopback``                None      ``"tx"`` or ``"rx"``: the direction whose frames are
                                      expected on the other
``capture_tx``,             None      A pcap or pcapng file whose frames are expected on
``capture_rx``                        that direction
``strict``                  False     A frame with none expected is a mismatch: True, or
                                      ``"tx"`` or ``"rx"`` for one direction
``expected_mismatches``     0         Mismatches a negative test causes on purpose
==========================  ========  ====================================================
