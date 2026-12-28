// SPDX-License-Identifier: Apache-2.0
// A stepper-motor driver's two inputs: a direction line and a pulse for every
// step.  The host sends a direction (0 or 1), a number of steps, and the time
// from one step to the next in units of 16 clock cycles.
module stepper ((* pin = 8 *) output logic step,      // uo[0]
                (* pin = 9 *) output logic dir);      // uo[1]
  import moirai::*;
  localparam int HIGH = 120;                          // the pulse: 2 us at 60 MHz
  logic [15:0] d, n, t, k;

  initial begin
    step = 0; dir = 0; #8;
    forever begin
      host_get(0, d);
      host_get(0, n);
      host_get(0, t);
      #8;
      dir = d[0]; #HIGH;                              // the direction settles before the first step
      while (n != 0) begin
        step = 1; #HIGH;
        step = 0; #HIGH;
        k = t;
        while (k != 0) begin #16; k = k - 1; end
        n = n - 1;
      end
    end
  end
endmodule
