// SPDX-License-Identifier: Apache-2.0
// MDIO, the management bus of Ethernet PHYs (IEEE 802.3 clause 22), writing a
// register: 32 ones, start 01, write 01, five bits of PHY address, five of
// register address, turn-around 10, sixteen bits of data, most significant
// first.  Data changes while the clock is low and is taken at its rising edge.
// The host sends the PHY address, the register address, and the data, high byte first.
module mdio ((* pin = 8 *) output logic mdc,          // uo[0]
             (* pin = 9 *) output logic md);          // uo[1]
  import moirai::*;
  localparam int H = 12;                              // half a clock: 2.5 MHz at 60 MHz
  logic [15:0] p, r, hi, lo, w;

  task automatic word();                              // the sixteen bits of w
    repeat (16) begin
      md = w[15]; mdc = 0; #H;
      mdc = 1; #H;
      w = w << 1;
    end
  endtask

  initial begin
    mdc = 0; md = 1;
    forever begin
      host_get(0, p);
      host_get(0, r);
      host_get(0, hi);
      host_get(0, lo);
      #20;
      w = 16'hffff; word();
      w = 16'hffff; word();
      w = 16'h5002 | ((p & 31) << 7);
      #20;                                            // (the clock may rest low as long as it likes)
      w = w | ((r & 31) << 2);
      #20;
      word();
      w = (hi << 8) | lo;
      #20;
      word();
      mdc = 0; md = 1; #(H * 4);
    end
  end
endmodule
