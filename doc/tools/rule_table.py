# Copyright 2026 Apheleia
#
# Description:
# Render the checker's rule list (avl_ethernet.RULES) as the table the checker page includes.
# doc/source/conf.py runs it on every build, so the page always matches the code.
import os

from avl_ethernet import RULES

OUT = os.path.join(os.path.dirname(__file__), "..", "source", "components", "rules.inc")

# Examples that break each rule on purpose
EXAMPLES = {
    "PREAMBLE": "gmii-errors", "SFD": "gmii-errors", "MIN_FRAME": "gmii-errors", "MAX_FRAME": "gmii-errors",
    "FCS": "gmii-errors, gmii-dut-mac, xgmii-dut-mac", "LENGTH": "gmii-errors",
    "ERROR": "gmii-errors, xgmii-errors, mii-dut-phy, gmii-dut-mac, xgmii-dut-mac", "IPG": "gmii-errors, xgmii-errors",
    "DIC": "xgmii-errors", "START_LANE": "xgmii-errors", "CONTROL_IN_FRAME": "xgmii-errors",
    "SEQUENCE_RESERVED": "xgmii-errors", "LPI": "gmii-errors, xgmii-errors", "CARRIER_EXTEND": "gmii-errors",
    "MAC_CONTROL_SIZE": "gmii-errors", "PAUSE_DA": "gmii-errors", "PAUSE_RESPONSE": "gmii-pause",
    "RS_FAULT_TX": "xgmii-errors", "LINK_FAULT_RESPONSE": "xgmii-errors",
}


def render() -> str:
    lines = [".. list-table::", "   :header-rows: 1", "   :widths: 20 44 22 14", "",
             "   * - Rule", "     - What the standard requires", "     - IEEE Std 802.3-2022", "     - Broken on purpose in"]
    for name, (text, where) in RULES.items():
        lines += [f"   * - ``{name}``", f"     - {text[0].upper()}{text[1:]}", f"     - {where}",
                  f"     - {EXAMPLES.get(name, '')}"]
    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    with open(OUT, "w") as f:
        f.write(render())
