// SPDX-License-Identifier: Apache-2.0
// I2S, the audio link between converters and processors, as the transmitter
// and clock source.  The host sends samples as two bytes, high byte first,
// left and right in turn.  Sixteen bits a channel, most significant bit first,
// one bit clock after the word select changes; data changes on the falling
// bit clock and is taken on the rising one.  1.5 MHz bit clock: 46.9 kHz.
module i2s ((* pin = 8 *) output logic bclk,          // uo[0]
            (* pin = 9 *) output logic ws,            // uo[1], low = left
            (* pin = 10 *) output logic sd);          // uo[2]
  import moirai::*;
  localparam int HALF = 20;
  logic [15:0] s, lo, next;

  task automatic word(input logic level);            // fifteen bits of s, then the last one as the other channel begins
    ws = level;
    repeat (15) begin
      #HALF; bclk = 1; #HALF; bclk = 0;
      sd = s[15]; s = s << 1;
    end
    host_get(0, next); host_get(0, lo);
    next = (next << 8) | lo;
    #HALF; bclk = 1; #HALF; bclk = 0;
    sd = s[15];
    s = next;
  endtask

  initial begin
    bclk = 0; ws = 1; sd = 0;
    host_get(0, s); host_get(0, lo);
    s = (s << 8) | lo;
    #HALF;
    forever begin
      word(0);                                        // the word select moves one bit before the word does
      word(1);
    end
  end
endmodule
