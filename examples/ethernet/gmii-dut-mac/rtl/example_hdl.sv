// Copyright 2026 Apheleia
//
// Description:
// Minimal full-duplex Gigabit Ethernet MAC with a GMII (IEEE Std 802.3 Clauses 3, 4 and 35),
// used as the device under test of the gmii-dut-mac example. It is a minimal bring-up design,
// not a reference implementation: no half duplex, carrier extension, flow control, address
// filtering, length checks or statistics. The transmit client must give a frame without a
// pause: there is no underrun handling.
//
// Transmit (clk domain): the client gives the frame from the destination address to the end of
// the MAC client data, one octet per cycle with tx_valid && tx_ready, tx_last on the last one.
// The MAC adds the preamble, the SFD, the pad and the FCS, and keeps the inter-packet gap.
//
// Receive (rx_clk domain): the MAC removes the preamble and the SFD and gives the client every
// octet from the destination address through the FCS. rx_last marks the last octet; rx_error is
// valid with it and reports a wrong FCS or RX_ER during the frame.

module eth_mac_gmii (
    input  logic       clk,        // 125 MHz transmit clock
    input  logic       rst_n,      // asynchronous, active low

    // GMII (35.2.2)
    output logic       gtx_clk,
    output logic [7:0] txd,
    output logic       tx_en,
    output logic       tx_er,
    input  logic       rx_clk,
    input  logic [7:0] rxd,
    input  logic       rx_dv,
    input  logic       rx_er,

    // Transmit client (clk domain)
    input  logic       tx_valid,
    input  logic [7:0] tx_data,
    input  logic       tx_last,
    output logic       tx_ready,

    // Receive client (rx_clk domain)
    output logic       rx_valid,
    output logic [7:0] rx_data,
    output logic       rx_last,
    output logic       rx_error
);

    localparam logic [7:0]  PREAMBLE     = 8'h55;          // 3.2.1, first bit on the wire is 1
    localparam logic [7:0]  SFD          = 8'hD5;          // 3.2.2
    localparam logic [3:0]  SFD_INDEX    = 4'd7;           // 7 preamble octets, then the SFD
    localparam logic [5:0]  MIN_NO_FCS   = 6'd60;          // minFrameSize less the FCS (4.4.2)
    localparam logic [3:0]  IPG_OCTETS   = 4'd12;          // interPacketGap, 96 bit times (4.4.2)
    localparam logic [31:0] CRC_INIT     = 32'hFFFF_FFFF;  // complements the first 32 bits
    localparam logic [31:0] CRC_RESIDUE  = 32'hDEBB_20E3;  // register value after a good FCS

    // CRC-32 of 3.2.9, one octet per call. Each octet goes on the wire least significant bit
    // first (3.3), so the register is kept bit-reversed: bit 0 holds the x^31 term and the
    // generator polynomial 0x04C11DB7 appears reversed as 0xEDB88320. The FCS is the complement
    // of the register and x^31 goes first, which in this form is octet [7:0] first.
    function automatic logic [31:0] crc32_octet(input logic [31:0] crc, input logic [7:0] data);
        logic [31:0] c;
        c = crc ^ {24'd0, data};
        for (int i = 0; i < 8; i++) begin
            c = c[0] ? ((c >> 1) ^ 32'hEDB8_8320) : (c >> 1);
        end
        return c;
    endfunction

    // ------------------------------------------------------------------------------------------
    // Transmit
    // ------------------------------------------------------------------------------------------

    typedef enum logic [2:0] {
        TX_IDLE,       // waiting for the client
        TX_PREAMBLE,   // 7 preamble octets and the SFD
        TX_DATA,       // client octets
        TX_PAD,        // zero octets up to 60 (3.2.8)
        TX_FCS,        // 4 FCS octets (3.2.9)
        TX_IPG         // inter-packet gap (4.2.3.2.2)
    } tx_state_e;

    tx_state_e   tx_state;
    logic [3:0]  tx_cnt;    // octet index within the preamble, the FCS and the gap
    logic [5:0]  tx_len;    // octets sent after the SFD, saturating at 59
    logic [31:0] tx_crc;
    logic [31:0] tx_fcs;

    assign gtx_clk  = clk;                    // GTX_CLK comes from the MAC (35.2.2.1)
    assign tx_er    = 1'b0;                   // no transmit error propagation
    assign tx_ready = (tx_state == TX_DATA);
    assign tx_fcs   = ~tx_crc;

    always_ff @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            tx_state <= TX_IDLE;
            tx_cnt   <= '0;
            tx_len   <= '0;
            tx_crc   <= CRC_INIT;
            txd      <= '0;
            tx_en    <= 1'b0;
        end else begin
            unique case (tx_state)
                TX_IDLE: begin
                    tx_cnt <= '0;
                    if (tx_valid) tx_state <= TX_PREAMBLE;
                end

                TX_PREAMBLE: begin
                    tx_en  <= 1'b1;
                    txd    <= (tx_cnt == SFD_INDEX) ? SFD : PREAMBLE;
                    tx_cnt <= tx_cnt + 4'd1;
                    tx_len <= '0;
                    tx_crc <= CRC_INIT;
                    if (tx_cnt == SFD_INDEX) tx_state <= TX_DATA;
                end

                TX_DATA: begin
                    tx_cnt <= '0;
                    if (tx_valid) begin
                        txd    <= tx_data;
                        tx_crc <= crc32_octet(tx_crc, tx_data);
                        if (tx_len != MIN_NO_FCS - 6'd1) tx_len <= tx_len + 6'd1;
                        if (tx_last) begin
                            if (tx_len < MIN_NO_FCS - 6'd1) tx_state <= TX_PAD;
                            else                            tx_state <= TX_FCS;
                        end
                    end else begin
                        // The client broke the no-gap rule: end the packet here, without an FCS,
                        // so that the receiver discards it.
                        tx_en    <= 1'b0;
                        tx_state <= TX_IPG;
                    end
                end

                TX_PAD: begin
                    txd    <= 8'h00;
                    tx_crc <= crc32_octet(tx_crc, 8'h00);
                    tx_len <= tx_len + 6'd1;
                    if (tx_len == MIN_NO_FCS - 6'd1) tx_state <= TX_FCS;
                end

                TX_FCS: begin
                    txd    <= tx_fcs[8*tx_cnt[1:0] +: 8];
                    tx_cnt <= tx_cnt + 4'd1;
                    if (tx_cnt == 4'd3) begin
                        tx_cnt   <= '0;
                        tx_state <= TX_IPG;
                    end
                end

                TX_IPG: begin
                    // TX_EN is low for the cycles spent here and for one more in TX_IDLE, so
                    // leave after IPG_OCTETS - 1 cycles for a gap of at least IPG_OCTETS.
                    tx_en  <= 1'b0;
                    tx_cnt <= tx_cnt + 4'd1;
                    if (tx_cnt == IPG_OCTETS - 4'd2) tx_state <= TX_IDLE;
                end

                default: begin
                    tx_en    <= 1'b0;
                    tx_state <= TX_IDLE;
                end
            endcase
        end
    end

    // ------------------------------------------------------------------------------------------
    // Receive
    // ------------------------------------------------------------------------------------------

    typedef enum logic [1:0] {
        RX_SKIP,       // after reset: wait for the end of a packet already in progress
        RX_IDLE,       // RX_DV low
        RX_PREAMBLE,   // RX_DV high, waiting for the SFD (35.2.3.2.1)
        RX_DATA        // octets after the SFD, until RX_DV falls
    } rx_state_e;

    rx_state_e   rx_state;
    logic [7:0]  rx_hold;       // the most recent octet, kept until the next one or the end
    logic        rx_hold_vld;
    logic [31:0] rx_crc;        // covers every octet up to and including rx_hold
    logic        rx_er_seen;    // RX_ER with RX_DV at any point of the packet (35.2.2.9)
    logic        rx_start;

    // A packet starts with RX_DV. The preamble may be any length, or absent: only the SFD is
    // needed, and it may be the first octet.
    assign rx_start = rx_dv && (rxd == SFD);

    always_ff @(posedge rx_clk or negedge rst_n) begin
        if (!rst_n) begin
            rx_state    <= RX_SKIP;
            rx_hold     <= '0;
            rx_hold_vld <= 1'b0;
            rx_crc      <= CRC_INIT;
            rx_er_seen  <= 1'b0;
            rx_valid    <= 1'b0;
            rx_data     <= '0;
            rx_last     <= 1'b0;
            rx_error    <= 1'b0;
        end else begin
            // Client outputs: the held octet leaves when the next one arrives or RX_DV falls
            rx_valid <= rx_hold_vld;
            rx_data  <= rx_hold;
            rx_last  <= rx_hold_vld && !rx_dv;
            rx_error <= rx_hold_vld && !rx_dv && (rx_er_seen || (rx_crc != CRC_RESIDUE));

            rx_hold_vld <= 1'b0;
            if (rx_dv && rx_er) rx_er_seen <= 1'b1;

            unique case (rx_state)
                RX_SKIP: begin
                    if (!rx_dv) rx_state <= RX_IDLE;
                end

                RX_IDLE: begin
                    rx_crc     <= CRC_INIT;
                    rx_er_seen <= rx_dv && rx_er;
                    if (rx_start)   rx_state <= RX_DATA;
                    else if (rx_dv) rx_state <= RX_PREAMBLE;
                end

                RX_PREAMBLE: begin
                    if (!rx_dv)        rx_state <= RX_IDLE;
                    else if (rx_start) rx_state <= RX_DATA;
                end

                RX_DATA: begin
                    if (rx_dv) begin
                        rx_hold     <= rxd;
                        rx_hold_vld <= 1'b1;
                        rx_crc      <= crc32_octet(rx_crc, rxd);
                    end else begin
                        rx_state <= RX_IDLE;
                    end
                end

                default: rx_state <= RX_SKIP;
            endcase
        end
    end

endmodule : eth_mac_gmii


// Top level of the example: the MAC and one GMII. The cocotb test drives clk, rst_n and the
// transmit client, and the verification component drives the receive side of the interface.
module example_hdl ();

    logic       clk   = 0;
    logic       rst_n = 0;

    // Transmit client
    logic       tx_valid = 0;
    logic [7:0] tx_data  = 0;
    logic       tx_last  = 0;
    logic       tx_ready;

    // Receive client
    logic       rx_valid;
    logic [7:0] rx_data;
    logic       rx_last;
    logic       rx_error;

    gmii_if gmii_if ();

    eth_mac_gmii dut (
        .clk      (clk),
        .rst_n    (rst_n),
        .gtx_clk  (gmii_if.gtx_clk),
        .txd      (gmii_if.txd),
        .tx_en    (gmii_if.tx_en),
        .tx_er    (gmii_if.tx_er),
        .rx_clk   (gmii_if.rx_clk),
        .rxd      (gmii_if.rxd),
        .rx_dv    (gmii_if.rx_dv),
        .rx_er    (gmii_if.rx_er),
        .tx_valid (tx_valid),
        .tx_data  (tx_data),
        .tx_last  (tx_last),
        .tx_ready (tx_ready),
        .rx_valid (rx_valid),
        .rx_data  (rx_data),
        .rx_last  (rx_last),
        .rx_error (rx_error)
    );

endmodule : example_hdl
