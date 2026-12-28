// Properties of moirai_fifo, included at the end of the module when FORMAL is defined.
  reg f_init = 1'b1;
  always @(posedge clk) f_init <= 1'b0;
  always @* if (f_init) assume (!rst_n);

  // Take any position f_i in the stream of bytes.  The byte pushed there is the byte popped there.
  (* anyconst *) reg [AW:0] f_i;
  reg       f_in = 1'b0;
  reg [7:0] f_v;
  wire [AW:0] f_ahead = f_i - rp;                         // bytes before it still in the queue
  always @(posedge clk)
    if (!rst_n || clr) f_in <= 1'b0;
    else begin
      if (push && !full && wp == f_i) begin f_in <= 1'b1; f_v <= din; end
      if (pop && ne && rp == f_i) f_in <= 1'b0;
    end
  // What is in the queue is what went in and has not come out: nothing appears from nowhere.
  reg [AW:0] f_n = 0;
  always @(posedge clk)
    if (!rst_n || clr) f_n <= 0;
    else f_n <= f_n + (push && !full) - (pop && ne);
  always @(posedge clk) if (rst_n) begin
    assert (level == f_n);
    assert (level <= (1 << AW));                          // never more than it holds
    assert (ne == (level != 0));
    assert (full == (level == (1 << AW)));
    if (f_in) begin
      assert (f_ahead < level);                           // still inside
      assert (m[f_i[AW-1:0]] == f_v);                     // and unchanged
      if (rp == f_i) assert (dout == f_v);                // at the head it is what comes out
    end
    cover (f_in && rp == f_i && level == (1 << AW));
  end
