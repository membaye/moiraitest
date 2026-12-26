// SPDX-License-Identifier: Apache-2.0
// The host side of a Moirai program, for simulation.  On the chip these are the
// FIFOs and flags behind the SPI port; tools/mosv.py compiles the calls to pop,
// push, pushw and sig.  A simulator runs this file instead.
package moirai;
  logic [7:0] rx_data [0:4095];          // four channels of up to 1024 bytes
  int rx_n [0:3];
  int rx_i [0:3];
  event host_ev;
  integer host_log = 1;                  // where host_put, host_put16 and host_sig write (1 = the console)

  // Take the next byte the host sent on a channel; wait for one if there is none.
  task automatic host_get(input int ch, output logic [15:0] v);
    while (rx_i[ch] >= rx_n[ch]) @(host_ev);
    v = {8'h00, rx_data[ch * 1024 + rx_i[ch]]}; rx_i[ch] = rx_i[ch] + 1;
  endtask
  // True if the host has sent nothing more on a channel.
  function automatic logic host_empty(input int ch);
    return rx_i[ch] >= rx_n[ch];
  endfunction
  // Send the host a byte, a 16-bit word, or raise flag bits.  Each is stamped with the time.
  task automatic host_put(input int ch, input logic [15:0] v);
    $fdisplay(host_log, "PUT %0t %0d %0d", $time, ch, v[7:0]);
  endtask
  task automatic host_put16(input int ch, input logic [15:0] v);
    $fdisplay(host_log, "PUTW %0t %0d %0d", $time, ch, v);
  endtask
  task automatic host_sig(input int n);
    $fdisplay(host_log, "SIG %0t %0d 0", $time, n);
  endtask
  // For a testbench: queue a byte for the program to host_get.
  task automatic host_load(input int ch, input logic [7:0] v);
    rx_data[ch * 1024 + rx_n[ch]] = v; rx_n[ch] = rx_n[ch] + 1; -> host_ev;
  endtask
endpackage
