/*
 * No environment at all: every pin does whatever it likes, in every cycle.
 * SPDX-License-Identifier: Apache-2.0
 */
`default_nettype none
module late_env (input wire clk, input wire [15:0] free, input wire [31:0] par, input wire [15:0] pin_o,
                 input wire [15:0] pin_oe, output wire [15:0] pin_i, output wire ok, output wire [7:0] cov);
  assign pin_i = free; assign ok = 1'b1; assign cov = 8'd0;
  wire _unused = &{1'b0, clk, par, pin_o, pin_oe};
endmodule
