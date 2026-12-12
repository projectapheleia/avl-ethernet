// Copyright 2026 Apheleia
//
// Description:
// 800GMII (800 Gb/s, 64-bit) loopback: one interface, no DUT. The UVC drives it from both sides.

module example_hdl();
    xgmii_if #(.LANES(8)) xgmii_if();
endmodule : example_hdl
