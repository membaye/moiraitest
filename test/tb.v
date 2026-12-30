`default_nettype none
`timescale 1ns / 1ps

/* This testbench just instantiates the module and makes some convenient wires
   that can be driven / tested by the cocotb test.py.
*/
module tb ();

`ifdef WAVES
  // Dump the signals to a FST file. You can view it with gtkwave or surfer.
  initial begin
    $dumpfile("tb.fst");
    $dumpvars(0, tb);
    #1;
  end
`endif

`ifdef SDF_FILE
  // Gate level with the layout's delays: every cell gets its own from the flow's SDF file, with the wires'
  // delays moved into the cells (sdf_fold.py; the Makefile's SDF=).
  initial $sdf_annotate(`SDF_FILE, user_project);
`endif

  // Wire up the inputs and outputs:
  reg clk;
  reg rst_n;
  reg ena;
  reg [7:0] ui_in;
  reg [7:0] uio_in;
  wire [7:0] uo_out;
  wire [7:0] uio_out;
  wire [7:0] uio_oe;

`ifdef SDF_FILE
  // How long after the clock's rising edge do the outputs still move?  Each new longest time is printed.
  // The tests read the outputs on the falling edge (test/host.py), which has to come after the last of them.
  realtime t_clk = 0, t_out = 0;
  always @(posedge clk) t_clk = $realtime;
  always @(uo_out or uio_out or uio_oe)
    if (rst_n === 1'b1 && $realtime - t_clk > t_out) begin
      t_out = $realtime - t_clk; $display("SDF: an output moved %0.3f ns after the clock", t_out);
    end
`endif

  // Replace tt_um_moirai with your module name:
  tt_um_moirai user_project (
      .ui_in  (ui_in),    // Dedicated inputs
      .uo_out (uo_out),   // Dedicated outputs
      .uio_in (uio_in),   // IOs: Input path
      .uio_out(uio_out),  // IOs: Output path
      .uio_oe (uio_oe),   // IOs: Enable path (active high: 0=input, 1=output)
      .ena    (ena),      // enable - goes high when design is selected
      .clk    (clk),      // clock
      .rst_n  (rst_n)     // not reset
  );

endmodule
