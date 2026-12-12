.. _agent:

AVL-Ethernet Agent
==================

.. inheritance-diagram:: avl_ethernet._agent_cfg
    :parts: 1

.. inheritance-diagram:: avl_ethernet._agent
    :parts: 1

AVL-Ethernet does not contain an environment. The :any:`Agent <avl_ethernet._agent.Agent>` is designed to drop into an
existing AVL environment, and one agent serves one ``mii_if``, ``gmii_if`` or ``xgmii_if``:
one MAC-to-PHY link, both directions.

The agent has an active MAC side, an active PHY side and a set of passive components. Which
of them are built is decided by :any:`AgentCfg <avl_ethernet._agent_cfg.AgentCfg>`, set through the factory
(see :ref:`configuration`).

.. graphviz::

    digraph agent {
        rankdir=LR;
        node [shape=box, fontname="Helvetica", fontsize=10];
        edge [fontname="Helvetica", fontsize=9];

        mseq [label="MacSequence\n(mac_seq)"];
        msqr [label="Sequencer\n(mac_sqr)"];
        mac  [label="MacDriver\n(mac)"];
        bus  [label="mii_if / gmii_if / xgmii_if\ntransmit path  ->\n<-  receive path", shape=box3d];
        phy  [label="PhyDriver\n(phy)"];
        psqr [label="Sequencer\n(phy_sqr)"];
        pseq [label="PhySequence\n(phy_seq)"];
        mon  [label="Monitor"];
        chk  [label="Checker"];
        sb   [label="Scoreboard"];
        cov  [label="Coverage"];
        trc  [label="Trace"];

        mseq -> msqr -> mac -> bus;
        bus -> phy [dir=back];
        phy -> psqr [dir=back];
        psqr -> pseq [dir=back];
        bus -> mon;
        mon -> chk [label="packets / events"];
        mon -> sb  [label="packets"];
        chk -> cov [label="checked packets"];
        mon -> trc [label="packets / events"];
        chk -> trc [label="violations"];
        sb  -> trc [label="verdicts"];
    }

Every component shares one :any:`Spec <avl_ethernet._spec.Spec>`: the interface type and speed, with the
limits that follow from them. The monitor also feeds both drivers, which is how a driver
learns of a PAUSE frame or a link fault on the other direction.

Configuring the Agent
---------------------

The interface handle is the only required setting. The interface type is taken from the
handle.

.. code-block:: python

    avl.Factory.set_variable("*.agent.hdl", dut.xgmii_if)
    avl.Factory.set_variable("*.agent.cfg.has_phy", True)

=======================  =============================================================
The design under test    Agent settings
=======================  =============================================================
A MAC                    ``has_phy``: the agent drives the receive path
A PHY                    ``has_mac``: the agent drives the transmit path
A MAC and a PHY          neither: the agent watches the link between them
None                     both, with ``phy_loopback`` for traffic in both directions
=======================  =============================================================

End of Test
-----------

The agent starts the sequences of its active sides in its run phase and holds an objection
until they have finished and both drivers have gone idle, loopback echoes included. A test
whose design is still working after that holds its own objection, as the DUT examples do.

Components
----------

.. toctree::
   :maxdepth: 1

   sequence
   driver
   monitor
   checker
   scoreboard
   coverage
   trace
   capture
   frame
