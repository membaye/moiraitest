// What fork, cut, usurp, join and end do to the family.  Included by core_props.vh when F_KIN is defined.
//
// The family proofs (family_props.vh) show that the ancestry is always a forest.  That is taken as given
// here, and with it the manual's five sentences are proved for any thread f_k:
//
//   spin    forks a thread: the lowest free number, at the same instant, with the forker as its parent and
//           the forker's ancestors as its own
//   cut     kills all my descendants, and nobody else
//   usurp   kills my parent and its other descendants, and takes its place: my ancestors are the parent's
//           from then on, and my descendants no longer count the parent among theirs
//   end     the thread is gone, from every ancestry too
//   join    waits until every descendant has finished: a thread that joins goes on at once exactly when it
//           has none left; one that waits has at least one; and it resumes when the last one ends, not
//           before, with the time of that end
//
// Each statement compares the state an instruction leaves with the state it found.  The forest is assumed
// of the state it found only, so a statement here cannot pass just because the state left behind is assumed
// to be in order.

  reg f_inv_q = 1'b1;
  always @(posedge clk) f_inv_q <= f_inv;
  always @* assume (f_inv_q);                               // the forest, a cycle ago (the family tasks prove it)

  (* anyconst *) reg [TW-1:0] f_k;                          // any thread
  always @* assume (f_k < NT);

  // has thread f_k a descendant that is alive?  has the thread in X?
  reg f_kkids, f_xkids;
  always @* begin : f_kids_blk
    integer j;
    f_kkids = 1'b0; f_xkids = 1'b0;
    for (j = 0; j < NT; j = j + 1) begin
      if (f_alive_v[j] && anc[j][f_k]) f_kkids = 1'b1;
      if (f_alive_v[j] && anc[j][xth]) f_xkids = 1'b1;
    end
  end

  // ---- the state an instruction found
  reg              f_v = 1'b0;                              // an instruction took effect last cycle, and no kill
  reg  [3:0]       f_op;
  reg              f_us, f_haspar, f_end, f_join, f_free, f_popw;
  reg  [TW-1:0]    f_x, f_p, f_slot, f_pp;
  reg  [NT-1:0]    f_ancx, f_ancp, f_anck;
  reg  [TW-1:0]    f_park;
  reg              f_kalive, f_kisx, f_kdesc, f_kpfam, f_kjoin, f_kwasfree;
  reg  [15:0]      f_xt;
  reg  [8:0]       f_tgt;
  reg  [1:0]       f_cfr;
  always @(posedge clk) begin
    f_v      <= rst_n && fx && !kill_all;
    f_op     <= op;       f_us <= ir[16];     f_haspar <= has_par;
    f_end    <= ended;    f_join <= joins;    f_free <= any_free;   f_popw <= pop_wait;
    f_x      <= xth;      f_p <= par[xth];    f_slot <= fslot;      f_pp <= par[par[xth]];
    f_ancx   <= anc[xth]; f_ancp <= anc[par[xth]];
    f_anck   <= anc[f_k]; f_park <= par[f_k];
    f_kalive <= f_alive_v[f_k];
    f_kisx   <= (f_k == xth);
    f_kdesc  <= f_alive_v[f_k] && anc[f_k][xth];                                    // a descendant of the thread in X
    f_kpfam  <= f_alive_v[f_k] && (f_k == par[xth] || anc[f_k][par[xth]]);          // its parent, or a descendant of the parent
    f_kjoin  <= rst_n && !kill_all && st[f_k] == S_JOIN;
    f_kwasfree <= !f_alive_v[f_k];
    f_xt     <= xt;       f_tgt <= ir[8:0];   f_cfr <= ir[13] ? ir[15:14] : xf;
  end
  wire f_cut   = f_v && f_op == O_CUT && !f_us;
  wire f_usurp = f_v && f_op == O_CUT && f_us && f_haspar;
  wire f_noop  = f_v && f_op == O_CUT && f_us && !f_haspar;   // usurp by a thread that has no parent
  wire f_fork  = f_v && f_op == O_SPIN && f_free;
  wire [NT-1:0] f_xbit = f_one << f_x;
  wire [NT-1:0] f_pbit = f_one << f_p;

  always @* if (rst_n) begin
    // (a thread in the pipeline is one that was ready and has not been parked since)
    if (xv) assert (st[xth] == S_READY);
    if (dv) assert (st[dth] == S_READY);

    // ---- spin: the child takes the lowest free number
    if (xv && op == O_SPIN && any_free)
      assert (fslot < NT && freev[fslot] && (freev & ((f_one << fslot) - f_one)) == {NT{1'b0}});
    if (f_fork) begin
      assert (st[f_slot] == S_READY && pc[f_slot] == f_tgt && tm[f_slot] == f_xt);      // there, at the same instant
      assert (cnt[f_slot] == 5'd0 && !tf[f_slot] && fr[f_slot] == f_cfr);
      assert (par[f_slot] == f_x);                                                      // the forker is its parent
      assert (anc[f_slot] == (f_end ? f_ancx : f_ancx | f_xbit));                       // (a forker that ends at once is nobody's ancestor)
    end
    // nobody appears from nowhere: a thread that was free and is not free now was forked or started by the host
    if (f_v && f_kwasfree && f_alive_v[f_k]) assert (f_k == f_slot);

    // ---- cut: all my descendants, and nobody else
    if (f_cut) begin
      if (f_kdesc) assert (!f_alive_v[f_k]);
      if (f_kalive && !f_kdesc && !f_kisx) assert (f_alive_v[f_k]);
    end

    // ---- usurp: my parent and its other descendants; I take its place
    if (f_usurp) begin
      if (f_kpfam && !f_kisx && !f_kdesc) assert (!f_alive_v[f_k]);                     // the parent, and its family outside mine
      if (f_kdesc) assert (f_alive_v[f_k] && anc[f_k] == (f_anck & ~f_pbit & (f_end ? ~f_xbit : {NT{1'b1}})));
      if (f_kalive && !f_kpfam && !f_kisx) assert (f_alive_v[f_k] && anc[f_k] == f_anck);   // nobody else is touched
      if (f_kisx && !f_end) assert (f_alive_v[f_k] && anc[f_k] == f_ancp && par[f_k] == f_pp);
    end
    if (f_noop && f_kalive && !f_kisx) assert (f_alive_v[f_k]);                         // with no parent there is nobody to kill

    // ---- any other instruction frees nobody but, by ending, its own thread
    if (f_v && f_op != O_CUT && f_kalive && !(f_kisx && f_end)) assert (f_alive_v[f_k]);

    // ---- end: gone, and out of every ancestry
    if (f_v && f_end) begin
      if (f_kisx) assert (!f_alive_v[f_k]);
      assert (!anc[f_k][f_x]);
    end

    // ---- join
    // whoever waits for descendants has one
    if (st[f_k] == S_JOIN) assert (f_kkids);
    // a thread that joins goes on at once exactly when it has no descendant left, and waits otherwise
    if (f_v && f_join && f_kisx) assert (st[f_k] == (f_kkids ? S_JOIN : S_READY));
    // a waiting thread that is no longer waiting was killed, or resumed with no descendant left, at the
    // time of the end that was the last
    if (f_kjoin && st[f_k] != S_JOIN && f_alive_v[f_k])
      assert (st[f_k] == S_READY && !f_kkids && f_v && f_end && tm[f_k] == f_xt);
  end

`ifdef F_KINCOV
  always @* if (rst_n) begin
    cover (f_cut && f_kdesc);
    cover (f_usurp && f_kpfam && !f_kisx && !f_kdesc && f_k != f_p);                    // a sibling goes with the parent
    cover (f_usurp && f_kdesc);
    cover (f_fork && f_ancx != {NT{1'b0}});
    cover (f_kjoin && st[f_k] == S_READY);                                              // a join resumes
    cover (f_v && f_join && f_kisx && st[f_k] == S_READY);                              // a join with nothing to wait for
  end
`endif
