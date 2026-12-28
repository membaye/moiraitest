// Families.  Included by core_props.vh when F_FAMILY is defined.
//
// Threads start threads (spin), stop the ones they started (cut), take their parent's place (usurp), wait for
// their descendants (join) and end.  anc[k] is the set of thread k's ancestors and par[k] the nearest of them.
// Five statements hold for every thread that is not free, whatever the program and the host do:
//
//   1. nobody is their own ancestor
//   2. every ancestor is still there (not free)
//   3. an ancestor's ancestor is an ancestor
//   4. ancestors are in line: of any two, one is above the other
//   5. the parent, while it is there, is the nearest: every other ancestor is the parent's ancestor
//
// and whoever is in the pipeline is alive.  They are what cut and join rely on: `cut` frees the threads that
// have the cutting thread among their ancestors, and that must be its descendants and nobody else; a new
// thread must not inherit an ancestor that has gone, whose number may be given to somebody else.
//
// None of the five is inductive without the others (usurp needs all of them), and all of them for all
// threads at once is a hard question for the solver: it answers for a build with six threads in under a
// minute (task family6) and has not finished for seven.  So for the builds that matter the question is
// asked a thread at a time (F_FAM_K, below): the statements about one thread are proved from all the
// statements about all threads having held the cycle before.  With a task for every thread, the first
// statement ever to fail would fail in its own task, where everything up to that cycle is as the task
// assumes; so none fails.  That takes about eight minutes a thread for the 14-thread build.

  wire [NT-1:0] f_one = {{(NT-1){1'b0}}, 1'b1};
  reg  [NT-1:0] f_alive_v;
  always @* begin : f_alive_blk
    integer k;
    for (k = 0; k < NT; k = k + 1) f_alive_v[k] = (st[k] != S_FREE);
  end
  // from the proof `order`: the thread picked is one that is ready
  always @* if (pick_v) assume (pick < NT && rdy[pick]);

  // The five statements and the pipeline's, for all threads, as one wire.
  reg f_inv;
  always @* begin : f_inv_blk
    integer k, a, b;
    f_inv = 1'b1;
    for (k = 0; k < NT; k = k + 1) if (f_alive_v[k]) begin
      if (!(par[k] < NT)) f_inv = 1'b0;
      if (anc[k][k]) f_inv = 1'b0;
      if ((anc[k] & ~f_alive_v) != {NT{1'b0}}) f_inv = 1'b0;
      if (anc[k][par[k]] && (anc[k] & ~(f_one << par[k]) & ~anc[par[k]]) != {NT{1'b0}}) f_inv = 1'b0;
      for (a = 0; a < NT; a = a + 1) if (anc[k][a]) begin
        if ((anc[a] & ~anc[k]) != {NT{1'b0}}) f_inv = 1'b0;
        for (b = 0; b < NT; b = b + 1)
          if (anc[k][b] && a != b && !(anc[a][b] || anc[b][a])) f_inv = 1'b0;
      end
    end
    if (xv && !(xth < NT && f_alive_v[xth])) f_inv = 1'b0;
    if (dv && !(dth < NT && f_alive_v[dth])) f_inv = 1'b0;
  end

`ifdef F_FAM_K
  // One thread's share.  The statements about thread F_FAM_K are proved from all of them having held the
  // cycle before; a task for every thread then gives all of them in every cycle, by induction over the
  // cycles (the first one to fail would fail in its own task, where everything before it is as assumed).
  // (The statements are checked here on the state as it is, in the same step, and not through a clocked
  // assert: that looks at the state a step late, which is the very state the assumption speaks of, and a
  // task written that way proves nothing.  The planted faults found this out.)
  reg f_inv_q = 1'b1;
  always @(posedge clk) f_inv_q <= f_inv;
  always @* assume (f_inv_q);
  always @* if (rst_n) begin : f_tree
    integer a, b;
    if (f_alive_v[`F_FAM_K]) begin
      assert (par[`F_FAM_K] < NT);
      assert (!anc[`F_FAM_K][`F_FAM_K]);                                                      // 1
      assert ((anc[`F_FAM_K] & ~f_alive_v) == {NT{1'b0}});                                    // 2
      if (anc[`F_FAM_K][par[`F_FAM_K]])
        assert ((anc[`F_FAM_K] & ~(f_one << par[`F_FAM_K]) & ~anc[par[`F_FAM_K]]) == {NT{1'b0}});    // 5
      for (a = 0; a < NT; a = a + 1) if (anc[`F_FAM_K][a]) begin
        assert ((anc[a] & ~anc[`F_FAM_K]) == {NT{1'b0}});                                     // 3
        for (b = 0; b < NT; b = b + 1)
          if (anc[`F_FAM_K][b] && a != b) assert (anc[a][b] || anc[b][a]);                    // 4
      end
    end
    if (xv) assert (xth < NT && f_alive_v[xth]);
    if (dv) assert (dth < NT && f_alive_v[dth]);
  end
`elsif F_KIN
  // (kin_props.vh takes the statements as given and says what each family instruction does)
`else
  always @(posedge clk) if (rst_n) begin : f_tree
    integer k, a, b;
    for (k = 0; k < NT; k = k + 1) if (f_alive_v[k]) begin
      assert (par[k] < NT);
      assert (!anc[k][k]);                                                      // 1
      assert ((anc[k] & ~f_alive_v) == {NT{1'b0}});                             // 2
      if (anc[k][par[k]])
        assert ((anc[k] & ~(f_one << par[k]) & ~anc[par[k]]) == {NT{1'b0}});    // 5
      for (a = 0; a < NT; a = a + 1) if (anc[k][a]) begin
        assert ((anc[a] & ~anc[k]) == {NT{1'b0}});                              // 3
        for (b = 0; b < NT; b = b + 1)
          if (anc[k][b] && a != b) assert (anc[a][b] || anc[b][a]);             // 4
      end
    end
    // whoever is in the pipeline is alive (and, in a build with fewer than sixteen threads, exists)
    if (xv) assert (xth < NT && f_alive_v[xth]);
    if (dv) assert (dth < NT && f_alive_v[dth]);
  end
`endif
