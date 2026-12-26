// SPDX-License-Identifier: Apache-2.0
// How long is each pulse?  Sends the host the width of every high pulse on a
// pin, in clock cycles, and blinks a second pin all the while.
module width ((* pin = 8 *) input  logic sig,
              (* pin = 0 *) output logic led);
  import moirai::*;
  logic [15:0] t0, w;

  initial begin
    led = 0;
    fork                                             // runs beside the rest from here on
      forever begin #100; led = 1; #100; led = 0; end
    join_none
    forever begin
      @(posedge sig); t0 = $time;
      @(negedge sig); w = $time - t0;
      host_put16(0, w);
    end
  end
endmodule
