// SPDX-License-Identifier: Apache-2.0
// HDMI CEC, the one-wire bus by which a television and its boxes switch each
// other on: a start bit (3.7 ms low, 0.8 ms high), then blocks of eight bits,
// most significant first, an end-of-message bit and an acknowledge bit.  A 0 is
// 1.5 ms low in a 2.4 ms bit, a 1 is 0.6 ms low.  The line is open-drain.
// The host sends the number of blocks and then the blocks; the first is the
// header (sender in the top four bits, receiver in the low four).
module cec ((* pin = 0, open_drain *) output logic line_o, (* pin = 0 *) input line);
  import moirai::*;
  localparam int U = 6000;                            // 0.1 ms at 60 MHz
  logic [15:0] n, b;

  task automatic bit1();                              // the top bit of b
    line_o = 0;
    if (b[15]) begin #(U * 6); line_o = 1; #(U * 18); end
    else begin #(U * 15); line_o = 1; #(U * 9); end
    b = b << 1;
  endtask

  initial begin
    line_o = 1;
    forever begin
      host_get(0, n);
      line_o = 0; #(U * 37);
      line_o = 1; #(U * 8);
      while (n != 0) begin
        host_get(0, b);
        b = b << 8;
        repeat (8) bit1();
        n = n - 1;
        b = 0; if (n == 0) b = 16'h8000;              // end of message: 1 after the last block
        bit1();
        b = 16'h8000; bit1();                         // acknowledge: the sender sends a 1, a receiver pulls it to 0
      end
      #(U * 168);                                     // seven bit times before anyone speaks again
    end
  end
endmodule
