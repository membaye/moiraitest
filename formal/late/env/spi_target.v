/*
 * An SPI controller, mode 0, as fw/spi_target.s sees it.  SCK is pin 0, CS pin 3.
 * SPDX-License-Identifier: Apache-2.0
 *
 *   par[7:0]    rising edges of SCK are at least this many cycles apart
 *   par[15:8]   SCK stays high at least this many cycles, and stays low at least this many
 *   par[23:16]  CS: low at least this long before a rising edge of SCK counts (setup), unchanged at least
 *               this long after one (hold), and it stays low and stays high at least this long
 *
 * CS changes only while SCK is low and was low the cycle before.  While CS is high SCK may still run (other
 * targets on the bus).  MOSI and every other pin do as they like.
 */
`default_nettype none
module late_env (input wire clk, input wire [15:0] free, input wire [31:0] par, input wire [15:0] pin_o,
                 input wire [15:0] pin_oe, output wire [15:0] pin_i, output wire ok, output wire [7:0] cov);
  assign pin_i = free;
  wire sck = free[0], cs = free[3];
  reg sck_q = 1'b0, cs_q = 1'b0;
  // cycles still to wait: 0 = free to move
  reg [7:0] w_rise = 8'd0, w_sck = 8'd0, w_cs = 8'd0, w_setup = 8'd0, w_hold = 8'd0;
  wire rise = sck & ~sck_q, sck_chg = sck ^ sck_q, cs_chg = cs ^ cs_q;
  function [7:0] dec(input [7:0] x); dec = (x == 8'd0) ? 8'd0 : x - 8'd1; endfunction
  always @(posedge clk) begin
    sck_q <= sck; cs_q <= cs;
    w_rise  <= rise    ? par[7:0]   - 8'd1 : dec(w_rise);
    w_sck   <= sck_chg ? par[15:8]  - 8'd1 : dec(w_sck);
    w_cs    <= cs_chg  ? par[23:16] - 8'd1 : dec(w_cs);
    w_setup <= cs_chg  ? par[23:16] - 8'd1 : dec(w_setup);
    w_hold  <= rise    ? par[23:16] - 8'd1 : dec(w_hold);
  end
  assign ok = (~rise    | (w_rise == 8'd0 & (cs | w_setup == 8'd0))) &
              (~sck_chg | w_sck == 8'd0) &
              (~cs_chg  | (w_cs == 8'd0 & w_hold == 8'd0 & ~sck & ~sck_q));

  // The tightest things this environment may do.  The search reports which of them it saw: one that is never
  // seen means the proof is about a slower world than the numbers above say.
  reg j_rise = 1'b0, j_sck = 1'b0, j_cs = 1'b0, j_setup = 1'b0, j_hold = 1'b0;    // the wait ends as this cycle begins
  function just(input load, input [7:0] n, input [7:0] w); just = load ? (n == 8'd1) : (w == 8'd1); endfunction
  always @(posedge clk) begin
    j_rise  <= just(rise, par[7:0], w_rise);     j_sck  <= just(sck_chg, par[15:8], w_sck);
    j_cs    <= just(cs_chg, par[23:16], w_cs);   j_hold <= just(rise, par[23:16], w_hold);
    j_setup <= just(cs_chg, par[23:16], w_setup);
  end
  assign cov = {2'b00,
                cs_chg & cs & j_cs,             // 5: CS up again as soon as it may
                cs_chg & ~cs & j_cs,            // 4: CS down again as soon as it may
                cs_chg & cs & j_hold,           // 3: CS up as soon as the last rising edge allows
                rise & ~cs & j_setup,           // 2: the first rising edge as soon as CS allows
                sck_chg & ~sck & j_sck & ~cs,   // 1: the shortest high time, in a transfer
                rise & ~cs & j_rise};           // 0: the shortest period, in a transfer
  wire _unused = &{1'b0, pin_o, pin_oe, free, par[31:24]};
endmodule
