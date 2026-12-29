// Properties of moirai_host (the host port), included at the end of the module when FORMAL is defined.
// The SPI master is free: chip select, clock and data may do anything in any cycle (they arrive here
// already synchronised).  So are the chip's answers: when a program word, a data word or a thread start is
// taken, what the memory holds, how full the FIFOs are.
//
// The properties are the protocol in the file header, written against a receiver of our own that only
// knows SPI: bytes, counted from chip select.
  reg f_init = 1'b1;
  always @(posedge clk) f_init <= 1'b0;
  always @* if (f_init) assume (!rst_n);                    // the run starts from reset

  // What the rest of the chip does with the three handshakes: an acknowledge only answers a request
  // (project.v for a program word; the proofs of the core and of the trace memory assert the other two),
  // and the memory's comes in the cycle after the write, once.
  reg f_hack = 1'b0, f_hwas = 1'b0;
  always @(posedge clk) begin f_hack <= rst_n && h_wr_ack; f_hwas <= rst_n && h_wr; end
  always @* begin
    if (mw_ack)    assume (mw_req);
    if (spawn_ack) assume (spawn_req);
    if (h_wr_ack)  assume (f_hwas && !f_hack);
  end

  // ------------------------------------------------------------ an SPI receiver of our own
  reg        f_sckq = 1'b0;
  always @(posedge clk) f_sckq <= rst_n && sck;
  wire       f_rise = !csn && sck && !f_sckq;
  wire       f_fall = !csn && !sck && f_sckq;
  reg  [2:0] f_bit = 3'd0;                                  // bits of the present byte taken so far
  reg  [6:0] f_sh;
  reg        f_have = 1'b0;                                 // the first byte of this transfer is in
  reg  [7:0] f_cmd;                                         // and this is it
  reg  [3:0] f_i = 4'd0;                                    // where the next data byte belongs (see the file header)
  reg  [23:0] f_p;                                          // the three data bytes before the present one
  wire [7:0] f_b    = {f_sh, mosi};
  wire       f_done = f_rise && f_bit == 3'd7;              // a byte is complete in this cycle
  wire       f_data = f_done && f_have;                     // a data byte
  wire       f_wr   = f_data && f_cmd[7];                   // of a write
  wire [6:0] f_a    = f_cmd[6:0];
  always @(posedge clk)
    if (!rst_n || csn) begin f_bit <= 3'd0; f_have <= 1'b0; f_i <= 4'd0; end
    else begin
      if (f_rise) begin f_sh <= f_b[6:0]; f_bit <= f_bit + 3'd1; end
      if (f_done && !f_have) begin f_have <= 1'b1; f_cmd <= f_b; f_i <= 4'd0; end
      if (f_data) begin
        f_p <= {f_p[15:0], f_b};
        // program memory: two address bytes, then words of four; data memory: words of four;
        // a thread start: two bytes, and again; everything else: bytes in a row
        f_i <= (f_a == 7'h08 && f_i == 4'd5) ? 4'd2 : (f_a == 7'h09 && f_i == 4'd3) ? 4'd0 :
               (f_wr && f_a == 7'h04 && f_i == 4'd1) ? 4'd0 : (f_i == 4'd15) ? 4'd15 : f_i + 4'd1;
      end
    end
  // A new address for program words, begun while a word still waits at the old one, may be spoilt when
  // that word is taken and the old address steps on.  The host has then written on top of a waiting
  // word, which raises "write lost"; f_dirty marks such a transfer.
  reg f_dirty = 1'b0;
  always @(posedge clk)
    if (!rst_n || csn) f_dirty <= 1'b0;
    else if (f_wr && f_a == 7'h08 && f_i == 4'd0 && mw_req && !mw_ack) f_dirty <= 1'b1;
  // (the port's own bookkeeping agrees with it; the induction needs to know)
  always @(posedge clk) if (rst_n) begin
    assert (sck_q == f_sckq && bitn == f_bit && have_cmd == f_have && idx == f_i);
    if (f_bit != 3'd0) assert (((sh ^ f_sh) & ((7'd1 << f_bit) - 7'd1)) == 7'd0);
    if (f_have) assert (cmd == f_cmd);
    if (f_have && f_cmd == 8'h84) assert (f_i <= 4'd1);
    if (f_have && f_a == 7'h08) assert (f_i <= 4'd5);
    if (f_have && f_a == 7'h09) assert (f_i <= 4'd3);
    if (f_dirty) assert (f_have && f_cmd == 8'h88 && lost);
    // the first bytes of a value of several bytes are where the last one will find them
    if (f_have && f_cmd[7]) begin
      if (f_a == 7'h04 && f_i == 4'd1) assert (spawn_frame == f_p[2:1] && spawn_pc[8] == f_p[0]);
      if (f_a == 7'h05 && f_i == 4'd1) assert (cfg_maska[15:8] == f_p[7:0]);
      if (f_a == 7'h05 && f_i == 4'd3) assert (cfg_maskb[15:8] == f_p[7:0]);
      if (f_a == 7'h05 && f_i == 4'd6) assert (cfg_split[8] == f_p[0]);
      if (f_a == 7'h05 && f_i == 4'd8) assert (cfg_post[8] == f_p[0]);
      if ((f_a == 7'h06 || f_a == 7'h0A) && f_i == 4'd1) assert (ph == f_p[0]);
      if (f_a == 7'h08 && f_i == 4'd1 && !f_dirty) assert (mw_addr[8] == f_p[0]);
      if (f_a == 7'h08 && f_i == 4'd1 && mw_req) assert (f_dirty);
      if ((f_a == 7'h08 && f_i == 4'd3) || (f_a == 7'h09 && f_i == 4'd1)) assert (mw_data[7:0] == f_p[7:0]);
      if ((f_a == 7'h08 && f_i == 4'd4) || (f_a == 7'h09 && f_i == 4'd2)) assert (mw_data[15:0] == f_p[15:0]);
      if ((f_a == 7'h08 && f_i == 4'd5) || (f_a == 7'h09 && f_i == 4'd3)) assert (mw_data[23:0] == f_p);
    end
  end

  // ------------------------------------------------------------ 1. what the host writes
  // One cycle after a data byte, its effect is there, and at no other time.
  reg        f_w = 1'b0, f_was = 1'b0;                      // a data byte of a write was completed last cycle
  reg  [6:0] f_wa;
  reg  [3:0] f_wi;
  reg  [7:0] f_wb;
  reg  [23:0] f_wp;
  always @(posedge clk) begin
    f_was <= rst_n;
    f_w <= rst_n && f_wr; f_wa <= f_a; f_wi <= f_i; f_wb <= f_b; f_wp <= f_p;
  end
  wire f_ctl = f_w && f_wa == 7'h00;
  // The latency is 1 to 16 whatever the host writes: the proofs of the kernel assume exactly this.
  reg f_seen = 1'b0;
  always @(posedge clk) begin
    f_seen <= f_seen | ~rst_n;
    if (f_seen && rst_n) assert (cfg_lat >= 5'd1 && cfg_lat <= 5'd16);
  end
  always @(posedge clk) if (rst_n && f_was) begin
    // control: five pulses
    assert (kill_all  == (f_ctl && f_wb[0]));
    assert (clr_flags == (f_ctl && f_wb[1]));
    assert (h_arm     == (f_ctl && f_wb[2]));
    assert (h_freeze  == (f_ctl && f_wb[3]));
    assert (h_reset   == (f_ctl && f_wb[4]));
    // a byte for FIFO c: pushed once, to that FIFO
    assert (tx_push == ((f_w && f_wa[6:2] == 5'b00100) ? (4'd1 << f_wa[1:0]) : 4'd0));
    if (|tx_push) assert (tx_din == f_wb);
    // the two pointers: a pulse with the nine bits sent
    assert (h_rp_set   == (f_w && f_wa == 7'h06 && f_wi == 4'd1));
    assert (h_addr_set == (f_w && f_wa == 7'h0A && f_wi == 4'd1));
    if (h_rp_set || h_addr_set) assert (h_ptr == {f_wp[0], f_wb});
    // settings
    if (f_w && f_wa == 7'h01) assert (cfg_lat == ((f_wb[4:0] == 5'd0) ? 5'd1 : (f_wb[4:0] > 5'd16) ? 5'd16 : f_wb[4:0]));
    if (f_w && f_wa == 7'h02) assert (cfg_od == f_wb);
    if (f_w && f_wa == 7'h05 && f_wi == 4'd1) assert (cfg_maska == {f_wp[7:0], f_wb});
    if (f_w && f_wa == 7'h05 && f_wi == 4'd3) assert (cfg_maskb == {f_wp[7:0], f_wb});
    if (f_w && f_wa == 7'h05 && f_wi == 4'd4) assert ({cfg_mark, cfg_det, cfg_wrap} == f_wb[2:0]);
    if (f_w && f_wa == 7'h05 && f_wi == 4'd6) assert (cfg_split == {f_wp[0], f_wb});
    if (f_w && f_wa == 7'h05 && f_wi == 4'd8) assert (cfg_post == {f_wp[0], f_wb});
  end
  // Settings change at no other time.
  reg [4:0] f_lat; reg [7:0] f_od; reg [15:0] f_ma, f_mb; reg [2:0] f_md; reg [8:0] f_sp, f_po;
  always @(posedge clk) begin
    f_lat <= cfg_lat; f_od <= cfg_od; f_ma <= cfg_maska; f_mb <= cfg_maskb;
    f_md <= {cfg_mark, cfg_det, cfg_wrap}; f_sp <= cfg_split; f_po <= cfg_post;
  end
  always @(posedge clk) if (rst_n && f_was) begin
    if (!(f_w && f_wa == 7'h01)) assert (cfg_lat == f_lat);
    if (!(f_w && f_wa == 7'h02)) assert (cfg_od == f_od);
    if (!(f_w && f_wa == 7'h05)) assert ({cfg_maska, cfg_maskb, cfg_mark, cfg_det, cfg_wrap, cfg_split, cfg_post}
                                         == {f_ma, f_mb, f_md, f_sp, f_po});
  end

  // ------------------------------------------------------------ 2. the three things that wait to be taken
  // A thread start: asked for with the frame and address sent, until a thread is free or the host kills.
  // A program word and a data word: offered with the four bytes sent, at the address sent (which then
  // advances), until taken.  While one waits, nothing about it changes, unless the host sends on top of
  // it: then "write lost" is raised.
  wire f_new_start = f_w && f_wa == 7'h04 && f_wi == 4'd1;
  wire f_new_prog  = f_w && f_wa == 7'h08 && f_wi == 4'd5;
  wire f_new_data  = f_w && f_wa == 7'h09 && f_wi == 4'd3;
  reg  f_sreq, f_mreq, f_hreq, f_sack, f_mack, f_lost, f_kill, f_clr, f_full;
  reg  [8:0] f_spc, f_maddr; reg [1:0] f_sfr; reg [31:0] f_mdata;
  always @(posedge clk) begin
    f_sreq <= spawn_req; f_mreq <= mw_req; f_hreq <= h_wr; f_sack <= spawn_ack; f_mack <= mw_ack;
    f_spc <= spawn_pc; f_sfr <= spawn_frame; f_maddr <= mw_addr; f_mdata <= mw_data;
    f_lost <= lost; f_kill <= f_wr && f_a == 7'h00 && f_b[0]; f_clr <= f_wr && f_a == 7'h00 && f_b[1];
    f_full <= |(tx_push & tx_full);
  end
  // what the host sent on top of something still waiting, last cycle
  wire f_over = (f_w && f_wa == 7'h04 && f_sreq && !f_sack) |
                (f_w && f_wa == 7'h08 && ((f_mreq && !f_mack) || (f_hreq && !f_hack && f_wi >= 4'd2))) |
                (f_w && f_wa == 7'h09 && ((f_mreq && !f_mack) || (f_hreq && !f_hack))) |
                (f_w && f_wa == 7'h0A && f_wi == 4'd1 && f_hreq && !f_hack);
  always @(posedge clk) if (rst_n && f_was) begin
    // a start
    if (f_new_start) assert (spawn_req && spawn_pc == {f_wp[0], f_wb} && spawn_frame == f_wp[2:1]);
    else if (f_ctl && f_wb[0]) assert (!spawn_req);
    else assert (spawn_req == (f_sreq && !f_sack));
    if (f_sreq && !f_sack && !(f_w && f_wa == 7'h04)) assert (spawn_pc == f_spc && spawn_frame == f_sfr);
    // a program word
    if (f_new_prog) assert (mw_req && mw_data == {f_wp, f_wb});
    else assert (mw_req == (f_mreq && !f_mack));
    if (f_w && f_wa == 7'h08 && f_wi == 4'd1) begin if (!f_dirty) assert (mw_addr == {f_wp[0], f_wb}); end
    else if (!(f_w && f_wa == 7'h08 && f_wi == 4'd0)) assert (mw_addr == (f_mack ? f_maddr + 9'd1 : f_maddr));
    // a data word
    if (f_new_data) assert (h_wr && mw_data == {f_wp, f_wb});
    else assert (h_wr == (f_hreq && !f_hack));
    // the word that waits is not touched unless the host sends more
    if (!(f_w && ((f_wa == 7'h08 && f_wi >= 4'd2) || f_wa == 7'h09))) assert (mw_data == f_mdata);
    // the flag: raised by exactly these, lowered by "clear flags"
    if (f_ctl && f_wb[1]) assert (!lost);
    else assert (lost == (f_lost | f_over | f_full));
  end

  // ------------------------------------------------------------ 3. what the host reads
  // A byte is chosen on the falling clock edge that begins it and sent most significant bit first.
  // f_cur is the byte the protocol says should be on its way.
  reg  [7:0]  f_cur;
  reg         f_sending = 1'b0;                             // a read is past its command byte and its first load
  reg  [31:0] f_word;                                       // the memory word being sent
  reg         f_wv;                                         // and whether it had arrived when it was taken
  reg  [8:0]  f_swp, f_srp; reg [5:0] f_sst;                // the trace state as it was when its read began
  wire        f_load = f_fall && f_bit == 3'd0 && f_have && !f_cmd[7];
  reg  [7:0]  f_exp;
  always @* begin
    case (f_a)
      7'h00: f_exp = 8'h4E;
      7'h01: f_exp = flags;
      7'h02: f_exp = active[7:0];
      7'h03: f_exp = active[15:8];
      7'h06: f_exp = (f_i == 4'd0) ? {7'd0, f_swp[8]} : (f_i == 4'd1) ? f_swp[7:0] :
                     (f_i == 4'd2) ? {7'd0, f_srp[8]} : (f_i == 4'd3) ? f_srp[7:0] : {2'd0, f_sst};
      7'h07: f_exp = {3'd0, max_lag};
      7'h09: f_exp = (f_i[1:0] == 2'd0) ? h_q[31:24] : (f_i[1:0] == 2'd1) ? f_word[23:16] :
                     (f_i[1:0] == 2'd2) ? f_word[15:8] : f_word[7:0];
      7'h1C, 7'h1D, 7'h1E, 7'h1F: f_exp = (8'd1 << FIFO_AW) - {3'd0, tx_level[5*f_a[1:0] +: 5]};
      default: f_exp = 8'h00;
    endcase
  end
  always @(posedge clk)
    if (!rst_n || csn) f_sending <= 1'b0;
    else begin
      if (f_load) begin f_cur <= f_exp; f_sending <= 1'b1; end
      if (f_load && f_a == 7'h09 && f_i[1:0] == 2'd0) begin f_word <= h_q; f_wv <= h_qv; end
      if (f_done && !f_have && f_b == 8'h06) begin f_swp <= wp; f_srp <= rp; f_sst <= {lost, stale, tstat}; end
    end
  // how many bits of f_cur have gone
  wire [2:0] f_gone = !f_sckq ? f_bit : (f_bit == 3'd0) ? 3'd7 : f_bit - 3'd1;
  always @(posedge clk) if (rst_n) begin
    if (f_sending) assert (f_have && !f_cmd[7]);
    if (f_have && !f_cmd[7] && !f_sending) assert (f_i == 4'd0 && f_bit == 3'd0 && f_sckq);
    if (f_sending && !csn) assert (so == (f_cur << f_gone));
    if (f_sending && f_rise) assert (miso == f_cur[3'd7 - f_bit]);          // the bit the master samples
    if (f_have && f_cmd == 8'h06) assert (s_wp == f_swp && s_rp == f_srp && s_st == f_sst);
    if (f_sending && f_a == 7'h09 && !f_cmd[7] && (f_i[1:0] != 2'd0 || f_bit != 3'd0 || !f_sckq))
      assert (hold == f_word[23:0] && hv == f_wv);
  end
  always @* assert (hflag == (stale | lost));                // either flag shows on the pin that asks for attention
  // A memory word counts as read when its second byte begins.  Then, and only then, the next word is asked
  // for; and if the word had not arrived when it was taken, "word not ready" is raised.  It is lowered by
  // setting the memory address or by "clear flags", and by nothing else.
  reg f_took = 1'b0, f_tookv, f_stale;
  always @(posedge clk) begin
    f_took <= rst_n && f_load && f_a == 7'h09 && f_i[1:0] == 2'd1; f_tookv <= f_wv; f_stale <= stale;
  end
  always @(posedge clk) if (rst_n && f_was) begin
    assert (h_next == f_took);
    if ((f_ctl && f_wb[1]) || (f_w && f_wa == 7'h0A && f_wi == 4'd1)) assert (!stale);
    else assert (stale == (f_stale | (f_took && !f_tookv)));
  end

`ifdef F_COVER
  always @(posedge clk) if (rst_n) begin
    cover (f_took && !f_tookv);                                              // a word sent before it had arrived
    cover (f_sending && f_a == 7'h09 && f_i == 4'd3 && f_done && f_word == 32'hA1B2C3D4 && f_wv);
    cover (f_full);                                                          // a byte for a full FIFO
    cover (f_new_data && mw_data == 32'h600DF00D);                           // a data word, offered whole
    cover (f_new_start && spawn_pc == 9'h155);
  end
`endif
