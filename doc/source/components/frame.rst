.. _frame:

AVL-Ethernet Frame
==================

The :any:`Frame <avl_ethernet._frame.Frame>` class is the MAC frame a test works with. It is plain Python
with no dependence on a simulator, so frames can be built, packed and parsed anywhere.

.. code-block:: python

    from avl_ethernet import Frame

    f = Frame(dst="ff-ff-ff-ff-ff-ff", src="02-00-00-00-00-01", ethertype=0x0800, payload=bytes(46))
    octets = f.pack()

Building
--------

==============================  ==============================================================
Call                            Builds
==============================  ==============================================================
``Frame(...)``                  A frame field by field. With ``ethertype=None`` the
                                Length/Type field carries the length of the payload
``Frame.random(size)``          Random client data and addresses; ``size`` is the whole frame
``Frame.pause(quanta)``         A PAUSE frame to 01-80-C2-00-00-01
``Frame.pfc({priority: t})``    A priority-based flow control frame
``Frame.mac_control(op, p)``    Any other MAC Control frame
``Frame.unpack(octets)``        A frame from its octets, destination address through FCS
==============================  ==============================================================

A short frame is padded to 64 octets when it is packed and its FCS is computed. Both can be
overridden, for frames that are wrong on purpose: ``pad=False`` leaves a runt, and ``fcs``
gives the check sequence to send.

Reading
-------

A frame from the monitor answers the questions a test asks of it:

====================  ========================================================================
Property              Meaning
====================  ========================================================================
``kind``              ``"type"``, ``"length"``, ``"tagged"``, ``"double_tagged"``,
                      ``"pause"``, ``"pfc"`` or ``"mac_control"``
``fcs_ok``            The FCS matches the frame
``is_group``          The destination is a group address; ``is_broadcast`` likewise
``is_pause``          A PAUSE frame; ``pause_time`` is its time in pause_quanta
``is_pfc``            A PFC frame; ``pfc_times`` is ``{priority: time}``
====================  ========================================================================

The module also has the CRC itself (``crc32``) and the address helpers ``mac`` and
``mac_str``.

The Specification Object
------------------------

Every component of an agent shares one :any:`Spec <avl_ethernet._spec.Spec>`, built from the interface and
``cfg.speed``. It holds what follows from them: the name and clause of the interface, the
width and period of a transfer, the lanes Start may use, the bound of the Deficit Idle
Count, the smallest gaps, and the PAUSE quantum and reaction time. A test can read it as
``agent.spec``:

.. code-block:: python

    self.info(f"{self.agent.spec.name}: one transfer every {self.agent.spec.transfer_ps} ps")
