// SPDX-License-Identifier: Apache-2.0
// LIN, the single-wire bus of car bodies, as the master that also publishes
// the data.  The host sends the frame identifier (0 to 61), the number of data
// bytes, and the data.  The program sends the break, the sync byte, the
// identifier with its two parity bits, the data, and the checksum: identifier
// and data added with the carry brought round, then inverted (LIN 2 calls it
// enhanced).  The diagnostic frames 60 and 61 leave the identifier out of the
// sum, as LIN 1 did for every frame.
// 19200 bit/s; bytes go out as in a UART, least significant bit first.
module lin ((* pin = 8 *) output logic tx);           // uo[0], to a LIN transceiver
  import moirai::*;
  localparam int BIT = 3125;
  logic [15:0] id, n, b, sum;

  task automatic send();                              // the byte in b; b is used up
    tx = 0; #BIT;
    repeat (8) begin tx = b[0]; b = b >> 1; #BIT; end
    tx = 1; #BIT;
  endtask

  initial begin
    tx = 1; #BIT;
    forever begin
      host_get(0, id);
      host_get(0, n);
      // P0 = id0 ^ id1 ^ id2 ^ id4,  P1 = ~(id1 ^ id3 ^ id4 ^ id5)
      b = id ^ (id >> 1);
      b = b ^ (id >> 2);
      b = (b ^ (id >> 4)) & 1;
      #20;                                            // one processor, a dozen instructions a moment: let it catch up
      sum = (id >> 1) ^ (id >> 3);
      sum = sum ^ (id >> 4);
      sum = (sum ^ (id >> 5) ^ 1) & 1;
      id = id | (b << 6) | (sum << 7);
      #30;
      tx = 0; #(BIT * 13);                            // the break
      tx = 1; #BIT;
      b = 16'h55; send();
      b = id; send();
      sum = id;
      if ((id & 63) > 59) sum = 0;
      #20;
      repeat (n) begin
        host_get(0, b);
        sum = sum + b;
        if (sum > 255) sum = sum - 255;
        send();
      end
      b = sum ^ 255; send();
    end
  end
endmodule
