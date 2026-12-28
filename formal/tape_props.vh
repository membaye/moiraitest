// Properties of moirai_tape (the trace and data memory), included at the end of the module when FORMAL is
// defined.  The SRAM is not in this module: it is modelled here for one word, at an address the solver may
// choose, which is every word.  Everything else around the module is free: the pins, the core's records
// and stores, the host's reads, writes and commands, in any cycle.
  reg f_init = 1'b1;
  always @(posedge clk) f_init <= 1'b0;
  always @* if (f_init) assume (!rst_n);                    // the run starts from reset

  // The core offers a record or a store only when told there is room: an instruction that finds none has
  // no effect and is fetched again (moirai_core.v, "retry").
  always @* begin
    if (rec_v)  assume (rec_free);
    if (dm_put) assume (dm_put_free);
  end

  // ------------------------------------------------------------ one word of the SRAM, any word
  (* anyconst *) reg [AW-1:0] f_a;
  reg [31:0] f_m;                                           // what the SRAM holds there (anything at first)
  always @(posedge clk)
    if (mem_en && mem_we && mem_addr == f_a) f_m <= (f_m & ~mem_bm) | (mem_d & mem_bm);
  // a word read is on the SRAM's output in the next cycle
  reg        f_rd = 1'b0;
  reg [31:0] f_rdv;
  always @(posedge clk) begin
    f_rd  <= mem_en && !mem_we && mem_addr == f_a;
    f_rdv <= f_m;
  end
  always @* if (f_rd) assume (mem_q == f_rdv);

  // ------------------------------------------------------------ 1. what the word should be
  // f_s is the word as its writers leave it, each write applied in the cycle it is made: a record, a word
  // from the host, a half from a thread.  (A thread's store is made when the instruction runs; it reaches
  // the SRAM later, when the port is free.)
  wire        f_put  = dm_put && dm_addr[AW:1] == f_a;
  wire        f_pend = put_v && put_a[AW:1] == f_a;
  wire [31:0] f_wr   = (mem_en && mem_we && !put_wr && mem_addr == f_a) ? mem_d : f_s;
  reg  [31:0] f_s;
  always @(posedge clk)
    if (!rst_n) f_s <= (mem_en && mem_we && mem_addr == f_a) ? (f_m & ~mem_bm) | (mem_d & mem_bm) : f_m;
    else        f_s <= !f_put ? f_wr : dm_addr[0] ? {dm_d, f_wr[15:0]} : {f_wr[31:16], dm_d};
  // The one case with no order to keep: a record written onto a word while a thread's store to that word
  // is still waiting.  The store then lands on top of the record.  Thread data belongs below the ring
  // (docs/TRACE.md); f_clash remembers that it happened to this word.
  reg f_clash = 1'b0;
  always @(posedge clk)
    if (!rst_n) f_clash <= 1'b0;
    else if (rec_wr && wp == f_a && f_pend) f_clash <= 1'b1;

  // What a thread sees: the SRAM word with the store that is still waiting already in it.
  wire [31:0] f_view = !f_pend ? f_m : put_a[0] ? {put_d, f_m[15:0]} : {f_m[31:16], put_d};

  always @(posedge clk) if (rst_n) begin
    // no write is lost and none is made up
    if (!f_clash) assert (f_view == f_s);
    // the word a thread loads is that word
    if (head_v && head_a == f_a) assert (head_d == f_view);
    if (dm_hit && dm_addr[AW:1] == f_a && !f_clash)
      assert (dm_q == (dm_addr[0] ? f_s[31:16] : f_s[15:0]));
    // the word the host is given is the word in the SRAM, whenever the port says it has it
    if (hq_v && h_addr == f_a) assert (hq == f_m);
    if (hq_v && h_addr == f_a && !f_pend && !f_clash) assert (h_q == f_s);
    // (what the induction needs: a read on its way is a read of the right address, of a word still unchanged)
    assert (!(rd_host && rd_head));
    if (rd_host) assert (f_rd == (h_addr == f_a));
    if (rd_head) assert (f_rd == (rd_a == f_a));
    if (f_rd) assert (f_rdv == f_m);
  end

  // ------------------------------------------------------------ 2. one access a cycle, and whose
  always @* if (rst_n) begin
    assert (rec_wr + put_wr + hd_rd + hw_wr + hq_rd <= 1);
    assert (mem_en == (rec_wr | put_wr | hd_rd | hw_wr | hq_rd));
    assert (mem_we == (rec_wr | put_wr | hw_wr));
    if (put_wr) assert (mem_addr == put_a[AW:1] && mem_bm == (put_a[0] ? 32'hFFFF0000 : 32'h0000FFFF)
                        && (put_a[0] ? mem_d[31:16] : mem_d[15:0]) == put_d);
    if (rec_wr) assert (mem_addr == wp && mem_bm == 32'hFFFFFFFF);
    if (hw_wr)  assert (mem_addr == h_addr && mem_d == h_wdata && mem_bm == 32'hFFFFFFFF);
    if (frozen) assert (!rec_wr);                           // a frozen ring is not written
  end

  // The host's word is acknowledged in the cycle after it was written, once (the host port's proof
  // assumes this).
  reg f_hw = 1'b0, f_ha = 1'b0, f_hwr = 1'b0;
  always @(posedge clk) begin f_hw <= rst_n && h_wr; f_ha <= rst_n && h_wr_ack; f_hwr <= rst_n && hw_wr; end
  always @(posedge clk) if (rst_n && f_hw | f_ha | f_hwr | h_wr_ack) begin
    assert (h_wr_ack == f_hwr);
    if (h_wr_ack) assert (f_hw && !f_ha);
  end

  // ------------------------------------------------------------ 3. records
  // A thread's record waits, unchanged, until it is written or the ring is frozen or emptied.
  // When the ring is full and may not overwrite, the record goes nowhere and the `full` flag says so.
  reg        f_wait = 1'b0, f_lost = 1'b0;
  reg [32:0] f_rec;
  always @(posedge clk) begin
    f_wait <= rst_n && pt_v && !leave_t && !frozen && !h_reset;
    f_lost <= rst_n && w_drop && !h_reset;
    f_rec  <= pt_r;
  end
  always @(posedge clk) if (rst_n) begin
    if (f_wait) assert (pt_v && pt_r == f_rec);
    if (f_lost) assert (ovf);
    if (w_data && leave_t) assert (mem_we && mem_addr == wp && mem_d == pt_r[31:0]);
  end
  // The other three sources keep one record each.  A new one that finds the last still waiting takes its
  // place, and the `edge lost` flag says so.  While the ring is frozen nothing waits, so nothing old can
  // turn up when it is armed again.
  reg f_da = 1'b0, f_db = 1'b0, f_ds = 1'b0, f_fz = 1'b0;
  always @(posedge clk) begin
    f_da <= rst_n && a_chg && pa_v && !leave_a && !frozen && !h_reset;
    f_db <= rst_n && b_chg && pb_v && !leave_b && !frozen && !h_reset;
    f_ds <= rst_n && spawn_ack && ps_v && !leave_s && !frozen && !h_reset;
    f_fz <= rst_n && frozen;
  end
  always @(posedge clk) if (rst_n) begin
    if (f_da || f_db || f_ds) assert (dropped);
    if (f_fz) assert (!pa_v && !pb_v && !ps_v && !pt_v);
  end
  // Every record is written after a word that holds the upper 28 bits of its time, with nothing but
  // records of that same epoch in between, at most 32 of them, since the trace was last armed.
  reg        f_epv = 1'b0;
  reg [27:0] f_ep;
  reg [5:0]  f_cnt;
  always @(posedge clk)
    if (!rst_n) f_epv <= 1'b0;
    else begin
      if (rec_wr && need_ep) begin f_epv <= 1'b1; f_ep <= mem_d[27:0]; f_cnt <= 6'd0; end
      else if (rec_wr) f_cnt <= f_cnt + 6'd1;
      if (arm) f_epv <= 1'b0;
    end
  always @(posedge clk) if (rst_n) begin
    if (rec_wr && need_ep) assert (mem_d[31:28] == 4'd2 && mem_d[27:0] == cur_ep);
    if (w_data) assert (f_epv && f_ep == cur_ep && f_cnt < 6'd32);
    if (ep_ok) assert (f_epv && f_ep == last_ep && f_cnt == {1'b0, anchor});
  end

  // ------------------------------------------------------------ 4. the ring stays where it was put
  // The host names the ring's first word and then empties it (test/host.py, trace_setup).  From then on,
  // with that first word left alone and the read pointer set only to places inside, both pointers stay
  // inside and no record is written below the first word.
  (* anyconst *) reg [AW-1:0] f_split;
  reg f_set = 1'b0;
  always @(posedge clk) if (!rst_n) f_set <= 1'b0; else if (h_reset) f_set <= 1'b1;
  always @* begin
    assume (cfg_split == f_split);
    if (h_rp_set) assume (h_ptr >= f_split);
  end
  always @(posedge clk) if (rst_n && f_set) begin
    assert (wp >= f_split && rp >= f_split);
    if (rec_wr) assert (mem_addr >= f_split);
  end

`ifdef F_COVER
  always @(posedge clk) if (rst_n) begin
    cover (hq_v && h_addr == f_a && f_s == 32'h12345678 && !f_pend);          // the host reads a word that was written
    cover (dm_hit && dm_addr == {f_a, 1'b1} && dm_q == 16'hBEEF && f_pend);   // a thread reads back a store still waiting
    cover (f_clash);
    cover (f_lost);
    cover (f_db);
    cover (w_data && leave_t && f_cnt == 6'd3);
    cover (f_set && rec_wr && wp == {AW{1'b1}} && f_split != 0);              // the ring wraps
  end
`endif
