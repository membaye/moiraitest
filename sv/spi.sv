// SPDX-License-Identifier: Apache-2.0
// SPI controller, mode 0.  The host sends a length, then that many bytes, and
// gets back the byte read during each.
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
          sck = 1; r = {r[14:0], miso};
          #HALF;
          sck = 0;
        end
        host_put(0, r);
        n = n - 1;
      end
      #HALF; cs = 1; #HALF;
    end
  end
endmodule
