// SPDX-License-Identifier: Apache-2.0
// DSI, the older one-way lighting interface that DALI replaced: a start bit
// and one byte, the dimming level, most significant bit first, in Manchester
// code at 1200 bit/s; then the line at rest for four bits.  The line rests
// low; the start bit is low then high, a 1 high then low, a 0 low then high.
// The host sends the level.
module dsi ((* pin = 8 *) output logic line);         // uo[0], to a DSI interface
  import moirai::*;
  localparam int H = 50000;                           // half a bit, 833 us at 60 MHz
  logic [15:0] w;

  initial begin
    line = 0; #8;
    forever begin
      host_get(0, w);
      w = w << 8;
      #20;
      #H; line = 1; #H;                               // the start bit
      repeat (8) begin
        if (w[15]) begin line = 1; #H; line = 0; #H; end
        else begin line = 0; #H; line = 1; #H; end
        w = w << 1;
      end
      line = 0; repeat (16) #H;                       // four stop bits, and as many again
    end
  end
endmodule
