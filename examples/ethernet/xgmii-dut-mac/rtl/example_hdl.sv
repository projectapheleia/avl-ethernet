// Copyright 2026 Apheleia
//
// Description: Minimal 10 Gigabit Ethernet MAC with Reconciliation Sublayer and XGMII
// (IEEE Std 802.3 Clauses 3, 4 and 46), used as the device under test of the avl_ethernet XGMII
// example. It is a bring-up design, not a reference implementation: full duplex only, no
// padding, no pause, no LPI, no length checks, no statistics.
//
// XGMII here is single data rate: one 4-octet column per rising clock edge. Lane l of a column
// is txd[8*l +: 8] with control bit txc[l]; lane 0 is the first octet on the wire.

module eth_mac_xgmii (
    input  logic        clk,       // transmit clock, one column per rising edge
    input  logic        rst_n,     // asynchronous active-low reset

    // XGMII (46.3)
    output logic        tx_clk,
    output logic [31:0] txd,
    output logic [3:0]  txc,
    input  logic        rx_clk,
    input  logic [31:0] rxd,
    input  logic [3:0]  rxc,

    // Transmit client (clk): destination address to end of MAC client data, no FCS
    input  logic        tx_valid,
    input  logic [31:0] tx_data,   // tx_data[7:0] is the first octet on the wire
    input  logic [3:0]  tx_keep,   // valid octets of the last word, low lanes first
    input  logic        tx_last,
    output logic        tx_ready,

    // Receive client (rx_clk): destination address through FCS
    output logic        rx_valid,
    output logic [31:0] rx_data,
    output logic [3:0]  rx_keep,
    output logic        rx_last,
    output logic        rx_error,  // with rx_last: FCS wrong or control character in the frame

    // Link fault status (rx_clk): 0 OK, 1 Local Fault, 2 Remote Fault
    output logic [1:0]  link_fault
);

    // Control characters (Tables 46-3 and 46-4) and Sequence ordered sets (Table 46-5)
    localparam logic [7:0]  IDLE      = 8'h07;
    localparam logic [7:0]  SEQUENCE  = 8'h9C;
    localparam logic [7:0]  START     = 8'hFB;
    localparam logic [7:0]  TERMINATE = 8'hFD;
    localparam logic [7:0]  ERROR     = 8'hFE;
    localparam logic [7:0]  PREAMBLE  = 8'h55;
    localparam logic [7:0]  SFD       = 8'hD5;

    localparam logic [31:0] COL_IDLE         = {4{IDLE}};
    localparam logic [31:0] COL_ERROR        = {4{ERROR}};
    localparam logic [31:0] COL_START        = {{3{PREAMBLE}}, START};
    localparam logic [31:0] COL_SFD          = {SFD, {3{PREAMBLE}}};
    localparam logic [31:0] COL_LOCAL_FAULT  = {8'h01, 8'h00, 8'h00, SEQUENCE};
    localparam logic [31:0] COL_REMOTE_FAULT = {8'h02, 8'h00, 8'h00, SEQUENCE};

    localparam logic [1:0]  FAULT_OK     = 2'd0;
    localparam logic [1:0]  FAULT_LOCAL  = 2'd1;
    localparam logic [1:0]  FAULT_REMOTE = 2'd2;

    // CRC-32 (3.2.9), kept bit-reflected so that each octet enters least significant bit first
    // (3.3). The FCS is the complement of the register and goes out least significant octet
    // first, which puts the x^31 term first on the wire.
    localparam logic [31:0] CRC_INIT    = 32'hFFFF_FFFF;
    localparam logic [31:0] CRC_POLY    = 32'hEDB8_8320;
    localparam logic [31:0] CRC_RESIDUE = 32'hDEBB_20E3;   // register after a good frame and FCS

    // CRC over the first n octets (0 to 4) of a column
    function automatic logic [31:0] crc32_col(input logic [31:0] crc, input logic [31:0] data,
                                              input logic [2:0] n);
        logic [31:0] c;
        c = crc;
        for (int i = 0; i < 4; i++) begin
            if (i < int'(n)) begin
                c[7:0] ^= data[8*i +: 8];
                for (int b = 0; b < 8; b++) begin
                    c = c[0] ? (c >> 1) ^ CRC_POLY : (c >> 1);
                end
            end
        end
        return c;
    endfunction

    // Number of octets in a keep mask (ones in the low lanes)
    function automatic logic [2:0] keep_count(input logic [3:0] keep);
        return keep[3] ? 3'd4 : keep[2] ? 3'd3 : keep[1] ? 3'd2 : keep[0] ? 3'd1 : 3'd0;
    endfunction

    // =========================================================================================
    // Transmit (clk domain)
    // =========================================================================================

    assign tx_clk = clk;

    // Link fault status from the receive domain. Both clocks have the same frequency in this
    // example, so two flops are enough.
    logic [1:0] fault_meta, fault_tx;

    always_ff @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            fault_meta <= FAULT_OK;
            fault_tx   <= FAULT_OK;
        end else begin
            fault_meta <= link_fault;
            fault_tx   <= fault_meta;
        end
    end

    typedef enum logic [2:0] {
        TX_IDLE,   // inter-frame: Idle or Remote Fault columns, or the Start column
        TX_SFD,    // second preamble column, SFD in lane 3
        TX_DATA,   // client data; the last word is completed with the first FCS octets
        TX_FCS,    // the remaining FCS octets, then Terminate if there is a free lane
        TX_TERM    // Terminate in lane 0 after a column that the FCS filled
    } tx_state_e;

    tx_state_e   tx_state;
    logic [31:0] tx_crc;
    logic [31:0] tx_fcs_rem;   // FCS octets still to send, in the low lanes
    logic [2:0]  tx_fcs_cnt;   // how many: 1 to 4
    logic [1:0]  tx_dic;       // Deficit Idle Count, 0 to 3 (46.3.1.4)
    logic [1:0]  tx_ipg_cols;  // whole Idle columns still owed before the next Start

    // The last client word and the FCS as one run of octets
    logic [2:0]  tx_n;
    logic [31:0] tx_crc_next;
    logic [63:0] tx_tail;

    always_comb begin
        tx_n        = tx_last ? keep_count(tx_keep) : 3'd4;
        tx_crc_next = crc32_col(tx_crc, tx_data, tx_n);
        tx_tail     = '0;
        for (int i = 0; i < 4; i++) begin
            if (i < int'(tx_n)) tx_tail[8*i +: 8] = tx_data[8*i +: 8];
        end
        tx_tail |= {32'h0, ~tx_crc_next} << (8 * tx_n);
    end

    // Remaining FCS octets, Terminate in the next lane, Idle after it
    logic [31:0] tx_fcs_col;
    logic [3:0]  tx_fcs_ctl;

    always_comb begin
        for (int i = 0; i < 4; i++) begin
            tx_fcs_ctl[i]        = (i >= int'(tx_fcs_cnt));
            tx_fcs_col[8*i +: 8] = (i <  int'(tx_fcs_cnt)) ? tx_fcs_rem[8*i +: 8] :
                                   (i == int'(tx_fcs_cnt)) ? TERMINATE : IDLE;
        end
    end

    assign tx_ready = (tx_state == TX_DATA);

    // Inter-packet gap (4.4.2: 96 bits) with Start kept in lane 0 by method 2 of 46.3.1.4.
    // With Terminate in lane t the gap is (4 - t) + 4 * columns octets. Deleting t Idles gives
    // two Idle columns (gap 12 - t) and adds t to the DIC; when that would take the DIC past
    // three, 4 - t Idles are inserted instead (three columns, gap 16 - t) and taken off the DIC.
    task automatic tx_end_of_frame(input logic [1:0] term_lane);
        if ({1'b0, tx_dic} + {1'b0, term_lane} <= 3'd3) begin
            tx_dic      <= tx_dic + term_lane;
            tx_ipg_cols <= 2'd2;
        end else begin
            tx_dic      <= tx_dic + term_lane;   // modulo 4: the same as subtracting 4 - t
            tx_ipg_cols <= 2'd3;
        end
    endtask

    always_ff @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            tx_state    <= TX_IDLE;
            txd         <= COL_IDLE;
            txc         <= 4'hF;
            tx_crc      <= CRC_INIT;
            tx_fcs_rem  <= '0;
            tx_fcs_cnt  <= '0;
            tx_dic      <= '0;
            tx_ipg_cols <= '0;
        end else begin
            unique case (tx_state)
                TX_IDLE: begin
                    // 46.3.4: Remote Fault ordered sets while the link fault is Local Fault,
                    // Idle otherwise; frames start only while the link is OK.
                    txd    <= (fault_tx == FAULT_LOCAL) ? COL_REMOTE_FAULT : COL_IDLE;
                    txc    <= (fault_tx == FAULT_LOCAL) ? 4'h1 : 4'hF;
                    tx_crc <= CRC_INIT;
                    if (tx_ipg_cols != 2'd0) begin
                        tx_ipg_cols <= tx_ipg_cols - 2'd1;
                    end else if (tx_valid && fault_tx == FAULT_OK) begin
                        txd      <= COL_START;
                        txc      <= 4'h1;
                        tx_state <= TX_SFD;
                    end
                end

                TX_SFD: begin
                    txd      <= COL_SFD;
                    txc      <= 4'h0;
                    tx_state <= TX_DATA;
                end

                TX_DATA: begin
                    if (!tx_valid) begin
                        // The client broke its contract (a gap inside a frame): corrupt the
                        // frame with Error control characters (46.3.3.2) until it resumes.
                        txd <= COL_ERROR;
                        txc <= 4'hF;
                    end else begin
                        txd    <= tx_tail[31:0];
                        txc    <= 4'h0;
                        tx_crc <= tx_crc_next;
                        if (tx_last) begin
                            tx_fcs_rem <= tx_tail[63:32];
                            tx_fcs_cnt <= tx_n;
                            tx_state   <= TX_FCS;
                        end
                    end
                end

                TX_FCS: begin
                    txd <= tx_fcs_col;
                    txc <= tx_fcs_ctl;
                    if (tx_fcs_cnt == 3'd4) begin
                        tx_state <= TX_TERM;
                    end else begin
                        tx_end_of_frame(tx_fcs_cnt[1:0]);
                        tx_state <= TX_IDLE;
                    end
                end

                TX_TERM: begin
                    txd <= {{3{IDLE}}, TERMINATE};
                    txc <= 4'hF;
                    tx_end_of_frame(2'd0);
                    tx_state <= TX_IDLE;
                end

                default: tx_state <= TX_IDLE;
            endcase
        end
    end

    // =========================================================================================
    // Receive (rx_clk domain)
    // =========================================================================================

    // Column decode. The data octets of a column are those before the first control character
    // that is not Error. Terminate ends the frame cleanly; any other control character ends it
    // with an error, and an Error character is passed on as an octet with the error recorded
    // (46.3.3.1).
    logic       rx_start;      // Start in lane 0, data in the other lanes (46.3.3.3)
    logic       rx_sfd;        // second preamble column, SFD in lane 3
    logic [2:0] rx_n;          // data octets in this column
    logic       rx_end;        // the frame ends in this column
    logic       rx_bad;        // a control character other than Terminate is in the frame
    logic [3:0] rx_n_keep;

    always_comb begin
        rx_start = (rxc == 4'h1) && (rxd[7:0] == START);
        rx_sfd   = (rxc == 4'h0) && (rxd[31:24] == SFD);
        rx_n     = 3'd4;
        rx_end   = 1'b0;
        rx_bad   = 1'b0;
        for (int i = 0; i < 4; i++) begin
            if (rxc[i] && !rx_end) begin
                if (rxd[8*i +: 8] == ERROR) begin
                    rx_bad = 1'b1;
                end else begin
                    rx_n   = 3'(i);
                    rx_end = 1'b1;
                    rx_bad = rx_bad | (rxd[8*i +: 8] != TERMINATE);
                end
            end
        end
        rx_n_keep = 4'hF >> (3'd4 - rx_n);
    end

    typedef enum logic [1:0] {
        RX_IDLE,   // waiting for Start
        RX_SFD,    // waiting for the column with the SFD
        RX_DATA    // frame octets until Terminate
    } rx_state_e;

    rx_state_e   rx_state;
    logic [31:0] rx_crc;
    logic        rx_err_seen;

    // One column is held back, because a Terminate in lane 0 makes the column before it the
    // last word of the frame.
    logic        hold_valid;
    logic [31:0] hold_data;
    logic [3:0]  hold_keep;
    logic        hold_last;

    always_ff @(posedge rx_clk or negedge rst_n) begin
        if (!rst_n) begin
            rx_state    <= RX_IDLE;
            rx_crc      <= CRC_INIT;
            rx_err_seen <= 1'b0;
            hold_valid  <= 1'b0;
            hold_data   <= '0;
            hold_keep   <= '0;
            hold_last   <= 1'b0;
            rx_valid    <= 1'b0;
            rx_data     <= '0;
            rx_keep     <= '0;
            rx_last     <= 1'b0;
            rx_error    <= 1'b0;
        end else begin
            // The held column goes to the client. The CRC register already covers it.
            rx_valid   <= hold_valid;
            rx_last    <= hold_valid && hold_last;
            rx_error   <= hold_valid && hold_last && (rx_err_seen || rx_crc != CRC_RESIDUE);
            hold_valid <= 1'b0;
            if (hold_valid) begin
                rx_data <= hold_data;
                rx_keep <= hold_keep;
            end

            unique case (rx_state)
                RX_IDLE: begin
                    if (rx_start) rx_state <= RX_SFD;
                end

                RX_SFD: begin
                    rx_crc      <= CRC_INIT;
                    rx_err_seen <= 1'b0;
                    if (rx_sfd)        rx_state <= RX_DATA;
                    else if (rx_start) rx_state <= RX_SFD;
                    else               rx_state <= RX_IDLE;
                end

                RX_DATA: begin
                    rx_err_seen <= rx_err_seen | rx_bad;
                    if (rx_n != 3'd0) begin
                        hold_valid <= 1'b1;
                        hold_keep  <= rx_n_keep;
                        hold_last  <= rx_end;
                        rx_crc     <= crc32_col(rx_crc, rxd, rx_n);
                        for (int i = 0; i < 4; i++) begin
                            hold_data[8*i +: 8] <= rx_n_keep[i] ? rxd[8*i +: 8] : 8'h00;
                        end
                    end else if (hold_valid) begin
                        // The frame ended in lane 0: the held column is its last word.
                        rx_last  <= 1'b1;
                        rx_error <= rx_err_seen || rx_bad || rx_crc != CRC_RESIDUE;
                    end
                    if (rx_end && rx_start) rx_state <= RX_SFD;
                    else if (rx_end)        rx_state <= RX_IDLE;
                end

                default: rx_state <= RX_IDLE;
            endcase
        end
    end

    // =========================================================================================
    // Link fault signaling (46.3.4, Figure 46-11), rx_clk domain
    // =========================================================================================

    // Local Fault and Remote Fault are detected. Link Interruption is optional and is not.
    logic       fault_seq;
    logic [1:0] seq_type;

    always_comb begin
        fault_seq = (rxc == 4'h1) && (rxd == COL_LOCAL_FAULT || rxd == COL_REMOTE_FAULT);
        seq_type  = (rxd == COL_LOCAL_FAULT) ? FAULT_LOCAL : FAULT_REMOTE;
    end

    typedef enum logic [1:0] {LF_INIT, LF_COUNT, LF_FAULT} lf_state_e;

    lf_state_e  lf_state;
    logic [1:0] seq_cnt;         // matching ordered sets received, 1 to 3, in LF_COUNT
    logic [6:0] col_cnt;         // columns since the last ordered set
    logic [1:0] last_seq_type;

    always_ff @(posedge rx_clk or negedge rst_n) begin
        if (!rst_n) begin
            lf_state      <= LF_INIT;
            seq_cnt       <= '0;
            col_cnt       <= '0;
            last_seq_type <= FAULT_OK;
            link_fault    <= FAULT_OK;
        end else if (fault_seq) begin
            col_cnt       <= '0;
            last_seq_type <= seq_type;
            if (lf_state == LF_INIT || seq_type != last_seq_type) begin
                // INIT to COUNT, or NEW_FAULT_TYPE to COUNT: this is the first of its type.
                // link_fault keeps its value until four of the new type have arrived.
                lf_state <= LF_COUNT;
                seq_cnt  <= 2'd1;
            end else if (lf_state == LF_COUNT) begin
                if (seq_cnt < 2'd3) begin
                    seq_cnt <= seq_cnt + 2'd1;
                end else begin
                    lf_state   <= LF_FAULT;      // the fourth matching ordered set
                    link_fault <= seq_type;
                end
            end
        end else if (lf_state != LF_INIT) begin
            if (col_cnt == 7'd127) begin         // the 128th column without an ordered set
                lf_state   <= LF_INIT;
                seq_cnt    <= '0;
                link_fault <= FAULT_OK;
            end else begin
                col_cnt <= col_cnt + 7'd1;
            end
        end
    end

endmodule : eth_mac_xgmii


// Example top level: the MAC connected to an XGMII interface. The cocotb test drives clk,
// rst_n and the transmit client; the avl_ethernet agent is the PHY side of the interface.
module example_hdl;

    logic        clk   = 0;
    logic        rst_n = 0;

    // Transmit client
    logic        tx_valid = 0;
    logic [31:0] tx_data  = '0;
    logic [3:0]  tx_keep  = '0;
    logic        tx_last  = 0;
    logic        tx_ready;

    // Receive client
    logic        rx_valid;
    logic [31:0] rx_data;
    logic [3:0]  rx_keep;
    logic        rx_last;
    logic        rx_error;

    logic [1:0]  link_fault;

    xgmii_if #(.LANES(4)) xgmii_if();

    eth_mac_xgmii dut (
        .clk        (clk),
        .rst_n      (rst_n),
        .tx_clk     (xgmii_if.tx_clk),
        .txd        (xgmii_if.txd),
        .txc        (xgmii_if.txc),
        .rx_clk     (xgmii_if.rx_clk),
        .rxd        (xgmii_if.rxd),
        .rxc        (xgmii_if.rxc),
        .tx_valid   (tx_valid),
        .tx_data    (tx_data),
        .tx_keep    (tx_keep),
        .tx_last    (tx_last),
        .tx_ready   (tx_ready),
        .rx_valid   (rx_valid),
        .rx_data    (rx_data),
        .rx_keep    (rx_keep),
        .rx_last    (rx_last),
        .rx_error   (rx_error),
        .link_fault (link_fault)
    );

endmodule : example_hdl
