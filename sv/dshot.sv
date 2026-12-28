// SPDX-License-Identifier: Apache-2.0
// DShot600, the digital throttle signal of drone motor controllers.  The host
// sends a throttle value in two bytes, high byte first (11 bits of throttle and
// the telemetry-request bit below them).  The program works out the 4-bit
// checksum and sends the 16-bit frame, most significant bit first: a bit is
// 1.67 us long, high for three quarters of it for a 1 and three eighths for a 0.
module dshot ((* pin = 8 *) output logic esc);        // uo[0]
  import moirai::*;
  localparam int BIT = 100, T1H = 75, T0H = 37;       // clock cycles at 60 MHz
  logic [15:0] v, lo, f;

  initial begin
    esc = 0; #BIT;
    forever begin
      host_get(0, v);
      host_get(0, lo);
      v = (v << 8) | lo;                              // twelve bits
      f = v ^ (v >> 4);
      f = (f ^ (v >> 8)) & 15;                        // the checksum: the three nibbles XORed
      f = (v << 4) | f;
      #20;                                            // the sums took the processor a few cycles: let it catch up
      repeat (16) begin
        esc = 1;                 #T0H;
        esc = f[15]; f = f << 1; #(T1H - T0H);
        esc = 0;                 #(BIT - T1H);
      end
      #(BIT * 2);                                     // frames are kept apart
    end
  end
endmodule
