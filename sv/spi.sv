// SPDX-License-Identifier: Apache-2.0
// SPI controller, mode 0.  The host sends a length, then that many bytes, and
// gets back the byte read during each.
//
// MISO is sampled at the end of the clock's high half, not at its rising edge.
// On the chip a pin written at time t changes LAT cycles later (8 to 16), while
// a pin read at time t is read at t, so the target's answer to an edge is that
// much later than in a simulator.  Sampled here it has a whole clock period.
module spi ((* pin = 0 *) output logic sck,
            (* pin = 1 *) output logic mosi,
            (* pin = 2 *) input  logic miso,
            (* pin = 3 *) output logic cs);
  import moirai::*;
  localparam int HALF = 15;                          // 2 MHz at 60 MHz
  logic [15:0] n, t, r;

  initial begin
    cs = 1; sck = 0;
    forever begin
      host_get(0, n);
      cs = 0; #HALF;
      while (n != 0) begin
        host_get(0, t);
        t = t << 8;
        repeat (8) begin
          mosi = t[15]; t = t << 1;
          #HALF;
          sck = 1;
          #HALF;
          r = {r[14:0], miso};                       // at the end of the high half: see the note below
          sck = 0;
        end
        host_put(0, r);
        n = n - 1;
      end
      #HALF; cs = 1; #HALF;
    end
  end
endmodule
