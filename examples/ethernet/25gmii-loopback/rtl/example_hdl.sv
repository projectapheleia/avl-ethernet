// Copyright 2026 Apheleia
//
// Description:
// 25GMII (25 Gb/s, 32-bit) loopback: one interface, no DUT. The UVC drives it from both sides.

module example_hdl();
    xgmii_if #(.LANES(4)) xgmii_if();
endmodule : example_hdl
