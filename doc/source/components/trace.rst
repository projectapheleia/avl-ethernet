.. _trace:

AVL-Ethernet Trace
==================

.. inheritance-diagram:: avl_ethernet._trace
    :parts: 2

The :any:`Trace <avl_ethernet._trace.Trace>` records what happened on the interface, in three forms: a CSV
file for tools, a text log for reading, and optionally a capture file for a packet analyser. It
is off by default.

.. code-block:: python

    avl.Factory.set_variable("*.agent.cfg.has_trace", True)

The files are named after the component: ``env.agent.trace.csv`` and ``env.agent.trace.log``
in the run directory.

Rows
----

=========  ==================================================================================
Event      One row for
=========  ==================================================================================
``PKT``    Each packet, when it ends, with its frame decoded
``EVENT``  Each inter-frame event: low power idle, ordered sets, link fault status
``CHECK``  The scoreboard's verdict on a frame: ``match``, ``MISMATCH``, ``unexpected`` or
           ``not compared``
``ERROR``  Each checker violation
=========  ==================================================================================

The text log has the same rows in aligned columns. This is the start of the xgmii-dut-mac
example::

    time_ps      dir txn   event kind          size  dst               src               type ipg   preamble lanes detail
    24000        tx  0     PKT   type          64    22-08-06-16-61-5E 02-00-00-00-00-02 88B5       7   0>0
    81600        tx  0     CHECK               64                                                             match
    64000        rx  1     PKT   type          64    8A-92-82-1F-E4-99 02-00-00-00-00-01 88B5       7   0>0
    91200        tx  2     PKT   type          65    68-88-0B-8F-69-87 02-00-00-00-00-02 88B5 12    7   0>1

``lanes`` is the lane of Start and the lane of Terminate on an XGMII. The CSV has three more
columns: ``data``, the first octets of the frame in hex, and the AVL trace columns
``_timestamp_`` and ``_path_``.

Selecting Rows
--------------

``avl-ethernet-trace`` prints parts of a CSV as text-log lines:

.. code-block:: bash

    avl-ethernet-trace env.agent.trace.csv --errors           # violations, with their packets
    avl-ethernet-trace env.agent.trace.csv --txn 12           # one packet and its verdict
    avl-ethernet-trace env.agent.trace.csv --dir rx --events  # events of the receive path
    avl-ethernet-trace env.agent.trace.csv --addr 01-80-C2-00-00-01

The CSV is an AVL trace, so ``avl-trace-analysis`` and pandas read it as they do any other.

Packet Capture
--------------

With ``pcap`` set, the trace also writes the frames of both directions to a capture file,
without the preamble and with the FCS, stamped with the simulation time at which the frame
ended. The file is pcapng if its name ends in ``.pcapng``, else pcap:

.. code-block:: python

    avl.Factory.set_variable("*.agent.trace.pcap", "frames.pcapng")

:ref:`Capture files <capture>` describes what each format holds.

==================  ====================  ====================================================
Variable            Default               Description
==================  ====================  ====================================================
``tracefile``       ``<path>.csv``        The CSV file
``text``            True                  Also write the text log
``pcap``            None                  pcap or pcapng file to write
``data_octets``     64                    Octets of each frame kept in the ``data`` column
==================  ====================  ====================================================
