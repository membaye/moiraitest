// SPDX-License-Identifier: Apache-2.0
// DALI, the lighting-control bus: a forward frame of a start bit and sixteen
// bits (address, command), most significant first, in Manchester code at 1200
// bit/s, then the line at rest for the two stop bits and the pause before the
// next frame.  The bus rests high; a 1 is low then high, a 0 high then low.
// The host sends the address byte and the command byte.
module dali ((* pin = 8 *) output logic line);        // uo[0], to a DALI interface
  import moirai::*;
  localparam int H = 25000;                           // half a bit, 416.7 us at 60 MHz
  logic [15:0] a, c, w;

  initial begin
    line = 1;
    forever begin
      host_get(0, a);
      host_get(0, c);
      w = (a << 8) | (c & 255);
      line = 0; #H; line = 1; #H;                     // the start bit, a 1
      repeat (16) begin
        if (w[15]) begin line = 0; #H; line = 1; #H; end
        else begin line = 1; #H; line = 0; #H; end
        w = w << 1;
      end
      line = 1; repeat (26) #H;                       // two stop bits, then 22 half bits before the next frame
    end
  end
endmodule
