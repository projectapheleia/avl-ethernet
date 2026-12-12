# Copyright 2026 Apheleia
#
# Description:
# Apheleia Verification Library Ethernet verification component.

"""Provide the public API of the AVL Ethernet (IEEE Std 802.3) verification component.

``Agent`` and ``AgentCfg`` assemble and configure active drivers and passive
verification components for one media independent interface. The exported frame,
item and state classes also support custom sequences and analysis components."""

from ._agent import Agent
from ._agent_cfg import AgentCfg
from ._capture import CaptureWriter, Record, read_capture
from ._checker import RULES, Checker
from ._coverage import Coverage
from ._driver import Driver, MacDriver, PhyDriver
from ._frame import Frame, crc32, mac, mac_str
from ._interface import Interface
from ._item import BusEvent, SequenceItem
from ._monitor import Monitor
from ._rs import LinkFault, PauseTimer
from ._scoreboard import Scoreboard
from ._sequence import MacSequence, PhySequence, Sequence
from ._spec import Spec
from ._trace import Trace

# Add version
__version__: str = "0.1.0"

__all__ = [
    "Agent",
    "AgentCfg",
    "BusEvent",
    "CaptureWriter",
    "Checker",
    "Coverage",
    "Driver",
    "Frame",
    "Interface",
    "LinkFault",
    "MacDriver",
    "MacSequence",
    "Monitor",
    "PauseTimer",
    "PhyDriver",
    "PhySequence",
    "RULES",
    "Record",
    "Scoreboard",
    "Sequence",
    "SequenceItem",
    "Spec",
    "Trace",
    "crc32",
    "mac",
    "mac_str",
    "read_capture",
]
