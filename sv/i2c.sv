// SPDX-License-Identifier: Apache-2.0
// I2C controller.  The host sends a count n, the address byte, and for a write
// n-1 more bytes.  It gets back the bytes of a read, then a status: 0 done,
// 1 a byte was not acknowledged, 2 the bus was held longer than LIMIT.
//
// Each line is one pin with two ports: what the program drives, and what is
// really there.  open_drain makes a 1 let go of the pin instead of driving it.
// A target may hold the clock low, so after every release the program waits
// for the pin itself to go high.  That wait is also what absorbs the chip's
// own delay from a write to the pin and back.
module i2c (
  (* pin = 0, open_drain *) output logic scl_o,  (* pin = 0 *) input scl,
  (* pin = 1, open_drain *) output logic sda_o,  (* pin = 1 *) input sda);
  import moirai::*;
  localparam Q = 75;                    // a quarter of a bit: 200 kHz at 60 MHz
  localparam LIMIT = 60000;             // 1 ms for a whole transfer
  logic [15:0] n, a, d, st;

  task automatic send();                  // the top byte of d, then the target's answer
    repeat (8) begin
      sda_o = d[15]; d = d << 1;
      #Q;
      scl_o = 1; wait (scl);
      #Q;
      scl_o = 0; #(Q / 2);
    end
    sda_o = 1; #Q;
    scl_o = 1; wait (scl);
    #Q;
    if (sda) st = 1;
    scl_o = 0; #(Q / 2);
  endtask

  task automatic transfer();
    sda_o = 0; #Q;                      // START
    scl_o = 0; #(Q / 2);
    d = a << 8; send();
    if (a[0])
      while (n != 0 && st == 0) begin   // read: acknowledge every byte but the last
        sda_o = 1;
        repeat (8) begin
          #Q;
          scl_o = 1; wait (scl);
          d = {d[14:0], sda}; #Q;
          scl_o = 0; #(Q / 2);
        end
        host_put(0, d);
        if (n != 1) sda_o = 0;
        #(Q / 2);
        scl_o = 1; wait (scl);
        #Q;
        scl_o = 0; #(Q / 2);
        n = n - 1;
      end
    else
      while (n != 0 && st == 0) begin
        host_get(0, d); n = n - 1;
        d = d << 8; send();
      end
    sda_o = 0; #Q;                      // STOP
    scl_o = 1; wait (scl);
    #Q;
    sda_o = 1; #Q;
  endtask

  initial begin
    scl_o = 1; sda_o = 1;
    forever begin
      host_get(0, n); host_get(0, a);
      n = n - 1; st = 0;
      #Q;                               // the bus stays free for a moment between transfers
      fork
        transfer();
        #LIMIT st = 2;                  // a target may stretch the clock, not hang the bus
      join_any
      disable fork;
      scl_o = 1; sda_o = 1;
      host_put(0, st);
      #Q;
      if (!a[0])                        // a write that was cut short: the rest of it is not the next command
        while (n != 0) begin host_get(0, d); n = n - 1; #8; end
    end
  end
endmodule
