# AVL-Ethernet - Apheleia Verification Library Ethernet Verification Component

AVL-Ethernet is a verification component (UVC) for the Ethernet media independent
interfaces of IEEE Std 802.3, written in Python on
[AVL](https://github.com/projectapheleia/avl) and [cocotb](https://docs.cocotb.org/).
One library serves every interface: a test sends and expects MAC frames, and the agent
encodes them for the interface it is connected to.

| Interface | Speeds | RTL interface |
|---|---|---|
| MII (Clause 22) | 10 Mb/s, 100 Mb/s | `mii_if` |
| GMII (Clause 35) | 1000 Mb/s | `gmii_if` |
| XGMII (Clause 46), 25GMII (Clause 106) | 2.5, 5, 10, 25 Gb/s | `xgmii_if #(.LANES(4))` or `(8)` |
| XLGMII / CGMII (Clause 81), 50GMII (Clause 132), 200GMII / 400GMII (Clause 117) | 40 to 400 Gb/s | `xgmii_if #(.LANES(8))` |
| 800GMII (Clause 170 of IEEE Std 802.3df-2024) | 800 Gb/s | `xgmii_if #(.LANES(8))` |

Its first purpose is the simplest integration of an Ethernet design: connect a MAC or a PHY
to one interface and check that it works:

| Device under test | UVC role | What the UVC does |
|---|---|---|
| MAC | `has_phy` | Acts as the PHY: drives frames, errors, PAUSE and link faults on the receive path |
| PHY, PCS or bridge | `has_mac` | Acts as the MAC and Reconciliation Sublayer: drives the transmit path, keeps the gap and the Deficit Idle Count, answers link faults, obeys PAUSE |
| Either | `has_monitor` (+ checker, scoreboard) | Passively decodes both directions, checks them against the standard with clause references, compares frames |

## Status

Alpha (0.1.0). Frames, all the interfaces above, the Deficit Idle Count, link fault
signaling, PAUSE flow control, error injection, coverage and a CSV trace. Sequences and the
scoreboard take their frames from pcap and pcapng capture files, and the trace writes them,
so stimulus and results open in Wireshark.
Full duplex only; see `doc/source/introduction/status.rst` for the limits.

## Installation

```bash
pip install avl-ethernet          # the library
pip install avl-ethernet[dev]     # with the tools for the documentation and linting
```

## Quick start

From a clone of the repository:

```bash
source avl-ethernet.sh       # creates .venv, installs avl-ethernet in editable mode
cd examples
make sim                     # runs every example with Verilator
```

A testbench instantiates one of the interfaces (from `avl-ethernet-get-verilog`), connects
it to the DUT, and configures an `avl_ethernet.Agent` through Factory variables:

```python
avl.Factory.set_variable("*.agent.hdl", dut.gmii_if)
avl.Factory.set_variable("*.agent.cfg.has_phy", True)     # DUT is a MAC
avl.Factory.set_variable("*.phy_seq.n_items", 20)         # 20 random frames to the DUT
```

## Layout

```
avl_ethernet/           the library (flat, private modules re-exported by __init__)
  rtl/avl_ethernet.sv   mii_if, gmii_if and xgmii_if
examples/               one directory per feature, each a runnable cocotb test
doc/                    Sphinx documentation
```

IEEE Std 802.3 is a licensed document and is not part of this repository. Rules and
tables carry the clause or table number they were taken from.
