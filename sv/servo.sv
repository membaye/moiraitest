// SPDX-License-Identifier: Apache-2.0
// A model-making servo: a pulse every 20 ms whose width, 1 to 2 ms, is the
// position.  The host sends the position, 0 to 255; it holds until the next.
// Two threads: one keeps the pulses coming, the other waits for the host.
module servo ((* pin = 8 *) output logic pulse);      // uo[0]
  import moirai::*;
  localparam int MS = 60000;                          // one millisecond at 60 MHz
  localparam int STEP = MS / 256;
  logic [15:0] pos, n, m;

  initial begin
    pos = 128;                                        // the middle, until the host says otherwise
    forever begin host_get(0, pos); #100; end
  end

  initial begin
    pulse = 0; #8;
    forever begin
      n = pos & 255;                                  // worked out while the line is low:
      m = 255 - n;                                    // the pulse itself is then nothing but waiting
      #8;
      pulse = 1; #MS;
      repeat (n) #STEP;
      pulse = 0;
      repeat (m) #STEP;
      repeat (18) #MS;
    end
  end
endmodule
