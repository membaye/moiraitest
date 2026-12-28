// SPDX-License-Identifier: Apache-2.0
// DMX512, the stage-lighting bus: a break, a mark, then slots of 8 data bits
// with two stop bits at 250 kbit/s.  The host sends the number of slots and
// then the slots (the first is the start code, 0 for dimmer data); the program
// sends one packet and waits for the next.
module dmx ((* pin = 8 *) output logic line);         // uo[0], to an RS-485 driver
  import moirai::*;
  localparam int BIT = 240;                           // 4 us at 60 MHz
  localparam int BREAK = 6000, MAB = 720;             // 100 us low, 12 us high
  localparam int STOP = 480;                          // two stop bits; more is a pause between slots, which the standard allows
  logic [15:0] n, b;

  initial begin
    line = 1; #BIT;
    forever begin
      host_get(0, n);
      line = 0; #BREAK;
      line = 1; #MAB;
      repeat (n) begin
        host_get(0, b);
        line = 0; #BIT;
        repeat (8) begin line = b[0]; b = b >> 1; #BIT; end
        line = 1; #STOP;
      end
    end
  end
endmodule
