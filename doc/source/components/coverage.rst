.. _coverage:

AVL-Ethernet Coverage
=====================

.. inheritance-diagram:: avl_ethernet._coverage
    :parts: 2

The :any:`Coverage <avl_ethernet._coverage.Coverage>` component collects functional coverage from the packets
and events the monitor sees. It is off by default.

.. code-block:: python

    avl.Factory.set_variable("*.agent.cfg.has_coverage", True)

Covergroups
-----------

Each covergroup is named after the agent, so several agents can be merged into one report.

=========================  ===================================================================
Covergroup                 Coverpoints
=========================  ===================================================================
``<agent>_frames_tx``      ``size`` (64, 65 to 127 ... 1518, Q-tagged, envelope), ``kind``
``<agent>_frames_rx``      (type, length, tagged, double tagged, PAUSE, PFC, other MAC
                           Control), ``destination`` (individual, group, broadcast) and the
                           cross of size and kind
``<agent>_gap_tx``         ``ipg`` (the gap before each packet), ``preamble`` (its length)
``<agent>_gap_rx``         and, on an XGMII, ``start_lane``, ``terminate_lane`` and on the
                           transmit path ``dic`` (the Deficit Idle Count)
``<agent>_errors``         ``rule``: one bin per rule the interface can break, filled when
                           the rule is seen broken. These are the bins a negative test fills
``<agent>_link``           ``event`` per direction (low power idle, false carrier, carrier
                           extension, ordered sets), ``fault`` (each link fault status
                           reached) and ``pause`` (a PAUSE with a time, a PAUSE of zero)
=========================  ===================================================================

Reports
-------

At the end of the run the component logs the covered bins of each covergroup, and AVL writes
``coverage.json`` in the run directory. The AVL tools merge runs and build the HTML report:

.. code-block:: bash

    avl-coverage-analysis --path examples --output coverage_html --merge

.. image:: /images/avl_coverage_index.png

.. image:: /images/avl_coverage_report.png
