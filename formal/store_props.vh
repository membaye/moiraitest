// The saved state of a thread, and when it is read.  Included from core_props.vh when F_STORE is defined.
//
// A thread's saved state (pc, time, loop counter, flag, frame, and the mode and pin of its wait) is written
// back after every instruction that takes effect.  It would be enough to write it when the thread is put
// away, and until 28 December that is what the kernel did; writing it every time keeps the latest signal
// of the cycle, the decision to run on, out of forty-one flip-flop inputs per thread.  A thread that runs
// on therefore has saved state the old kernel would not have had yet.  This file shows that nobody can
// tell:
//
//   Take any thread k, and keep a second copy of its saved state that is written by the old rule: by its
//   own instruction only when that puts the thread away, and for the rest by the same hands as the real
//   one (a start from the host, a fork, a wake).  Then
//   (1) whenever k is alive and not on its way through the pipeline, the copy and the saved state are
//       equal (the mode and pin of a wait: whenever k waits for a pin or for a FIFO);
//   (2) the kernel takes k's saved state only when k is not on its way through the pipeline: the time of
//       a ready thread that is in neither stage, for the pick; the pc of the thread that is picked; time,
//       counter, flag and frame of a newly picked thread as it enters X; the time, mode and pin of a
//       thread that is parked.
// So every value the kernel ever takes from a thread's saved state is the value the old rule would have
// left there, and the two kernels do the same thing in every cycle.
//
// Taken from the proofs of the families (kin_props.vh): whoever is in the pipeline is a ready thread.

  (* anyconst *) reg [TW-1:0] f_k;
  always @* assume (f_k < NT);
  always @* if (rst_n) begin
    if (xv) assume (xth < NT && st[xth] == S_READY);
    if (dv) assume (dth < NT && st[dth] == S_READY);
  end

  // on its way through the pipeline: in X, or in D as the next word of a thread that ran on
  wire f_inx = xv && xth == f_k;
  wire f_run = f_inx || (dv && !dnew && dth == f_k);
  wire f_parked = st[f_k] == S_PIN || st[f_k] == S_POP;

  // the copy, by the old rule
  reg [8:0]  g_pc;
  reg [15:0] g_tm;
  reg [4:0]  g_cnt;
  reg        g_tf;
  reg [1:0]  g_fr;
  reg [2:0]  g_wm;
  reg [4:0]  g_wp;
  always @(posedge clk or negedge rst_n) begin
    if (!rst_n) begin
      g_pc <= 9'd0; g_tm <= 16'd0; g_cnt <= 5'd0; g_tf <= 1'b0; g_fr <= 2'd0; g_wm <= 3'd0; g_wp <= 5'd0;
    end else begin
      // a wake
      case (st[f_k])
        S_PIN: if ((wm[f_k] == A_POS &  hist[0][wp[f_k]] & ~hist[1][wp[f_k]]) |
                   (wm[f_k] == A_NEG & ~hist[0][wp[f_k]] &  hist[1][wp[f_k]]) |
                   (wm[f_k] == A_ANY & (hist[0][wp[f_k]] ^ hist[1][wp[f_k]])) |
                   (wm[f_k] == A_HI  &  hist[0][wp[f_k]]) |
                   (wm[f_k] == A_LO  & ~hist[0][wp[f_k]])) g_tm <= now;
        S_POP:  if (tx_ne[wp[f_k][1:0]]) g_tm <= now;
        S_JOIN: if (ended & jwake[f_k])  g_tm <= xt;
        default: ;
      endcase
      // a start from the host
      if (spawn_ack && fslot == f_k) begin
        g_pc <= spawn_pc; g_tm <= now; g_cnt <= 5'd0; g_tf <= 1'b0; g_fr <= spawn_frame;
      end
      // a fork
      if (do_spin && any_free && fslot == f_k) begin
        g_pc <= ir[8:0]; g_tm <= xt; g_cnt <= 5'd0; g_tf <= 1'b0; g_fr <= ir[13] ? ir[15:14] : xf;
      end
      // its own instruction, only when that puts it away
      if (f_inx && fx && !runs) begin
        g_pc <= pop_wait ? xpc : npc;
        g_tm <= pop_wait ? xt : nt;
        g_cnt <= nn; g_tf <= nfl; g_fr <= nf;
        g_wm <= am; g_wp <= pop_wait ? {3'd0, ch} : wpin;
      end
    end
  end

  always @* if (rst_n) begin
    // (1) outside the pipeline the copy is the saved state
    if (st[f_k] != S_FREE && !f_run) begin
      assert (g_pc == pc[f_k]);
      assert (g_tm == tm[f_k]);
      assert (g_cnt == cnt[f_k] && g_tf == tf[f_k] && g_fr == fr[f_k]);
    end
    if (f_parked) assert (g_wm == wm[f_k] && g_wp == wp[f_k]);

    // (2) and only there is the saved state taken
    if (rdy[f_k]) assert (st[f_k] != S_FREE && !f_run);                        // its time, for the pick
    if (imem_en && !wrong && !follow) assert (pick_v && rdy[pick]);          // the pc of the thread picked
    if (go && dnew && dth == f_k) assert (st[f_k] != S_FREE && !f_run);        // a new thread enters X
    if (st[f_k] == S_TIMER || st[f_k] == S_JOIN || f_parked) assert (!f_run);  // a parked thread is woken

    // a thread is not fetched afresh while it is still in X
    if (dv && dnew && xv) assert (dth != xth);
  end
