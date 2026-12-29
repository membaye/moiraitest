/* SPDX-License-Identifier: Apache-2.0
 *
 * Host port: SPI target, mode 0, SCK at most clk/8.
 * First byte {write, addr[6:0]}, then data bytes.  Multi-byte values are sent
 * most significant byte first.
 *
 *   write 00 control: bit0 kill all threads, drop a start that is waiting and empty the FIFOs, bit1 clear flags,
 *                     bit2 arm the trace, bit3 freeze it, bit4 empty it
 *         01 latency   02 open-drain mask for uio
 *         04 start a thread: {5'b0, frame[1:0], pc[8]}, pc[7:0]
 *         05 trace setup: pin mask (2), drive mask (2), mode {mark, fifo, wrap},
 *                         first word of the ring (2), records kept after a freeze (2)
 *         06 trace read pointer (2)
 *         08 program memory: address (2), then 32-bit words
 *         09 data memory: 32-bit words at the memory address, which then advances
 *         0A memory address (2)
 *         10+c  FIFO c
 *   read  00 ID (4E)   01 flags {late, no free thread, trace full, any thread, sig[3:0]}
 *         02/03 thread active mask
 *         06 trace: write pointer (2), read pointer (2),
 *                   {write lost, word not ready, frozen, triggered, edge lost, full}
 *         07 largest lag seen
 *         09 data memory: 32-bit words at the memory address, which then advances
 *         1C+c FIFO c bytes free
 *
 * A memory word is taken whole in the cycle its first bit is sent.  When its second byte begins, the word
 * counts as read and the next one is asked for, which gives that one three byte times to arrive.  The
 * memory port serves the trace and the threads first; if a word had not arrived when it was taken, the
 * port sends what it has and raises "word not ready", which stays up until the memory address is set
 * again or the flags are cleared.  So a read is either right or flagged.
 *
 * Writes are taken as the chip finds time: a program word in a cycle without a fetch, a data word when the
 * memory port is free, a thread start when a thread is free, a FIFO byte if the FIFO has room.  Whatever
 * the host sends on top of something not yet taken, or into a full FIFO, cannot be kept, and raises "write
 * lost", which stays up until the flags are cleared.  So nothing the host sends is dropped in silence.
 */
`default_nettype none
module moirai_host #(parameter FIFO_AW = 4) (
    input  wire        clk, rst_n,
    input  wire        sck, csn, mosi,          // already synchronised
    output wire        miso,
    output reg         kill_all, clr_flags,
    output reg  [4:0]  cfg_lat,
    output reg  [7:0]  cfg_od,
    output reg         spawn_req,
    output reg  [8:0]  spawn_pc,
    output reg  [1:0]  spawn_frame,
    input  wire        spawn_ack,
    output reg         mw_req,
    output reg  [8:0]  mw_addr,
    output reg  [31:0] mw_data,                 // also the word for a data memory write
    input  wire        mw_ack,
    output reg  [3:0]  tx_push,
    output reg  [7:0]  tx_din,
    input  wire [19:0] tx_level,
    input  wire [3:0]  tx_full,
    output reg  [15:0] cfg_maska, cfg_maskb,
    output reg         cfg_wrap, cfg_det, cfg_mark,
    output reg  [8:0]  cfg_split, cfg_post,
    output reg         h_reset, h_arm, h_freeze, h_rp_set, h_addr_set, h_next,
    output reg  [8:0]  h_ptr,
    output reg         h_wr,
    input  wire        h_wr_ack,
    input  wire [31:0] h_q,
    input  wire        h_qv,
    input  wire [8:0]  wp, rp,
    input  wire [3:0]  tstat,
    output wire        hflag,                   // "word not ready" or "write lost" is up
    input  wire [7:0]  flags,
    input  wire [15:0] active,
    input  wire [4:0]  max_lag
);
  reg        sck_q;
  wire       rise = sck & ~sck_q, fall = ~sck & sck_q;
  reg  [2:0] bitn;
  reg  [6:0] sh;
  reg        have_cmd;
  reg  [7:0] cmd;
  reg  [3:0] idx;                 // data bytes since the command
  reg  [7:0] so;
  reg        ph;                  // top bit of a 9-bit value, sent first
  reg  [8:0] s_wp, s_rp;          // pointers as they were when the read began
  reg  [5:0] s_st;
  reg [23:0] hold;                // the rest of the memory word whose first byte is being sent
  reg        hv;                  // that word had arrived when it was taken
  reg        stale;               // a memory word was sent before it had arrived
  reg        lost;                // something the host sent could not be kept
  wire [7:0] din  = {sh, mosi};
  wire       byte_done = ~csn & rise & (bitn == 3'd7);
  wire [6:0] a    = cmd[6:0];
  reg  [7:0] rd;
  assign miso = so[7];
  assign hflag = stale | lost;

  always @* begin
    case (a)
      7'h00: rd = 8'h4E;
      7'h01: rd = flags;
      7'h02: rd = active[7:0];
      7'h03: rd = active[15:8];
      7'h06: case (idx)
        4'd0:    rd = {7'd0, s_wp[8]};
        4'd1:    rd = s_wp[7:0];
        4'd2:    rd = {7'd0, s_rp[8]};
        4'd3:    rd = s_rp[7:0];
        default: rd = {2'd0, s_st};
      endcase
      7'h07: rd = {3'd0, max_lag};
      7'h09: case (idx[1:0])
        2'd0:    rd = h_q[31:24];
        2'd1:    rd = hold[23:16];
        2'd2:    rd = hold[15:8];
        default: rd = hold[7:0];
      endcase
      7'h1C, 7'h1D, 7'h1E, 7'h1F: rd = (8'd1 << FIFO_AW) - {3'd0, tx_level[5*a[1:0] +: 5]};
      default: rd = 8'h00;
    endcase
  end

  always @(posedge clk or negedge rst_n)
    if (!rst_n) begin
      sck_q <= 1'b0; bitn <= 3'd0; sh <= 7'd0; have_cmd <= 1'b0; cmd <= 8'd0; idx <= 4'd0; so <= 8'd0;
      ph <= 1'b0; s_wp <= 9'd0; s_rp <= 9'd0; s_st <= 6'd0; hold <= 24'd0; hv <= 1'b0; stale <= 1'b0; lost <= 1'b0;
      kill_all <= 1'b0; clr_flags <= 1'b0; cfg_lat <= 5'd10; cfg_od <= 8'd0;
      spawn_req <= 1'b0; spawn_pc <= 9'd0; spawn_frame <= 2'd0;
      mw_req <= 1'b0; mw_addr <= 9'd0; mw_data <= 32'd0;
      tx_push <= 4'd0; tx_din <= 8'd0;
      cfg_maska <= 16'd0; cfg_maskb <= 16'd0; cfg_wrap <= 1'b0; cfg_det <= 1'b0; cfg_mark <= 1'b0;
      cfg_split <= 9'd0; cfg_post <= 9'd0;
      h_reset <= 1'b0; h_arm <= 1'b0; h_freeze <= 1'b0; h_rp_set <= 1'b0; h_addr_set <= 1'b0;
      h_next <= 1'b0; h_ptr <= 9'd0; h_wr <= 1'b0;
    end else begin
      sck_q <= sck;
      kill_all <= 1'b0; clr_flags <= 1'b0; tx_push <= 4'd0;
      h_reset <= 1'b0; h_arm <= 1'b0; h_freeze <= 1'b0; h_rp_set <= 1'b0; h_addr_set <= 1'b0; h_next <= 1'b0;
      if (spawn_ack) spawn_req <= 1'b0;
      if (mw_ack) begin mw_req <= 1'b0; mw_addr <= mw_addr + 9'd1; end
      if (h_wr_ack) h_wr <= 1'b0;
      if (|(tx_push & tx_full)) lost <= 1'b1;              // a byte for a full FIFO
      if (csn) begin
        bitn <= 3'd0; have_cmd <= 1'b0; idx <= 4'd0;
      end else begin
        if (rise) begin sh <= din[6:0]; bitn <= bitn + 3'd1; end
        // The next byte to send is chosen on the falling edge that starts it.
        if (fall) begin
          so <= (bitn == 3'd0 & have_cmd & ~cmd[7]) ? rd : {so[6:0], 1'b0};
          // The first byte of a memory word is on its way: keep the other three, and whether the word
          // had arrived.  (This edge also comes once after the last byte of a read, for a word nobody takes.)
          if (bitn == 3'd0 & have_cmd & cmd == 8'h09 & idx[1:0] == 2'd0) begin
            hold <= h_q[23:0]; hv <= h_qv;
          end
          // Its second byte is on its way: the word is being read.  Ask for the next one, and if this one
          // had not arrived, say so.
          if (bitn == 3'd0 & have_cmd & cmd == 8'h09 & idx[1:0] == 2'd1) begin
            h_next <= 1'b1;
            if (!hv) stale <= 1'b1;
          end
        end
        if (byte_done) begin
          if (!have_cmd) begin
            have_cmd <= 1'b1; cmd <= din; idx <= 4'd0;
            if (din == 8'h06) begin s_wp <= wp; s_rp <= rp; s_st <= {lost, stale, tstat}; end
          end else begin
            idx <= (a == 7'h08 && idx == 4'd5) ? 4'd2 : (a == 7'h09 && idx == 4'd3) ? 4'd0 :
                   (idx == 4'd15) ? 4'd15 : idx + 4'd1;
            if (cmd[7]) case (a)
              7'h00: begin
                kill_all <= din[0]; clr_flags <= din[1];
                h_arm <= din[2]; h_freeze <= din[3]; h_reset <= din[4];
                if (din[1]) begin stale <= 1'b0; lost <= 1'b0; end
                if (din[0]) spawn_req <= 1'b0;             // a start still waiting for a free thread goes too
              end
              // The latency is 1 to 16 and nothing else: the schedule has sixteen slots.
              7'h01: cfg_lat <= (din[4:0] == 5'd0) ? 5'd1 : (din[4:0] > 5'd16) ? 5'd16 : din[4:0];
              7'h02: cfg_od  <= din;
              7'h04: begin
                if (idx == 4'd0) begin spawn_frame <= din[2:1]; spawn_pc[8] <= din[0]; end
                else begin spawn_pc[7:0] <= din; spawn_req <= 1'b1; idx <= 4'd0; end
                if (spawn_req & ~spawn_ack) lost <= 1'b1;  // a start on top of one not yet taken
              end
              7'h05: case (idx)
                4'd0: cfg_maska[15:8] <= din;
                4'd1: cfg_maska[7:0]  <= din;
                4'd2: cfg_maskb[15:8] <= din;
                4'd3: cfg_maskb[7:0]  <= din;
                4'd4: begin cfg_mark <= din[2]; cfg_det <= din[1]; cfg_wrap <= din[0]; end
                4'd5: cfg_split[8]    <= din[0];
                4'd6: cfg_split[7:0]  <= din;
                4'd7: cfg_post[8]     <= din[0];
                4'd8: cfg_post[7:0]   <= din;
                default: ;
              endcase
              7'h06: if (idx == 4'd0) ph <= din[0];
                     else if (idx == 4'd1) begin h_ptr <= {ph, din}; h_rp_set <= 1'b1; end
              7'h0A: if (idx == 4'd0) ph <= din[0];
                     else if (idx == 4'd1) begin
                       h_ptr <= {ph, din}; h_addr_set <= 1'b1; stale <= 1'b0;
                       if (h_wr & ~h_wr_ack) lost <= 1'b1;  // the address moves under a word not yet written
                     end
              // A word that is still waiting to be written shares mw_data (and, for a program word, the
              // address) with whatever comes next.
              7'h08: begin
                case (idx)
                  4'd0: mw_addr[8] <= din[0];
                  4'd1: mw_addr[7:0] <= din;
                  default: begin
                    mw_data <= {mw_data[23:0], din};
                    if (idx == 4'd5) mw_req <= 1'b1;
                  end
                endcase
                if ((mw_req & ~mw_ack) | (h_wr & ~h_wr_ack & idx >= 4'd2)) lost <= 1'b1;
              end
              7'h09: begin
                mw_data <= {mw_data[23:0], din};
                if (idx == 4'd3) h_wr <= 1'b1;
                if ((mw_req & ~mw_ack) | (h_wr & ~h_wr_ack)) lost <= 1'b1;
              end
              7'h10, 7'h11, 7'h12, 7'h13: begin tx_push <= 4'd1 << a[1:0]; tx_din <= din; end
              default: ;
            endcase
          end
        end
      end
    end

`ifdef FORMAL
`include "host_props.vh"   // properties for the proofs in formal/
`endif
endmodule
