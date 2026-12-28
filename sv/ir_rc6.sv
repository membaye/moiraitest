// SPDX-License-Identifier: Apache-2.0
// Philips RC-6 (mode 0), the infrared code of later remote controls.  The unit
// is 444 us.  A leader of six units on and two off, a start bit, three mode
// bits (000), a toggle bit of twice the length, eight address bits and eight
// command bits, most significant first.  Manchester code the other way round
// from RC-5: a 1 is on then off.  The host sends the toggle bit, the address
// and the command, a byte each.
module ir_rc6 ((* pin = 8 *) output logic ir);        // uo[0], high = light on
  import moirai::*;
  localparam int T = 26667;                           // 444.4 us at 60 MHz
  logic [15:0] a, c, w;

  initial begin
    ir = 0; #8;
    forever begin
      host_get(0, a);
      host_get(0, w);
      host_get(0, c);
      w = (w << 8) | (c & 255);
      #20;
      ir = 1; repeat (6) #T;                          // the leader
      ir = 0; #T; #T;
      ir = 1; #T; ir = 0; #T;                         // start bit: a 1
      repeat (3) begin ir = 0; #T; ir = 1; #T; end    // mode 0
      if (a[0]) begin ir = 1; #T; #T; ir = 0; #T; #T; end
      else begin ir = 0; #T; #T; ir = 1; #T; #T; end
      repeat (16) begin
        if (w[15]) begin ir = 1; #T; ir = 0; #T; end
        else begin ir = 0; #T; ir = 1; #T; end
        w = w << 1;
      end
      ir = 0; repeat (100) #T;                        // silence before the next
    end
  end
endmodule
