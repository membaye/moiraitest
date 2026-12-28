// SPDX-License-Identifier: Apache-2.0
// TDM audio, the link that carries several channels on one data line: a bit
// clock, a frame sync pulse one bit long, and CH words of sixteen bits, most
// significant bit first, to the frame.  Data changes on the falling bit clock
// and is taken on the rising one; the sync pulse comes one bit before the
// frame, as the word select of I2S does.  The host sends samples as two
// bytes, high byte first.
// 3 MHz bit clock: with four channels, 46.9 kHz.
module tdm ((* pin = 8 *) output logic bclk,          // uo[0]
            (* pin = 9 *) output logic fs,            // uo[1]
            (* pin = 10 *) output logic sd);          // uo[2]
  import moirai::*;
  localparam int HALF = 10;
  localparam int CH = 4;
  logic [15:0] s, lo, next;

  task automatic word(input logic last);
    sd = s[15]; s = s << 1;
    #HALF; bclk = 1; #HALF; bclk = 0; fs = 0;
    repeat (14) begin
      sd = s[15]; s = s << 1;
      #HALF; bclk = 1; #HALF; bclk = 0;
    end
    sd = s[15]; fs = last;                          // the sync pulse goes with the last bit of a frame
    host_get(0, next); host_get(0, lo);             // the next word, while that bit is out
    s = (next << 8) | lo;
    #HALF; bclk = 1; #HALF; bclk = 0;
  endtask

  initial begin
    bclk = 0; fs = 0; sd = 0;
    host_get(0, s); host_get(0, lo);
    s = (s << 8) | lo;
    #HALF; fs = 1;
    #HALF; bclk = 1; #HALF; bclk = 0;
    forever begin
      repeat (CH - 1) word(0);
      word(1);
    end
  end
endmodule
