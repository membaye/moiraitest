// SPDX-License-Identifier: Apache-2.0
// DCF77, the time signal from Mainflingen near Frankfurt: one bit a second, the
// carrier lowered for 0.1 s for a 0 and 0.2 s for a 1, and nothing in the last
// second of the minute, which is how a clock finds the first.  The host sends
// the 59 bits of a minute in eight bytes, least significant bit first, and the
// program sends that minute again and again.
module dcf77 ((* pin = 8 *) output logic low);        // uo[0], high while the carrier is lowered
  import moirai::*;
  localparam int T = 60000;                           // 1 ms; the tenth of a second is a hundred of these
  logic [15:0] m0, m1, m2, m3, w, n, k;

  task automatic bits();                              // up to sixteen bits of w, as long as the minute lasts
    k = 16;
    while (k != 0 && n != 0) begin
      low = 1; #T;
      if (w[0]) #T;
      low = 0; #(T * 7);
      if (!w[0]) #T;
      w = w >> 1;
      k = k - 1;
      n = n - 1;
      #T;                                             // the last tenth of the second, after the bookkeeping
    end
  endtask

  initial begin
    low = 0; #8;
    host_get(0, m0); host_get(0, w); m0 = m0 | (w << 8);
    #20;
    host_get(0, m1); host_get(0, w); m1 = m1 | (w << 8);
    #20;
    host_get(0, m2); host_get(0, w); m2 = m2 | (w << 8);
    #20;
    host_get(0, m3); host_get(0, w); m3 = m3 | (w << 8);
    #20;
    forever begin
      n = 59;
      w = m0; bits();
      w = m1; bits();
      w = m2; bits();
      w = m3; bits();
      #(T * 10);                                      // second 59: silence
    end
  end
endmodule
