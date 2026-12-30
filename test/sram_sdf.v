// SPDX-License-Identifier: Apache-2.0
// The memory macro for a gate-level run with the layout's delays (make GATES=yes SDF=...).
//
// IHP's wrapper around its behavioural core (sram_model/RM_IHPSG13_1P_512x32_c2_bm_bist.v) has the macro's
// timing in a form Icarus Verilog cannot read (timing checks on whole buses), and with FUNCTIONAL defined it has
// no timing at all.  This one is the same core with one delay: the data output appears SRAM_TCQ_PS picoseconds
// after the clock, the figure the layout's timing analysis used for that corner (test/sdf_fold.py reads it from
// the delay file).  The inputs' setup and hold are the timing analysis's business.
`timescale 1ns / 1ps
`ifndef SRAM_TCQ_PS
`define SRAM_TCQ_PS 0
`endif
module RM_IHPSG13_1P_512x32_c2_bm_bist (
    input  wire        A_CLK, A_MEN, A_WEN, A_REN,
    input  wire [8:0]  A_ADDR,
    input  wire [31:0] A_DIN,
    input  wire        A_DLY,
    output wire [31:0] A_DOUT,
    input  wire [31:0] A_BM,
    input  wire        A_BIST_CLK, A_BIST_EN, A_BIST_MEN, A_BIST_WEN, A_BIST_REN,
    input  wire [8:0]  A_BIST_ADDR,
    input  wire [31:0] A_BIST_DIN,
    input  wire [31:0] A_BIST_BM
);
  wire [31:0] q;
  SRAM_1P_behavioral_bm_bist #(.P_DATA_WIDTH(32), .P_ADDR_WIDTH(9)) i_SRAM_1P_behavioral_bm_bist (
      .A_CLK(A_CLK), .A_MEN(A_MEN), .A_WEN(A_WEN), .A_REN(A_REN), .A_ADDR(A_ADDR), .A_DLY(A_DLY),
      .A_DIN(A_DIN), .A_DOUT(q), .A_BM(A_BM),
      .A_BIST_CLK(A_BIST_CLK), .A_BIST_EN(A_BIST_EN), .A_BIST_MEN(A_BIST_MEN), .A_BIST_WEN(A_BIST_WEN),
      .A_BIST_REN(A_BIST_REN), .A_BIST_ADDR(A_BIST_ADDR), .A_BIST_DIN(A_BIST_DIN), .A_BIST_BM(A_BIST_BM));
  assign #(`SRAM_TCQ_PS / 1000.0) A_DOUT = q;
endmodule
