// Copyright 2026 Apheleia
//
// Description:
// Apheleia Verification Library Ethernet media independent interfaces (IEEE Std 802.3).
//
// One interface instance carries one MAC-to-PHY link, both directions:
//
//   mii_if    MII, 10 Mb/s and 100 Mb/s (Clause 22): 4-bit data, both clocks from the PHY
//   gmii_if   GMII, 1000 Mb/s (Clause 35): 8-bit data, GTX_CLK from the MAC, RX_CLK from the PHY
//   xgmii_if  XGMII and its faster relatives: LANES octets of data and one control bit per lane
//               LANES = 4  XGMII at 2.5, 5 and 10 Gb/s (Clause 46), 25GMII (Clause 106)
//               LANES = 8  XLGMII / CGMII (Clause 81), 50GMII (Clause 132), 200GMII / 400GMII
//                          (Clause 117), 800GMII (Clause 170); also a 64-bit XGMII or 25GMII,
//                          two columns per clock
//
// The transmit path (tx*) runs from the MAC (Reconciliation Sublayer) to the PHY, the receive
// path (rx*) from the PHY to the MAC. Every signal has one driver, so the interfaces simulate
// in any tool, Verilator included. There are no modports or clocking blocks.
//
// Simulators that do not show an interface's signals to cocotb (Icarus Verilog) compile the
// interfaces as modules with +define+AVL_ETHERNET_IF_AS_MODULE (examples/sim.mk sets it for
// SIM=icarus). Instantiation is the same; only interface ports are not available then.

`ifdef AVL_ETHERNET_IF_AS_MODULE
  `define AVL_ETHERNET_IF module
  `define AVL_ETHERNET_ENDIF endmodule
`else
  `define AVL_ETHERNET_IF interface
  `define AVL_ETHERNET_ENDIF endinterface
`endif

// Media Independent Interface (IEEE Std 802.3 Clause 22)
`AVL_ETHERNET_IF mii_if ();

    // Transmit path (MAC to PHY), synchronous to TX_CLK
    logic       tx_clk;    // from the PHY: 25 MHz at 100 Mb/s, 2.5 MHz at 10 Mb/s
    logic [3:0] txd;
    logic       tx_en;
    logic       tx_er;

    // Receive path (PHY to MAC), synchronous to RX_CLK
    logic       rx_clk;    // from the PHY
    logic [3:0] rxd;
    logic       rx_dv;
    logic       rx_er;

    // Carrier sense and collision (PHY to MAC, asynchronous)
    logic       crs;
    logic       col;

`ifdef AVL_ETHERNET_SVA
    // Optional pin-level assertions (define AVL_ETHERNET_SVA), for formal tools and simulators
    // that report SVA; the UVC's checker covers the same rules and many more.
    a_tx_known: assert property (@(posedge tx_clk) !$isunknown({tx_en, tx_er}))
        else $error("mii_if: X or Z on TX_EN / TX_ER");
    a_txd_known: assert property (@(posedge tx_clk) (tx_en || tx_er) |-> !$isunknown(txd))
        else $error("mii_if: X or Z on TXD with TX_EN or TX_ER asserted");
    a_rx_known: assert property (@(posedge rx_clk) !$isunknown({rx_dv, rx_er}))
        else $error("mii_if: X or Z on RX_DV / RX_ER");
    a_rxd_known: assert property (@(posedge rx_clk) (rx_dv || rx_er) |-> !$isunknown(rxd))
        else $error("mii_if: X or Z on RXD with RX_DV or RX_ER asserted");
`endif

`ifdef AVL_ETHERNET_IF_AS_MODULE
    // Icarus removes variables nothing in the design reads; keep the ones only cocotb drives
    wire avl_keep = ^{tx_clk, txd, tx_en, tx_er, rx_clk, rxd, rx_dv, rx_er, crs, col};
`endif

`AVL_ETHERNET_ENDIF : mii_if


// Gigabit Media Independent Interface (IEEE Std 802.3 Clause 35)
`AVL_ETHERNET_IF gmii_if ();

    // Transmit path (MAC to PHY), synchronous to GTX_CLK
    logic       gtx_clk;   // from the MAC: 125 MHz
    logic [7:0] txd;
    logic       tx_en;
    logic       tx_er;

    // Receive path (PHY to MAC), synchronous to RX_CLK
    logic       rx_clk;    // from the PHY: 125 MHz
    logic [7:0] rxd;
    logic       rx_dv;
    logic       rx_er;

    // Carrier sense and collision (PHY to MAC, asynchronous)
    logic       crs;
    logic       col;

`ifdef AVL_ETHERNET_SVA
    a_tx_known: assert property (@(posedge gtx_clk) !$isunknown({tx_en, tx_er}))
        else $error("gmii_if: X or Z on TX_EN / TX_ER");
    a_txd_known: assert property (@(posedge gtx_clk) (tx_en || tx_er) |-> !$isunknown(txd))
        else $error("gmii_if: X or Z on TXD with TX_EN or TX_ER asserted");
    a_rx_known: assert property (@(posedge rx_clk) !$isunknown({rx_dv, rx_er}))
        else $error("gmii_if: X or Z on RX_DV / RX_ER");
    a_rxd_known: assert property (@(posedge rx_clk) (rx_dv || rx_er) |-> !$isunknown(rxd))
        else $error("gmii_if: X or Z on RXD with RX_DV or RX_ER asserted");
`endif

`ifdef AVL_ETHERNET_IF_AS_MODULE
    wire avl_keep = ^{gtx_clk, txd, tx_en, tx_er, rx_clk, rxd, rx_dv, rx_er, crs, col};
`endif

`AVL_ETHERNET_ENDIF : gmii_if


// XGMII (Clause 46), 25GMII (Clause 106), XLGMII / CGMII (Clause 81), 50GMII (Clause 132),
// 200GMII / 400GMII (Clause 117) and 800GMII (Clause 170). Lane l is txd[8*l +: 8] with control bit txc[l]; lane 0 is
// the first octet of the column on the wire.
`AVL_ETHERNET_IF xgmii_if #(
    parameter int LANES = 4    // octets per transfer: 4 (32-bit data) or 8 (64-bit data)
);

    // Transmit path (MAC to PHY), synchronous to TX_CLK
    logic               tx_clk;   // from the MAC
    logic [8*LANES-1:0] txd;
    logic [LANES-1:0]   txc;

    // Receive path (PHY to MAC), synchronous to RX_CLK
    logic               rx_clk;   // from the PHY
    logic [8*LANES-1:0] rxd;
    logic [LANES-1:0]   rxc;

`ifdef AVL_ETHERNET_SVA
    a_tx_known: assert property (@(posedge tx_clk) !$isunknown({txc, txd}))
        else $error("xgmii_if: X or Z on TXC / TXD");
    a_rx_known: assert property (@(posedge rx_clk) !$isunknown({rxc, rxd}))
        else $error("xgmii_if: X or Z on RXC / RXD");
    // The falling edge carries a transfer too when the interface runs on both edges (46.3.1.1)
    a_tx_known_n: assert property (@(negedge tx_clk) !$isunknown({txc, txd}))
        else $error("xgmii_if: X or Z on TXC / TXD");
    a_rx_known_n: assert property (@(negedge rx_clk) !$isunknown({rxc, rxd}))
        else $error("xgmii_if: X or Z on RXC / RXD");
`endif

`ifdef AVL_ETHERNET_IF_AS_MODULE
    wire avl_keep = ^{tx_clk, txd, txc, rx_clk, rxd, rxc};
`endif

`AVL_ETHERNET_ENDIF : xgmii_if
