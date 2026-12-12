// Copyright 2026 Apheleia
//
// Description:
// Protocol errors on a 32-bit XGMII, no DUT: the UVC MAC sends them and the checker reports them.

module example_hdl();
    xgmii_if #(.LANES(4)) xgmii_if();
endmodule : example_hdl
