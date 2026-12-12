// Copyright 2026 Apheleia
//
// Description:
// XGMII with a 64-bit data path (10 Gb/s, two columns per clock, Start in lane 0 or 4) loopback: one interface, no DUT. The UVC drives it from both sides.

module example_hdl();
    xgmii_if #(.LANES(8)) xgmii_if();
endmodule : example_hdl
