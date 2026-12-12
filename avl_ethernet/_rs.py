# Copyright 2026 Apheleia
#
# Description:
# Apheleia Verification Library Ethernet Reconciliation Sublayer state: link fault signaling
# (IEEE Std 802.3 46.3.4, 81.3.4) and the PAUSE timer (Annex 31B).

"""Model the state a Reconciliation Sublayer and MAC Control keep about the link.

``LinkFault`` is the link fault signaling state diagram of Figure 46-11, stepped once per
received column. ``PauseTimer`` holds the time until which a station may not start data
frames. The MAC driver acts on both; the checker uses them to judge a DUT."""

from __future__ import annotations

from ._codec import FAULT_NAMES

OK = "ok"
"""link_fault = OK."""


class LinkFault:
    """The link fault signaling state diagram (Figure 46-11, Figure 81-11).

    ``status`` becomes a fault when four Sequence ordered sets of the same type have
    arrived with fewer than 128 columns between each pair, and returns to ``"ok"`` after 128
    columns without one."""

    def __init__(self) -> None:
        self.status = OK
        """link_fault: ``"ok"``, ``"local"``, ``"remote"`` or ``"link_interruption"``."""
        self.seq_cnt = 0
        """Sequence ordered sets of the same type received."""
        self.col_cnt = 0
        """Columns since the last fault ordered set."""
        self.last: int | None = None
        """Type of the last fault ordered set."""
        self._state = "INIT"

    def step(self, seq_type: int | None) -> bool:
        """Take one received column.

        :param seq_type: Lanes 1 to 3 of a Sequence ordered set in the column, or None when the
            column holds none. Types the standard reserves are not fault sequences.
        :return: Whether ``status`` changed."""
        before = self.status
        fault = seq_type in FAULT_NAMES
        if self._state == "INIT":
            if fault:
                self._count(seq_type)
        elif fault:
            if seq_type != self.last:
                self.seq_cnt = 0  # NEW_FAULT_TYPE
                self._count(seq_type)
            elif self._state == "COUNT" and self.seq_cnt < 3:
                self._count(seq_type)
            else:
                self._state = "FAULT"
                self.col_cnt = 0
                self.status = FAULT_NAMES[seq_type]
        else:
            self.col_cnt += 1
            if self.col_cnt > 127:
                self.reset()
        return self.status != before

    def _count(self, seq_type: int) -> None:
        self._state = "COUNT"
        self.seq_cnt += 1
        self.col_cnt = 0
        self.last = seq_type

    def reset(self) -> None:
        """Return to INIT: no fault, no ordered sets counted."""
        self._state = "INIT"
        self.seq_cnt = 0
        self.col_cnt = 0
        self.status = OK


class PauseTimer:
    """The pause_timer of the PAUSE receive operation (31B.3.3), kept as a time."""

    def __init__(self, quantum_ps: int) -> None:
        """Start with no pause in force.

        :param quantum_ps: One pause_quantum in ps."""
        self.quantum_ps = quantum_ps
        self.until_ps = 0
        """Time at which the pause in force ends; a time in the past means none."""
        self.received_ps: int | None = None
        """Time the PAUSE frame in force was received."""
        self.quanta = 0
        """pause_time of the PAUSE frame in force."""
        self.count = 0
        """PAUSE frames taken."""

    def pause(self, quanta: int, now_ps: int) -> None:
        """Take a PAUSE frame: a new pause_time replaces the one in force, and 0 ends it.

        :param quanta: pause_time in pause_quanta.
        :param now_ps: Time the frame was received, in ps."""
        self.count += 1
        self.received_ps = now_ps
        self.quanta = quanta
        self.until_ps = now_ps + quanta * self.quantum_ps

    def restart(self, now_ps: int) -> None:
        """Start the timer again from ``now_ps``: a PAUSE frame that arrives during a
        transmission takes effect when the transmission ends (Figure 31B-2).

        :param now_ps: Time the transmission in progress ended, in ps."""
        self.until_ps = now_ps + self.quanta * self.quantum_ps

    def paused(self, now_ps: int) -> bool:
        """Whether a pause is in force at ``now_ps``."""
        return now_ps < self.until_ps


__all__ = ["LinkFault", "PauseTimer", "OK"]
