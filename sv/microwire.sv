// SPDX-License-Identifier: Apache-2.0
// Microwire, the three-wire bus of 93Cxx EEPROMs: chip select high, a start
// bit, two bits of opcode, the address, and for a write sixteen bits of data,
// most significant first; the memory takes each bit at the rising clock.
// The host sends the opcode (0 with address 0xC0 enables writing, 1 writes,
// 3 erases), the address, and the data, high byte first.
module microwire ((* pin = 8 *) output logic cs,      // uo[0]
                  (* pin = 9 *) output logic sk,      // uo[1]
                  (* pin = 10 *) output logic si);    // uo[2]
  import moirai::*;
  localparam int H = 30;                              // half a clock: 1 MHz at 60 MHz
  logic [15:0] op, a, hi, lo, w, n;

  task automatic bits();                              // the top n bits of w
    while (n != 0) begin
      si = w[15]; sk = 0; #H;
      sk = 1; #H;
      w = w << 1;
      n = n - 1;
    end
  endtask

  initial begin
    cs = 0; sk = 0; si = 0; #8;
    forever begin
      host_get(0, op);
      host_get(0, a);
      host_get(0, hi);
      host_get(0, lo);
      #20;
      w = 16'h8000 | ((op & 3) << 13) | ((a & 255) << 5);
      #20;
      cs = 1; #H;
      n = 11; bits();                                 // start, opcode, eight bits of address
      if (op == 1) begin w = (hi << 8) | lo; n = 16; #20; bits(); end
      sk = 0; si = 0; #H;
      cs = 0; #(H * 8);
    end
  end
endmodule
