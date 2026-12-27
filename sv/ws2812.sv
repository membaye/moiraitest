// SPDX-License-Identifier: Apache-2.0
// WS2812 ("NeoPixel") LED string, 800 kHz.  Every byte from the host goes out
// most significant bit first: a 1 is 0.8 us high in a 1.25 us bit, a 0 is
// 0.4 us high.  When the host stops sending, the line stays low, and after
// 50 us of that the LEDs take over what they were sent.
module ws2812 ((* pin = 8 *) output logic din);       // uo[0]
  import moirai::*;
  localparam int BIT = 75, T0H = 24, T1H = 48;        // clock cycles at 60 MHz
  logic [15:0] d;

  initial begin
    din = 0; #BIT;
    forever begin
      host_get(0, d);
      d = d << 8;
      repeat (8) begin
        din = 1;                  #T0H;
        din = d[15]; d = d << 1;  #(T1H - T0H);
        din = 0;                  #(BIT - T1H);
      end
    end
  end
endmodule
