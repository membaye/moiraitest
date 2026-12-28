// SPDX-License-Identifier: Apache-2.0
// Wiegand, the two-wire code of door card readers, 26 bits: a facility code of
// 8 bits and a card number of 16, with an even parity bit in front for the first
// twelve and an odd one behind for the last twelve.  Both lines rest high; a 0 is
// a 50 us pulse low on D0, a 1 the same on D1, one bit every 2 ms.
// The host sends the facility code, then the card number, high byte first.
module wiegand ((* pin = 8 *) output logic d0,        // uo[0]
                (* pin = 9 *) output logic d1);       // uo[1]
  import moirai::*;
  localparam int PULSE = 3000;                        // 50 us at 60 MHz
  localparam int GAP = 60000;                         // 1 ms; two of them between bits
  logic [15:0] f, hi, lo, w, p, k;

  task automatic bit1();                              // the top bit of w
    if (w[15]) begin d1 = 0; #PULSE; d1 = 1; end
    else begin d0 = 0; #PULSE; d0 = 1; end
    #GAP; #GAP;
    w = w << 1;
  endtask

  initial begin
    d0 = 1; d1 = 1;
    forever begin
      host_get(0, f);
      host_get(0, hi);
      host_get(0, lo);
      lo = (hi << 8) | lo;
      #20;
      // even parity over the facility code and the top four bits of the card number
      #20;
      p = f ^ (lo >> 12);
      p = p ^ (p >> 4);
      #20;
      p = p ^ (p >> 2);
      p = (p ^ (p >> 1)) & 1;
      #20;
      w = p << 15; bit1();
      w = f << 8; repeat (8) bit1();
      // odd parity over the low twelve bits
      p = lo & 16'h0fff;
      #20;
      p = p ^ (p >> 8);
      p = p ^ (p >> 4);
      #20;
      p = p ^ (p >> 2);
      p = (p ^ (p >> 1) ^ 1) & 1;
      #20;
      w = lo; repeat (16) bit1();
      w = p << 15; bit1();
      repeat (20) #GAP;
    end
  end
endmodule
