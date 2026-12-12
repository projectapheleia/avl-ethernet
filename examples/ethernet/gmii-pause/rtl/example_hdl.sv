// Copyright 2026 Apheleia
//
// Description:
// PAUSE flow control on two GMII links, no DUT. On the first the UVC MAC obeys PAUSE
// frames; on the second it does not, to show what the checker reports.

module example_hdl();
    gmii_if obeys_if();
    gmii_if ignores_if();
endmodule : example_hdl
