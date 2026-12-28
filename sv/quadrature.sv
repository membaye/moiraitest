// SPDX-License-Identifier: Apache-2.0
// A rotary encoder, emulated: two lines a quarter turn apart, so that whoever
// reads them sees which way it turns and how far.  The host sends a direction
// (0 or 1), a number of quarter steps, and the time of each in units of 16
// clock cycles (one unit is added).
module quadrature ((* pin = 8 *) output logic a,      // uo[0]
                   (* pin = 9 *) output logic b);     // uo[1]
  import moirai::*;
  logic [15:0] d, n, t, k, ph, x;

  initial begin
    a = 0; b = 0; ph = 0; #8;
    forever begin
      host_get(0, d);
      host_get(0, n);
      host_get(0, t);
      #16;
      while (n != 0) begin
        if (d[0]) ph = ph + 1; else ph = ph - 1;
        x = ph & 3;
        x = x ^ (x >> 1);                             // the Gray code of the quarter: 00 01 11 10
        k = t; #16;
        while (k != 0) begin #16; k = k - 1; end
        a = x[1];
        b = x[0];
        n = n - 1;
      end
    end
  end
endmodule
