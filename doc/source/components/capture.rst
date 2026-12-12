.. _capture:

AVL-Ethernet Capture Files
==========================

A test can take its frames from a capture file and leave what it saw in one, in the two
formats packet analysers use: pcap and pcapng. A test's stimulus and its results are then
both files that `Wireshark <https://www.wireshark.org>`_ opens, and a capture taken from a
real network is stimulus as it stands.

==============================  ==============================================================
Component                       What it does with a capture file
==============================  ==============================================================
:ref:`Sequence <sequences>`     Sends its frames (``capture``, or ``replay()``)
:ref:`Scoreboard <scoreboard>`  Expects its frames (``capture_tx`` and ``capture_rx``, or
                                ``expect_capture()``)
:ref:`Trace <trace>`            Writes the frames the monitor saw (``pcap``)
==============================  ==============================================================

The format of a file that is read is taken from its contents. A file that is written is
pcapng if its name ends in ``.pcapng`` and pcap otherwise. The files are read and written
with `python-pcapng <https://github.com/rshk/python-pcapng>`_ (pcapng) and
`dpkt <https://github.com/kbandla/dpkt>`_ (pcap).

Driving From a Capture
----------------------

``gmii-capture`` has no sequence of its own. Its stimulus is ``stimulus.pcapng``, an
exchange between a station and its peer that marks each frame outbound or inbound. The MAC
sequence sends the outbound frames, the PHY sequence the inbound ones, and the scoreboard
expects each on its path:

.. literalinclude:: ../../../examples/ethernet/gmii-capture/cocotb/example.py
    :language: python
    :start-at: # Both sequences send from the file
    :end-at: avl.Factory.set_variable("*.agent.trace.pcap", "frames.pcapng")

A capture taken at a host usually holds each frame without its FCS, and the frames the
host sent without their padding. Such a frame is padded to the minimum size and given a
correct FCS, as the MAC that sent it did. A frame the file holds with its FCS is sent as it
is, a wrong FCS included. Whether a file holds the FCS is taken from the file where it says:
a pcapng file in its interfaces and records, a pcap file in the link type word of its
header, which the files written here always fill in. Where the file does not say, a frame
whose last four octets are its correct FCS is taken to have one. ``fcs=True`` or
``fcs=False`` settles it by hand.

With ``capture_gap`` set to ``"time"`` the frames are spaced as the timestamps of the file
are. A timestamp is taken as the time its frame ended, which is what the trace writes, and
every frame is placed from the first timestamp of the whole file, so that the two sequences
keep in step with each other. A frame that would start before the one ahead of it has
ended waits for the inter-packet gap. With ``capture_gap`` unset the frames go back to back
at the inter-packet gap. A capture of a real network
has gaps that are long for a simulation: ``replay()`` takes a ``scale`` for the times.

In a sequence of your own, ``replay()`` sends a file, or part of one, among other items:

.. code-block:: python

    class Replay(avl_ethernet.MacSequence):
        async def body(self) -> None:
            await self.replay("boot.pcapng", interface="eth0", gap="time", scale=0.001)
            await self.pause(100)
            await self.replay("traffic.pcap")

:any:`read_capture <avl_ethernet._capture.read_capture>` returns the frames of a file as a list of
:any:`Record <avl_ethernet._capture.Record>`, to filter or change before they are sent; ``replay()`` and
``expect_capture()`` take such a list in place of a file name.

The frames of a pcap file carry no direction, so a sequence sends all of them, and
``capture_tx`` or ``capture_rx`` expects all of them.

A record that a pcapng file marks as having had no SFD is neither sent nor expected. A file that ends inside a record, or that holds a frame cut
off by the snapshot length of its capture, is refused with an error.

Writing a Capture
-----------------

.. code-block:: python

    avl.Factory.set_variable("*.agent.trace.pcap", "frames.pcapng")

The trace writes each frame without its preamble and with its FCS, stamped with the
simulation time at which it ended. A pcapng file carries more than a pcap file can:

==========================  ==========================================================
In the file                 Holds
==========================  ==========================================================
Interfaces                  One for each direction, named ``<agent> tx`` and
                            ``<agent> rx``, with the speed (a pcap file has one list
                            of frames; both formats give the length of the FCS)
Timestamps                  In ps (ns in a pcap file)
Direction                   Outbound for the transmit path, inbound for the receive path
Errors                      The link-layer error flags of the record: FCS, symbol
                            (an error signalled in the frame, or a frame cut short),
                            alignment, too short, too long
Comment                     The transaction number of the trace, when the frame began
                            and what the trace's ``detail`` column says of it
Packets without an SFD      Left out: they have no frame to write
==========================  ==========================================================

Wireshark shows the comment with each frame, checks the FCS against the frame, and filters
on the flags: ``frame.packet_flags_crc_error == 1`` lists the frames with a wrong FCS.
Simulation time starts at zero, so set *View > Time Display Format* to *Seconds Since
First Captured Packet*.

:any:`CaptureWriter <avl_ethernet._capture.CaptureWriter>` writes a file directly; the stimulus of
``gmii-capture`` is made with it:

.. literalinclude:: ../../../examples/ethernet/gmii-capture/cocotb/make_capture.py
    :language: python
    :start-at: if __name__
