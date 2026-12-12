Quickstart Guide
================

This guide will help you get started with AVL-Ethernet. It shows how to install the library,
run the examples, and connect the agent to your own MAC or PHY design.

Before you start this guide, you should have a basic understanding of
`AVL <https://avl-core.readthedocs.io/en/latest/>`_ and `cocotb <https://docs.cocotb.org/en/stable/>`_.

In order to run the examples you will need to have installed:

- `Python <https://www.python.org/downloads/>`_ 3.10 or later

- A HDL simulator
    - If you haven't licensed a commercial HDL simulator `Verilator <https://www.veripool.org/wiki/verilator>`_ is available as an open-source alternative.

- A waveform viewer
    - `GTKWave <http://gtkwave.sourceforge.net/>`_ is a popular open-source waveform viewer.

- `Graphviz <https://graphviz.gitlab.io/download/>`_, to build the documentation.

CocoTB 2.0
----------

AVL-Ethernet requires `CocoTB 2.0 <https://docs.cocotb.org/en/development/upgrade-2.0.html>`_ or later.

Installing From Source
----------------------

All required libraries, including AVL and cocotb, are listed in the pyproject.toml file.

.. code-block:: bash

    cd avl-ethernet

    # Standard build
    pip install .

    # Development build (documentation and test tools)
    pip install '.[dev]'

A script is provided to set up a Python virtual environment and install the library in editable
mode, with Verilator as the default simulator:

.. code-block:: bash

    cd avl-ethernet
    source avl-ethernet.sh

Building The Docs
-----------------

.. code-block:: bash

    cd doc
    make html
    <browser> build/html/index.html

Running the Examples
--------------------

.. code-block:: bash

    cd examples

    # Every example, with a pass / fail summary
    make sim

    # One example
    cd ethernet/gmii-loopback
    make sim

Each example writes its output to ``sim.log`` and, with Verilator, its waveforms to
``dump.vcd``. See :doc:`/examples/examples` for what each one shows.

Connecting Your Design
----------------------

**1. Instantiate the interface.** The library provides ``mii_if``, ``gmii_if`` and
``xgmii_if`` in one file. ``avl-ethernet-get-verilog`` prints its path for your file list:

.. code-block:: makefile

    VERILOG_SOURCES += $(shell avl-ethernet-get-verilog)

Connect the interface's signals to your design. This is the GMII MAC of the gmii-dut-mac
example; the transmit path (``tx*``) runs from the MAC to the PHY and the receive path
(``rx*``) from the PHY to the MAC:

.. literalinclude:: ../../../examples/ethernet/gmii-dut-mac/rtl/example_hdl.sv
    :language: systemverilog
    :start-at: gmii_if gmii_if ();
    :end-at: .rx_er

An ``xgmii_if`` takes its width from the ``LANES`` parameter: 4 for a 32-bit XGMII or
25GMII, 8 for a 64-bit interface.

**2. Create the agent and give it the interface.** The agent goes into your AVL environment.
The interface handle is the only setting it must have:

.. code-block:: python

    class example_env(avl.Env):
        def __init__(self, name, parent):
            super().__init__(name, parent)
            self.agent = avl_ethernet.Agent("agent", self)

    avl.Factory.set_variable("*.agent.hdl", dut.gmii_if)

**3. Choose the agent's side.** The agent plays whichever side your design is not:

.. code-block:: python

    # The design is a MAC: the agent is the PHY and drives the receive path
    avl.Factory.set_variable("*.agent.cfg.has_phy", True)

    # The design is a PHY: the agent is the MAC and drives the transmit path
    avl.Factory.set_variable("*.agent.cfg.has_mac", True)

With neither set the agent is passive: it monitors and checks a link between two designs.
The monitor, the checker and the scoreboard are on by default.

**4. Send frames.** Each active side has a sequence. Its default body sends ``n_items``
random frames, so a first test needs no sequence of its own:

.. code-block:: python

    avl.Factory.set_variable("*.phy_seq.n_items", 20)

For directed stimulus, derive a sequence and override the agent's by type:

.. literalinclude:: ../../../examples/ethernet/gmii-loopback/cocotb/example.py
    :language: python
    :pyobject: DirectedSequence

.. code-block:: python

    avl.Factory.set_override_by_type(avl_ethernet.MacSequence, DirectedSequence)

**5. Tell the scoreboard what to expect.** The checker needs nothing more: it judges every
packet on its own. The scoreboard compares frames, so the test tells it what the design
should send:

.. code-block:: python

    self.agent.scoreboard.expect("tx", frame)

See the :ref:`scoreboard` page for loopback, where the agent works the expected frames out
for itself.

Where the Clocks Come From
--------------------------

Each driver generates the clocks its side sources in a real system, and nothing else:

===========  ========================  =============================
Interface    The MAC sources           The PHY sources
===========  ========================  =============================
MII                                    ``tx_clk`` and ``rx_clk``
GMII         ``gtx_clk``               ``rx_clk``
XGMII        ``tx_clk``                ``rx_clk``
===========  ========================  =============================

So with a MAC as the design under test, the design drives ``gtx_clk`` and the agent, as the
PHY, drives ``rx_clk``. If your design expects a clock from the testbench instead, set
``cfg.clocks`` to ``"all"`` and the agent generates the other side's clocks as well, or to
``"none"`` and generate them yourself. The frequency follows ``cfg.speed``.
