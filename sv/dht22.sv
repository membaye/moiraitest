// SPDX-License-Identifier: Apache-2.0
// An AM2302 (DHT22) humidity and temperature sensor, emulated, on one
// open-drain line.  The reader pulls the line low for a millisecond and lets
// go; the sensor answers 80 us low, 80 us high, and then forty bits: each
// 50 us low, then high for 26 us (a 0) or 70 us (a 1).  Sixteen bits of
// humidity and sixteen of temperature, both in tenths, and their checksum.
// The host sends the two readings, high byte first; the sum is made here.
module dht22 ((* pin = 0, open_drain *) output logic sda_o, (* pin = 0 *) input sda);
  import moirai::*;
  localparam int US = 60;               // clock cycles in a microsecond
  logic [15:0] h, t, s, w;

  initial begin
    sda_o = 1;
    forever begin
      host_get(0, w); host_get(0, h);
      h = (w << 8) | (h & 255);
      s = w + (h & 255);
      #8;
      host_get(0, w); host_get(0, t);
      t = (w << 8) | (t & 255);
      s = s + w + (t & 255);
      #20;
      @(negedge sda);                   // the reader asks
      wait (sda);
      #(30 * US);
      sda_o = 0; #(80 * US);
      sda_o = 1; #(80 * US);
      repeat (16) begin
        sda_o = 0; #(50 * US);
        sda_o = 1;
        if (h[15]) #(70 * US); else #(26 * US);
        h = h << 1;
      end
      repeat (16) begin
        sda_o = 0; #(50 * US);
        sda_o = 1;
        if (t[15]) #(70 * US); else #(26 * US);
        t = t << 1;
      end
      repeat (8) begin
        sda_o = 0; #(50 * US);
        sda_o = 1;
        if (s[7]) #(70 * US); else #(26 * US);
        s = s << 1;
      end
      sda_o = 0; #(50 * US);
      sda_o = 1;
    end
  end
endmodule
