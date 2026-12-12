# Copyright 2026 Apheleia
#
# Description:
# Apheleia Verification Library Tools

"""Provide command-line utilities for integrating and inspecting the agent.

The Verilog-path command locates the packaged interface source for simulator
builds. The trace command selects rows of the CSV emitted by Trace and prints
them in time order."""

from __future__ import annotations

import argparse
import csv
from importlib.resources import files

from ._trace import HEADER, format_row


def get_verilog():
    """Print the path to the interfaces' SystemVerilog source, for use in a Makefile."""
    print(files("avl_ethernet.rtl").joinpath("avl_ethernet.sv"))


def trace():
    """``avl-ethernet-trace``: show parts of a trace CSV (``cfg.has_trace``) as text-log
    lines, in time order.

    * ``--dir tx|rx``: one direction only.
    * ``--txn N``: one packet, with its check and errors.
    * ``--errors``: each violation and mismatch, with the packet it concerns.
    * ``--events``: inter-frame events only.
    * ``--addr ADDRESS``: packets to or from a MAC address."""
    ap = argparse.ArgumentParser(prog="avl-ethernet-trace", description="Select rows of an avl-ethernet trace CSV.")
    ap.add_argument("tracefile")
    ap.add_argument("--dir", choices=("tx", "rx"), help="one direction only")
    ap.add_argument("--txn", action="append", default=[], help="a packet's number (the trace's txn column)")
    ap.add_argument("--errors", action="store_true", help="ERROR rows and mismatches, with their packets")
    ap.add_argument("--events", action="store_true", help="EVENT rows only")
    ap.add_argument("--addr", help="packets to or from this MAC address (01-80-C2-00-00-01)")
    a = ap.parse_args()
    with open(a.tracefile, newline="") as f:
        rows = list(csv.DictReader(f))

    def num(r):
        v = (r.get("txn") or "").strip()
        return v[:-2] if v.endswith(".0") else v

    sel = rows
    if a.dir:
        sel = [r for r in sel if r["dir"] in (a.dir, "")]
    if a.txn:
        want = {t.lstrip("#") for t in a.txn}
        sel = [r for r in sel if num(r) in want]
    if a.errors:
        bad = {num(r) for r in sel if r["event"] == "ERROR" or (r["event"] == "CHECK" and r["detail"] not in ("match", "not compared"))}
        sel = [r for r in sel if r["event"] == "ERROR" or (num(r) and num(r) in bad)]
    if a.events:
        sel = [r for r in sel if r["event"] == "EVENT"]
    if a.addr:
        addr = a.addr.replace(":", "-").upper()
        sel = [r for r in sel if addr in (r["dst"], r["src"])]
    print(HEADER)
    for r in sorted(sel, key=lambda r: int(float(r.get("time_ps") or 0))):
        print(format_row(r))
