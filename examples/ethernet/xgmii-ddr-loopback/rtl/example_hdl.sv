// Copyright 2026 Apheleia
//
// Description:
// XGMII as Clause 46 clocks it (10 Gb/s, a column on each edge of a 156.25 MHz clock) loopback: one interface, no DUT. The UVC drives it from both sides.

module example_hdl();
    xgmii_if #(.LANES(4)) xgmii_if();
endmodule : example_hdl
