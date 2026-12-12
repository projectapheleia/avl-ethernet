// Copyright 2026 Apheleia
//
// Description:
// A PHY in loopback as the device under test on an MII (IEEE Std 802.3 Clause 22).
// It sources both clocks, as a PHY does (22.2.2.1, 22.2.2.2), and returns the transmit
// path on the receive path a few clock periods later (22.2.4.1.2). CRS follows the
// activity of either path and COL stays low, as on a full duplex link.

module mii_loopback_phy #(
    parameter int DELAY = 4            // clock periods from TXD to RXD
) (
    input  logic       clk,            // 25 MHz for 100 Mb/s, 2.5 MHz for 10 Mb/s

    output logic       tx_clk,
    input  logic [3:0] txd,
    input  logic       tx_en,
    input  logic       tx_er,
    output logic       rx_clk,
    output logic [3:0] rxd,
    output logic       rx_dv,
    output logic       rx_er,
    output logic       crs,
    output logic       col
);

    logic [5:0] pipe [DELAY];

    initial begin
        for (int i = 0; i < DELAY; i++) pipe[i] = '0;
    end

    assign tx_clk = clk;
    assign rx_clk = clk;

    always_ff @(posedge clk) begin
        pipe[0] <= {tx_er, tx_en, txd};
        for (int i = 1; i < DELAY; i++) begin
            pipe[i] <= pipe[i-1];
        end
    end

    assign {rx_er, rx_dv, rxd} = pipe[DELAY-1];

    assign crs = tx_en | rx_dv;
    assign col = 1'b0;

endmodule : mii_loopback_phy


module example_hdl();

    logic clk = 0;

    mii_if mii_if();

    mii_loopback_phy dut (
        .clk    (clk),
        .tx_clk (mii_if.tx_clk),
        .txd    (mii_if.txd),
        .tx_en  (mii_if.tx_en),
        .tx_er  (mii_if.tx_er),
        .rx_clk (mii_if.rx_clk),
        .rxd    (mii_if.rxd),
        .rx_dv  (mii_if.rx_dv),
        .rx_er  (mii_if.rx_er),
        .crs    (mii_if.crs),
        .col    (mii_if.col)
    );

endmodule : example_hdl
