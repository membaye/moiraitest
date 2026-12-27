// SPDX-License-Identifier: Apache-2.0
// 1-Wire controller, standard speed, on one open-drain pin.
// The host sends a command: 0 resets the bus and gets back 1 if a device
// answered; 1 and a byte writes that byte; 2 reads a byte and gets it back.
module onewire ((* pin = 0, open_drain *) output logic dq_o, (* pin = 0 *) input dq);
  import moirai::*;
  localparam int US = 60;               // clock cycles in a microsecond
  logic [15:0] c, d, p;

  initial begin
    dq_o = 1;
    forever begin
      host_get(0, c);
      #US;
      if (c == 0) begin                 // reset: 480 us low, then is anyone pulling the line down?
        dq_o = 0; #(480 * US);
        dq_o = 1; #(70 * US);
        p = 0;
        if (!dq) p = 1;
        #(410 * US);
        host_put(0, p);
      end else if (c == 1) begin        // write, least significant bit first
        host_get(0, d);
        repeat (8) begin
          dq_o = 0;                 #(6 * US);
          dq_o = d[0]; d = d >> 1;  #(54 * US);      // a 1 lets go after 6 us, a 0 holds on for 60
          dq_o = 1;                 #(10 * US);
        end
      end else begin                    // read: a short low, let go, look 15 us after the start
        repeat (8) begin
          dq_o = 0; #(6 * US);
          dq_o = 1; #(9 * US);
          d = {dq, d[15:1]}; #(55 * US);
        end
        host_put(0, d >> 8);
      end
    end
  end
endmodule
