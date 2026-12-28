// SPDX-License-Identifier: Apache-2.0
// Morse code.  The host sends each letter as two bytes: how many signs it has,
// and the signs, first sign in the top bit, 1 for a dash.  A count of 0 is the
// space between words.  A dot is one unit, a dash three; one unit between signs,
// three between letters, seven between words.
module morse ((* pin = 8 *) output logic key);        // uo[0]
  import moirai::*;
  localparam int UNIT = 60000;                        // 1 ms here; a hand sends 60 to 100 ms, by a loop around this
  logic [15:0] n, s;

  initial begin
    key = 0; #8;
    forever begin
      host_get(0, n);
      host_get(0, s);
      if (n == 0) #(UNIT * 4);                        // with the three after the last letter: seven
      else begin
        s = s << 8;
        while (n != 0) begin
          key = 1; #UNIT;
          if (s[15]) #(UNIT * 2);
          key = 0; #UNIT;
          s = s << 1;
          n = n - 1;
        end
        #(UNIT * 2);
      end
    end
  end
endmodule
