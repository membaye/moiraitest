/*
 * What stands around the kernel when formal/late/late.py asks whether a program can ever be late.
 * SPDX-License-Identifier: Apache-2.0
 *
 * The kernel is src/moirai_core.v, untouched.  Around it:
 *
 *  - the program memory is outside: its output register comes in as imem_q, and whoever runs this graph
 *    looks the word up (the search has the program as a table, the simulator as a ROM);
 *  - the pins come from an environment (formal/late/env/), which says what the world may do in a cycle;
 *  - the host starts sp_n threads, in order, each in any cycle it likes (sp_go) that is at least sp_gap
 *    cycles after the last start (a start is a command of three bytes on the host port: 192 cycles at
 *    the fastest clock that port takes);
 *  - the host's bytes (tx_ne, tx_data), the data memory (dm_*) and the host's clearing of the statistics
 *    are inputs with no rule at all;
 *  - the trace memory is its one signal the kernel waits for, rec_free, modelled below;
 *  - the two host settings that add trace records to instructions (cfg_det, cfg_mark) are off;
 *  - nobody kills the threads, and the kernel's reset is tied off: the search starts in the reset state,
 *    which is every register at zero.  A simulator has to be put there, so NL_SIM brings the reset out.
 */
`default_nettype none
module late_top (
  input  wire        clk,
`ifdef NL_SIM
  input  wire        rst_n,
`endif
  input  wire [15:0] free,          // what the world does at the pins, before the environment has its say
  input  wire [31:0] par,           // the environment's numbers
  input  wire [4:0]  lat,           // host register 1: the latency
  input  wire [15:0] cfg_od,
  input  wire [31:0] imem_q,
  input  wire [2:0]  sp_n,
  input  wire [35:0] sp_pc,
  input  wire [7:0]  sp_fr,
  input  wire        sp_go,
  input  wire [7:0]  sp_gap,
  input  wire [3:0]  tx_ne,
  input  wire [31:0] tx_data,
  input  wire        rec_leave,     // the trace memory takes the waiting thread record in this cycle
  input  wire [3:0]  rec_k,         // ... and never keeps one waiting for more than this many cycles
  input  wire        dm_hit,
  input  wire [15:0] dm_q,
  input  wire        dm_put_free,
  input  wire        clr_stat,
  output wire        imem_en,
  output wire [8:0]  imem_addr,
  output wire        ok,            // the inputs of this cycle are ones the surroundings can produce
  output wire [7:0]  cov,           // the environment is doing one of the things it lists as its tightest
  output wire        ev_late,
  output wire        ev_spin
);
`ifndef NL_SIM
  wire rst_n = 1'b1;
`endif
  wire [15:0] pin_i, pin_o, pin_oe; wire env_ok;
  late_env env (.clk(clk), .free(free), .par(par), .pin_o(pin_o), .pin_oe(pin_oe), .pin_i(pin_i), .ok(env_ok), .cov(cov));

  reg [2:0] sp_i = 3'd0; reg [7:0] sp_w = 8'd0; wire ack;
  wire sp_may = (sp_i < sp_n) & (sp_w == 8'd0);
  wire sp_req = sp_go & sp_may;
  always @(posedge clk) begin
    if (ack) begin sp_i <= sp_i + 3'd1; sp_w <= (sp_i + 3'd1 < sp_n) ? sp_gap : 8'd0; end   // (nothing to wait for after the last)
    else if (sp_w != 8'd0) sp_w <= sp_w - 8'd1;
  end

  // moirai_tape.v: rec_free = ~pt_v, and pt_v rises with rec_v and falls when the record has been written
  // or dropped.  Here it falls when rec_leave says so, which must be within rec_k cycles.
  reg pend = 1'b0; reg [3:0] page = 4'd0; wire rec_v;
  always @(posedge clk) begin
    if (rec_v) begin pend <= 1'b1; page <= 4'd0; end
    else if (pend & rec_leave) pend <= 1'b0;
    else if (pend) page <= page + 4'd1;
  end
  wire rec_ok = pend ? (rec_leave | (page + 4'd1 < rec_k)) : ~rec_leave;
  assign ok = env_ok & rec_ok & (~sp_go | sp_may);

  moirai_core core (.clk(clk), .rst_n(rst_n), .pin_i(pin_i), .pin_o(pin_o), .pin_oe(pin_oe), .wires(),
    .cfg_od(cfg_od), .cfg_lat(lat), .imem_en(imem_en), .imem_addr(imem_addr), .imem_q(imem_q),
    .spawn_req(sp_req), .spawn_pc(sp_pc[9*sp_i[1:0] +: 9]), .spawn_frame(sp_fr[2*sp_i[1:0] +: 2]), .spawn_ack(ack),
    .kill_all(1'b0), .tx_ne(tx_ne), .tx_data(tx_data), .tx_pop(), .rec_v(rec_v), .rec_kind(), .rec_t(), .rec_data(),
    .rec_free(~pend), .cfg_det(1'b0), .cfg_mark(1'b0), .tape_arm(), .dm_addr(), .dm_hit(dm_hit), .dm_q(dm_q),
    .dm_pf(), .dm_pf_addr(), .dm_put(), .dm_d(), .dm_put_free(dm_put_free), .ev_late(ev_late), .ev_spin(ev_spin),
    .sig(), .active(), .max_lag(), .clr_stat(clr_stat), .now());
endmodule
