// SPDX-License-Identifier: Apache-2.0
// An EM4100 proximity tag, the 125 kHz card of door readers, as the signal the
// reader demodulates: the 64 bits of the tag's memory in Manchester code, 64
// carrier periods to the bit, over and over.  (Nine ones, the forty bits of
// the number in ten rows of four with a parity bit each, four column parity
// bits, a zero.)  The host sends the eight bytes once, first bit on top.
module em4100 ((* pin = 8 *) output logic data);      // uo[0]
  import moirai::*;
  localparam int H = 15360;                           // half a bit: 32 periods of 125 kHz at 60 MHz
  logic [15:0] m0, m1, m2, m3, w;

  task automatic word();                              // the sixteen bits of w
    repeat (16) begin
      if (w[15]) begin data = 1; #H; data = 0; #H; end
      else begin data = 0; #H; data = 1; #H; end
      w = w << 1;
    end
  endtask

  initial begin
    data = 0; #8;
    host_get(0, m0); host_get(0, w); m0 = (m0 << 8) | w;
    #20;
    host_get(0, m1); host_get(0, w); m1 = (m1 << 8) | w;
    #20;
    host_get(0, m2); host_get(0, w); m2 = (m2 << 8) | w;
    #20;
    host_get(0, m3); host_get(0, w); m3 = (m3 << 8) | w;
    #20;
    forever begin
      w = m0; word();
      w = m1; word();
      w = m2; word();
      w = m3; word();
    end
  end
endmodule
