// SPDX-License-Identifier: Apache-2.0
// Philips RC-5, the other infrared remote-control code: 14 bits in Manchester
// code, 1.778 ms each, most significant first: two start bits, a toggle bit
// that changes with every new key press, five address bits, six command bits.
// A 1 is off then on, a 0 is on then off.  The host sends the toggle bit and
// address in one byte (bit 5 the toggle) and the command in the next.
module ir_rc5 ((* pin = 8 *) output logic ir);        // uo[0], high = light on
  import moirai::*;
  localparam int H = 53340;                           // half a bit, 889 us at 60 MHz
  logic [15:0] a, c, w;

  initial begin
    ir = 0; #8;
    forever begin
      host_get(0, a);
      host_get(0, c);
      w = 16'hc000 | ((a & 63) << 8);
      #20;
      w = w | ((c & 63) << 2);
      #20;
      repeat (14) begin
        if (w[15]) begin ir = 0; #H; ir = 1; #H; end
        else begin ir = 1; #H; ir = 0; #H; end
        w = w << 1;
      end
      ir = 0; repeat (100) #H;                        // 89 ms of silence before the next
    end
  end
endmodule
