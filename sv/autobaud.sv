// SPDX-License-Identifier: Apache-2.0
// What speed is this line?  Four receivers listen at once, each believing in a
// different bit time.  One that sees a broken frame starts counting again.  The
// first to read four clean bytes in a row ends the race: the other three are
// stopped, and it carries on as the receiver.
module autobaud ((* pin = 8 *) input logic rx);
  import moirai::*;
  localparam int T9600 = 6250, T19200 = 3125, T57600 = 1042, T115200 = 521;   // bit times at 60 MHz
  logic [15:0] speed, d;                             // left by the winner: its bit time and its last byte

  task automatic listen(input logic [15:0] t);       // t = one bit time
    logic [15:0] good, v;
    good = 0;
    wait (rx);
    while (good != 4) begin
      @(negedge rx);
      #(t/2);
      if (rx) good = 0;                              // too short for a start bit at this speed
      else begin
        #(t);
        repeat (8) begin v = {rx, v[15:1]}; #(t); end
        if (rx) good = good + 1;                     // the stop bit
        else begin good = 0; wait (rx); end
      end
    end
    speed = t; d = v;
  endtask

  initial begin
    fork
      listen(T9600);                   // started a few cycles apart: four threads setting off in the
      #12 listen(T19200);              // same instant is more work than the chip does in one (see
      #24 listen(T57600);              // "The time budget" in docs/COMPILER.md)
      #36 listen(T115200);
    join_any
    disable fork;
    #8;                                              // the winner has done a lot in this instant already
    host_put16(1, speed);                            // tell the host which one it was
    forever begin
      host_put(0, d >> 8);
      @(negedge rx);
      #(speed + speed/2);
      repeat (8) begin d = {rx, d[15:1]}; #(speed); end
    end
  end
endmodule
