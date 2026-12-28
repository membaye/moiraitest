// Where a wait resumes.  Included by core_props.vh when F_WAIT is defined.
//
// docs/ISA.md: `@hi p` and `@lo p` set t to the first time at or after t at which the pin has that level;
// `@pos p`, `@neg p` and `@any p` to the first time after t at which it changes that way.  The pin's level
// at a time is what the history holds for that time (the proof `past`): during cycle `now`, place k of the
// history is time now - k.
//
// An instruction that waits runs some cycles after its own time t, so part of the answer may already lie in
// the history, and the rest has to be watched for.  Three statements:
//
//  1. Looking back.  Take any place f_k of the history that lies in the wait's window (from t, or from just
//     after t for an edge, up to now).  If the event is there, the thread resumes at once, at that time or
//     an earlier one; and if the thread resumes at once, then the time it is given is in the window and the
//     event is there.  So: at once exactly when the event has happened, and at the earliest of them.
//  2. If the event is nowhere in the window, the thread is parked with this wait's pin and kind, and
//  3. a parked thread (any thread f_i) resumes in the first cycle in which the newest sample shows the event,
//     with that cycle as its time, and until then stays parked with pin and kind unchanged.  The watching
//     starts in the cycle after the look back ended, so no moment falls between the two.
//
// Waits that run too late for the history to hold their window raise the late flag (proof `late`) and are
// left out here.

  (* anyconst *) reg [3:0]    f_k;
  (* anyconst *) reg [TW-1:0] f_i;
  always @* assume (f_i < NT);

  function f_event(input [2:0] kind, input c, input pv);   // the newer sample c, the one before it pv
    case (kind)
      3'd2: f_event = c & ~pv;       // @pos
      3'd3: f_event = ~c & pv;       // @neg
      3'd4: f_event = c ^ pv;        // @any
      3'd5: f_event = c;             // @hi
      3'd6: f_event = ~c;            // @lo
      default: f_event = 1'b0;
    endcase
  endfunction

  wire [2:0]  w_kind   = ir[27:25];
  wire        w_is     = xv & (ir[31:28] != 4'd5) & (w_kind >= 3'd2) & (w_kind <= 3'd6)    // (ldi has no advance;
                         & ~pop_wait;                                                      //  a pop that waits has not happened yet)
  wire        w_level  = (w_kind == 3'd5) | (w_kind == 3'd6);
  wire [4:0]  w_pin    = ir[22:18] ^ pinx[xf];
  wire [15:0] w_behind = now - xt;                                    // how long ago t was
  wire        w_intime = w_level ? (w_behind <= 16'd15) : (w_behind <= 16'd16);
  wire        w_in_k   = w_level ? ({12'd0, f_k} <= w_behind) : ({12'd0, f_k} < w_behind);
  wire        w_ev_k   = f_event(w_kind, hist[f_k][w_pin], hist[{1'b0, f_k} + 5'd1][w_pin]);
  wire [15:0] w_back   = now - nt;                                    // how far back the time given lies
  wire [4:0]  w_j      = w_back[4:0];

  always @(posedge clk) if (rst_n && w_is && fx && w_intime) begin
    // 1. looking back
    if (w_in_k && w_ev_k) assert (at_once && w_back >= {12'd0, f_k});
    if (at_once) begin
      assert (w_level ? (w_back <= w_behind) : (w_back < w_behind));
      assert (f_event(w_kind, hist[w_j][w_pin], hist[w_j + 5'd1][w_pin]));
    end
  end
  // 2. parked, or on its way with the time found
  reg f_ok = 1'b0;
  always @(posedge clk) f_ok <= rst_n;
  always @(posedge clk) if (rst_n && f_ok && $past(w_is && fx && w_intime && !kill_all && !runs)) begin
    if ($past(at_once)) assert (st[$past(xth)] == S_READY && tm[$past(xth)] == $past(nt));
    else assert (st[$past(xth)] == S_PIN && wm[$past(xth)] == $past(w_kind) && wp[$past(xth)] == $past(w_pin));
  end
  always @(posedge clk) if (rst_n && f_ok && $past(w_is && fx && w_intime && !kill_all && runs))
    assert (xt == $past(nt));                                         // it ran on: the instruction after it has that time
  // 3. watching
  // (a thread in the pipeline is a ready one, so nothing but the watching touches a parked thread; that no
  // thread is its own ancestor, and so cannot cut itself, and that the thread in the pipeline is one that
  // exists, which matters in a build with fewer than sixteen, are taken from the family proofs)
  always @* begin : f_tree1
    integer k;
    for (k = 0; k < NT; k = k + 1) if (st[k] != S_FREE) assume (!anc[k][k]);
    if (xv) assume (xth < NT);
    if (dv) assume (dth < NT);
  end
  always @(posedge clk) if (rst_n) begin
    if (xv) assert (st[xth] == S_READY);
    if (dv) assert (st[dth] == S_READY);
    if (dv && dnew && xv) assert (dth != xth);                        // and is there once
  end
  wire f_spared = ~kill_all & ~victims[f_i];                          // nobody stops the thread in this cycle
  wire [4:0] f_wp   = wp[f_i];
  wire       f_seen = f_event(wm[f_i], hist[0][f_wp], hist[1][f_wp]);    // the newest sample shows what thread f_i waits for
  always @(posedge clk) if (rst_n && f_ok && $past(st[f_i] == S_PIN && f_spared)) begin
    if ($past(f_seen))
      assert (st[f_i] == S_READY && tm[f_i] == $past(now));
    else
      assert (st[f_i] == S_PIN && wm[f_i] == $past(wm[f_i]) && wp[f_i] == $past(wp[f_i]));
  end
