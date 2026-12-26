// SPDX-License-Identifier: Apache-2.0
// UART, 8N1, both directions at once.  One time unit is one clock cycle.
// Host channel 0: bytes to send go in, bytes received come out.
module uart ((* pin = 8 *) output logic tx,          // uo[0]
             (* pin = 8 *) input  logic rx);         // ui[0]
  import moirai::*;
  localparam int BIT = 521;                          // 115200 baud at 60 MHz
  logic [15:0] b, d;

  initial begin                                      // transmitter
    tx = 1;
    forever begin
      host_get(0, b);
      tx = 0; #BIT;
      repeat (8) begin tx = b[0]; b = b >> 1; #BIT; end
      tx = 1; #BIT;
    end
  end

  initial forever begin                              // receiver
    wait (rx);
    @(negedge rx);
    #(BIT + BIT/2);
    repeat (8) begin d = {rx, d[15:1]}; #BIT; end
    if (rx) host_put(0, d >> 8);                     // the stop bit must be high
    else host_sig(1);
  end
endmodule
