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
// None of the five is inductive without the others (usurp needs all of them), and together they are a hard
// question for the solver: the proof goes through for a build with six threads in half a minute and has not
// finished for sixteen.  formal/README.md says what that leaves open.

  wire [NT-1:0] f_one = {{(NT-1){1'b0}}, 1'b1};
  reg  [NT-1:0] f_alive_v;
  always @* begin : f_alive_blk
    integer k;
    for (k = 0; k < NT; k = k + 1) f_alive_v[k] = (st[k] != S_FREE);
  end
  // from the proof `order`: the thread picked is one that is ready
  always @* if (pick_v) assume (pick < NT && rdy[pick]);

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
