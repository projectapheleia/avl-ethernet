.. _checker:

AVL-Ethernet Checker
====================

.. inheritance-diagram:: avl_ethernet._checker
    :parts: 2

The :any:`Checker <avl_ethernet._checker.Checker>` is a passive component that hangs off the
:any:`Monitor <avl_ethernet._monitor.Monitor>` exports. It judges every packet and every inter-frame event of
both directions against IEEE Std 802.3. It is on by default.

.. code-block:: python

    avl.Factory.set_variable("*.agent.cfg.has_checker", True)

Each violation is reported as an avl error and kept in ``checker.violations``. A message
starts with the name of the rule, says what was seen, and ends with where the rule comes
from in the standard, for example::

    [IPG] tx packet #13: gap of 6 octets, less than 12 [IEEE 802.3 Table 4-2, 46.2.1, 81.2.1]

``checker.counts`` counts the violations of each rule, and each packet carries the names of
the rules it broke in its ``violations``.

Rules
-----

.. include:: rules.inc

Passing and Failing
-------------------

At the end of the test the checker fails it unless the number of violations equals
``cfg.expected_errors``, which is 0 by default. A negative test states how many violations
it expects, so it fails if the interface breaks the protocol in more ways than intended, or
fewer.

The gmii-errors example sends packets that each break one rule. It lists the rules it
expects:

.. literalinclude:: ../../../examples/ethernet/gmii-errors/cocotb/example.py
    :language: python
    :start-at: EXPECTED = {
    :end-at: }

sets the count:

.. literalinclude:: ../../../examples/ethernet/gmii-errors/cocotb/example.py
    :language: python
    :start-at: cfg.expected_errors
    :end-at: cfg.expected_errors

and checks the rules in its report phase:

.. literalinclude:: ../../../examples/ethernet/gmii-errors/cocotb/example.py
    :language: python
    :pyobject: example_env.report_phase

Ignoring a Rule
---------------

A rule named in the checker's ``ignore`` list is reported as a warning and does not count as
an error. It is still counted in ``checker.counts``:

.. code-block:: python

    avl.Factory.set_variable("*.agent.checker.ignore", ["PAUSE_RESPONSE"])

Groups of checks are turned off in the configuration: ``check_frames``, ``check_ipg``,
``check_pause``, ``check_link_fault`` and ``check_clock``.

Limits That Depend on the Design
--------------------------------

Some limits are a property of the system, not of the standard, and have a setting:

- ``cfg.max_frame_size``: 2000 by default (envelope frames). Set 1518 or 1522 for a design
  that should send nothing larger.
- ``cfg.min_ipg_rx``: the smallest gap a receiver must accept at the speed. A test of a PHY
  that should preserve the gap can raise it.
- ``cfg.link_fault_latency``: the standard does not say how quickly the transmit path must
  answer a link fault. The default is 32 columns. A design that finishes the frame it is
  sending first needs the length of its longest frame, as in the xgmii-dut-mac example.
- ``cfg.pause_latency``: the standard's reaction time for the speed, in pause_quanta.
