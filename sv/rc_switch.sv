// SPDX-License-Identifier: Apache-2.0
// The code of a PT2262 remote-control encoder, the chip in most 433 MHz
// socket switches and door bells.  Twelve address and data pins, each tied
// low, high or left open, are sent as two pulses each: narrow (one unit high,
// three low) or wide (three high, one low).  Low is narrow-narrow, high
// wide-wide, open narrow-wide.  A sync pulse, one unit high and 31 low, ends
// the code word, which is sent four times.  The host sends the 24 pulses as
// three bytes, first pulse in the top bit, a 1 for a wide one.
module rc_switch ((* pin = 8 *) output logic tx);     // uo[0], to the transmitter module
  import moirai::*;
  localparam int U = 21000;                           // one unit, 350 us at 60 MHz
  logic [15:0] a, b, w;

  task automatic pulses(input int n);                 // n pulses from the top of w
    repeat (n) begin
      tx = 1;
      if (w[15]) begin #U; #U; #U; tx = 0; #U; end
      else begin #U; tx = 0; #U; #U; #U; end
      w = w << 1;
    end
  endtask

  initial begin
    tx = 0; #8;
    forever begin
      host_get(0, a); host_get(0, b);
      a = (a << 8) | (b & 255);
      host_get(0, b);
      b = b << 8;
      #20;
      repeat (4) begin
        w = a; pulses(16);
        w = b; pulses(8);
        tx = 1; #U; tx = 0; repeat (31) #U;
      end
    end
  end
endmodule
