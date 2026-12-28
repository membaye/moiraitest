// SPDX-License-Identifier: Apache-2.0
// The NEC infrared remote-control code, as the envelope a 38 kHz carrier is
// keyed with: 9 ms on, 4.5 ms off, then address, inverted address, command and
// inverted command, least significant bit first.  Every bit starts with 562.5 us
// on; a 0 is followed by as long off, a 1 by three times as long.
// The host sends the address and the command.
module ir_nec ((* pin = 8 *) output logic ir);        // uo[0], high = light on
  import moirai::*;
  localparam int T = 33750;                           // 562.5 us at 60 MHz
  logic [15:0] a, c, w;

  task automatic send();                              // the low byte of w
    repeat (8) begin
      ir = 1; #T;
      ir = 0; #T;
      if (w[0]) #(T * 2);
      w = w >> 1;
    end
  endtask

  initial begin
    ir = 0; #8;
    forever begin
      host_get(0, a);
      host_get(0, c);
      ir = 1; repeat (16) #T;
      ir = 0; repeat (8) #T;
      w = a; send();
      w = ~a; send();
      w = c; send();
      w = ~c; send();
      ir = 1; #T;
      ir = 0; repeat (70) #T;                         // frames come no faster than every 110 ms
    end
  end
endmodule
