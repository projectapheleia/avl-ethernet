# Copyright 2026 Apheleia
#
# Description:
# Apheleia Verification Library Ethernet trace.
#
# Writes one row per event on the interface to a CSV file (for avl-trace-analysis and
# pandas) and the same rows as an aligned text log (for reading and grep). With ``pcap``
# set it also writes the frames to a pcap or pcapng file for Wireshark. The events are:
#
# * PKT    every packet, when it ends, with its frame decoded
# * EVENT  an inter-frame event: low power idle, ordered sets, link fault status ...
# * CHECK  the scoreboard's verdict on a frame
# * ERROR  a checker violation

"""Record interface activity from the monitor, checker and scoreboard.

``Trace`` writes packets, events, violations and scoreboard verdicts to CSV and text
logs, and optionally the frames to a pcap or pcapng file."""

from __future__ import annotations

import csv
import os

import avl
import cocotb

from ._bus import now_ps
from ._capture import CaptureWriter
from ._frame import MAX_ENVELOPE_FRAME_SIZE, MIN_FRAME_SIZE, mac_str
from ._interface import DIRECTIONS
from ._item import BusEvent, SequenceItem

COLUMNS = ["_timestamp_", "_path_", "time_ps", "dir", "txn", "event", "kind", "size", "dst", "src", "type",
           "ipg", "preamble", "lanes", "detail", "data"]
"""CSV columns, in order. ``_timestamp_`` (ns) and ``_path_`` are the avl trace columns."""
_WIDTHS = {"time_ps": 12, "dir": 3, "txn": 5, "event": 5, "kind": 13, "size": 5, "dst": 17, "src": 17, "type": 4,
           "ipg": 5, "preamble": 3, "lanes": 5}
HEADER = " ".join(f"{c:<{w}}" for c, w in _WIDTHS.items()) + " detail"
"""Heading of the text log."""


def format_row(row: dict) -> str:
    """One trace row as a line of the text log."""
    return " ".join(f"{str(row.get(c) if row.get(c) is not None else ''):<{w}}" for c, w in _WIDTHS.items()) \
        + " " + str(row.get("detail") or "")


class Trace(avl.Trace):
    """CSV trace, text log and optional capture file of the interface.

    Factory variables: ``<path>.tracefile`` (CSV file, default ``<path>.csv``),
    ``<path>.text`` (also write ``<tracefile without .csv>.log``, default True),
    ``<path>.pcap`` (capture file of the frames of both directions, without preamble and
    with FCS: pcapng if the name ends in ``.pcapng``, else pcap; default None),
    ``<path>.data_octets`` (octets of each frame kept in the ``data`` column, default 64)."""

    def __init__(self, name: str, parent: avl.Component) -> None:
        """Initialise the outputs and input ports.

        :param name: Name of the trace.
        :param parent: Parent component (the agent)."""
        super().__init__(name, parent)
        path = self.get_full_name()
        self.text = avl.Factory.get_variable(f"{path}.text", True)
        self.pcap = avl.Factory.get_variable(f"{path}.pcap", None)
        self.data_octets = avl.Factory.get_variable(f"{path}.data_octets", 64)
        self.spec = avl.Factory.get_variable(f"{path}.spec", None)
        self.logfile = (self.tracefile[:-4] if self.tracefile.endswith(".csv") else self.tracefile) + ".log"
        for f in (self.logfile, self.pcap):
            if f and os.path.exists(f):
                os.remove(f)
        self.columns = list(COLUMNS)
        self.df = None
        self.event_port = avl.List()
        """Events from the monitor."""
        self.error_port = avl.List()
        """``(rule, message, item or None)`` from the checker."""
        self.check_port = avl.List()
        """``(item, verdict)`` from the scoreboard."""
        self.rows = 0
        """Rows written."""
        self._csv = self._log = self._pcap = None

    def _write(self, row: dict) -> None:
        if self._csv is None:
            self._file = open(self.tracefile, "w", newline="")
            self._csv = csv.DictWriter(self._file, fieldnames=COLUMNS)
            self._csv.writeheader()
            if self.text:
                self._log = open(self.logfile, "w")
                self._log.write(HEADER + "\n")
        row.setdefault("time_ps", now_ps())
        row["_timestamp_"] = row["time_ps"] / 1000
        row["_path_"] = self.get_full_name()
        self._csv.writerow({c: row.get(c) for c in COLUMNS})
        if self._log is not None:
            self._log.write(format_row(row) + "\n")
        self.rows += 1

    def _packet(self, item: SequenceItem) -> None:
        f = item.frame
        row = {"time_ps": item.time_ps, "dir": item.direction, "txn": item.txn, "event": "PKT",
               "size": len(item.octets), "ipg": None if item.ipg is None else f"{item.ipg:g}",
               "preamble": item.preamble, "data": bytes(item.octets[:self.data_octets]).hex()}
        if item.start_lane is not None:
            row["lanes"] = f"{item.start_lane}>{'-' if item.term_lane is None else item.term_lane}"
        notes = []
        if f is not None:
            row.update(kind=f.kind, dst=mac_str(f.dst), src=mac_str(f.src), type=f"{f.length_type:04X}")
            if f.is_pause:
                notes.append(f"PAUSE {f.pause_time} quanta")
            elif f.is_pfc:
                notes.append("PFC " + ",".join(f"{p}:{t}" for p, t in f.pfc_times.items()))
            notes += [f"tag {tpid:04X}:{tci:04X}" for tpid, tci in f.tags]
        else:
            row["kind"] = "no SFD" if not item.sfd_ok else "fragment"
        if item.fcs_ok is False:
            notes.append("bad FCS")
        if item.errors:
            notes.append(f"error at octet {item.errors[0]}")
        row["detail"] = "; ".join(notes)
        self._write(row)
        if self.pcap:
            self._capture(item, row["detail"])

    def _capture(self, item: SequenceItem, detail: str) -> None:
        """Write a packet to the capture file, stamped with the time it ended so that the
        records are in time order. A packet without an SFD has no octets and goes in neither
        format. A pcapng file marks each packet with what was wrong with it."""
        if self._pcap is None:
            agent = self.get_full_name().rsplit(".", 1)[0]
            self._pcap = CaptureWriter(self.pcap, tuple(f"{agent} {d}" for d in DIRECTIONS), self.spec.speed if self.spec else None)
        if not self._pcap.pcapng:
            if item.sfd_ok:
                self._pcap.write(item.octets, item.end_ps)
            return
        if not item.octets:
            return
        size = len(item.octets)
        errors = [name for name, bad in (("fcs", item.fcs_ok is False), ("symbol", bool(item.errors) or item.aborted is not None),
                                         ("alignment", item.excess_nibble),
                                         ("short", size < MIN_FRAME_SIZE), ("long", size > MAX_ENVELOPE_FRAME_SIZE)) if bad]
        comment = f"txn {item.txn}, began at {item.time_ps} ps" + (f"; {detail}" if detail else "")
        self._pcap.write(item.octets, item.end_ps, DIRECTIONS.index(item.direction), item.direction, comment, tuple(errors))

    def _event(self, ev: BusEvent) -> None:
        v = ev.value
        self._write({"time_ps": ev.time_ps, "dir": ev.direction, "event": "EVENT", "kind": ev.kind,
                     "detail": "" if v is None else f"{v:#x}" if isinstance(v, int) and not isinstance(v, bool) else str(v)})

    def _error(self, v: tuple) -> None:
        rule, text, item = v
        self._write({"dir": item.direction if item is not None else None, "txn": item.txn if item is not None else None,
                     "event": "ERROR", "kind": rule, "detail": text})

    def _check(self, v: tuple) -> None:
        item, verdict = v
        self._write({"dir": item.direction, "txn": item.txn, "event": "CHECK", "size": len(item.octets),
                     "detail": verdict})

    def flush(self) -> None:
        """Flush the files written so far."""
        for f in (getattr(self, "_file", None), self._log, self._pcap):
            if f is not None:
                f.flush()

    async def _pump(self, port, fn) -> None:
        while True:
            fn(await port.blocking_pop())
            self.flush()

    async def run_phase(self) -> None:
        """Write packets, events, violations and verdicts as they arrive."""
        cocotb.start_soon(self._pump(self.event_port, self._event))
        cocotb.start_soon(self._pump(self.error_port, self._error))
        cocotb.start_soon(self._pump(self.check_port, self._check))
        await self._pump(self.item_port, self._packet)

    async def report_phase(self) -> None:
        """Flush the trace outputs."""
        self.flush()


__all__ = ["Trace", "COLUMNS", "HEADER", "format_row"]
