// Properties of moirai_core.  This file is included at the end of the module when FORMAL is defined, so it
// sees every signal of the core; nothing in it is synthesised.  formal/README.md says what each group shows
// and how to run it.  A group is switched on by its own define (F_ORDER, F_PAST, F_FUTURE, F_LATE, F_COVER).
//
// The core is proved on its own: the program memory, the pins, the host FIFOs, the trace and the data
// memory are free inputs, so every result holds for every program and every behaviour of the surroundings.

  // ------------------------------------------------------------ environment
  reg f_init = 1'b1;
  always @(posedge clk) f_init <= 1'b0;
  always @* if (f_init) assume (!rst_n);                    // the run starts from reset

  // The pin latency is set by the host before threads run, to 1..16, and then left alone.
  (* anyconst *) reg [4:0] f_lat;
  always @* begin
    assume (cfg_lat == f_lat);
    assume (f_lat >= 5'd1 && f_lat <= 5'd16);
  end

`ifdef F_ORDER
  // ------------------------------------------------------------ 1. the order rule
  // Whenever no ready thread has waited 32 cycles or more, the pick is the ready thread with the earliest
  // logical time, and among those with the same time the one with the lowest id.  (The pick compares ages in
  // five bits; a thread that runs 31 cycles behind raises the late flag, see moirai_core.v.)
  reg f_fresh;
  always @* begin : f_fresh_blk
    integer i;
    f_fresh = 1'b1;
    for (i = 0; i < NT; i = i + 1)
      if (rdy[i] && (now - tm[i]) >= 16'd32) f_fresh = 1'b0;
  end
  // A thread is never issued twice: a newly picked thread in D is not the thread in X.
  always @(posedge clk) if (rst_n && dv && dnew && xv) assert (dth != xth);
  always @(posedge clk) if (rst_n && f_fresh) begin : f_order
    integer j;
    assert (pick_v == (|rdy));
    if (pick_v) begin
      assert (pick < NT);
      assert (rdy[pick]);
      for (j = 0; j < NT; j = j + 1)
        if (rdy[j])
          assert ((now - tm[j]) < (now - tm[pick]) || ((now - tm[j]) == (now - tm[pick]) && j >= pick));
    end
  end
`endif

`ifdef F_PAST
  // ------------------------------------------------------------ 2. the past is addressable
  // Take any logical time f_t.  What the pins were at that time stays findable for the next 16 cycles at
  // hist[now - f_t], and an instruction that runs with logical time f_t within 15 cycles reads exactly it.
  (* anyconst *) reg [15:0] f_t;
  reg         f_seen = 1'b0;
  reg  [31:0] f_pins;
  wire [15:0] f_k = now - f_t;
  always @(posedge clk)
    if (!rst_n) f_seen <= 1'b0;
    else if (now + 16'd1 == f_t) begin f_seen <= 1'b1; f_pins <= pins_now; end
  always @(posedge clk) if (rst_n && f_seen) begin
    if (f_k <= 16'd16) assert (hist[f_k[4:0]] == f_pins);
    if (xv && xt == f_t && f_k <= 16'd15) assert (snap == f_pins);
  end
`endif

`ifdef F_FUTURE
  // ------------------------------------------------------------ 3. the future is writable, in any order
  // Take any cycle f_L and any pin f_p.  f_acc is the strongest order (0 nothing, 1 release, 2 high, 3 low)
  // among everything X has issued for that pin and cycle: effects of instructions whose logical time plus the
  // latency is f_L, and effects of late instructions issued the cycle before.  Then the schedule holds exactly
  // f_acc for that pin in the slot of f_L all the while, whatever the order of issue, and when the cycle comes
  // the pin does what f_acc says.
  (* anyconst *) reg [15:0] f_L;
  (* anyconst *) reg [4:0]  f_p;
  always @* assume (f_p < 5'd24);
  wire [15:0] f_tgt  = late ? now + 16'd1 : xt + {11'd0, cfg_lat};
  wire [1:0]  f_code = wcode[2*f_p +: 2];
  wire [15:0] f_d    = f_L - now;                         // cycles to go
  wire        f_win  = (f_d <= 16'd15);
  wire [1:0]  f_slot = fut[f_L[FW-1:0]][2*f_p +: 2];
  reg  [1:0]  f_acc  = 2'd0;
  always @(posedge clk)
    if (!rst_n || kill_all || f_d == 16'd0) f_acc <= 2'd0;
    else if (f_tgt == f_L && slot != now[FW-1:0] && f_code > f_acc) f_acc <= f_code;
  always @(posedge clk) if (rst_n) begin
    if (f_win) assert (f_slot == f_acc);
    else       assert (f_acc == 2'd0);
    // an effect is never issued for a cycle that is past, and at most 16 cycles ahead
    if (xv && wcode != 48'd0) assert ((f_tgt - now) >= 16'd1 && (f_tgt - now) <= 16'd16);
  end
  // the cycle after f_L: the pin shows the order
  reg        f_due = 1'b0;
  reg [1:0]  f_ord;
  reg [15:0] f_o_was, f_oe_was;
  reg [7:0]  f_vl_was;
  always @(posedge clk) begin
    f_due <= rst_n && !kill_all && f_d == 16'd0;
    f_ord <= f_acc; f_o_was <= pin_o; f_oe_was <= pin_oe; f_vl_was <= vlow;
  end
  always @(posedge clk) if (rst_n && f_due) begin
    if (f_p < 5'd16) case (f_ord)
      2'd3: assert (pin_o[f_p[3:0]] == 1'b0 && pin_oe[f_p[3:0]] == 1'b1);
      2'd2: assert (pin_o[f_p[3:0]] == 1'b1 && pin_oe[f_p[3:0]] == ~$past(cfg_od[f_p[3:0]]));
      2'd1: assert (pin_oe[f_p[3:0]] == 1'b0 && pin_o[f_p[3:0]] == f_o_was[f_p[3:0]]);
      2'd0: assert (pin_o[f_p[3:0]] == f_o_was[f_p[3:0]] && pin_oe[f_p[3:0]] == f_oe_was[f_p[3:0]]);
    endcase else case (f_ord)
      2'd3: assert (vlow[f_p[2:0]] == 1'b1);
      2'd0: assert (vlow[f_p[2:0]] == f_vl_was[f_p[2:0]]);
      default: assert (vlow[f_p[2:0]] == 1'b0);
    endcase
  end
`endif

`ifdef F_LATE
  // ------------------------------------------------------------ 4. the late flag is never silent
  // The flag goes up the cycle after X held an instruction that could not keep the contract: a pin write at
  // or beyond the latency, a pin read or a wait beyond the history, or anything at all 31 cycles behind.
  wire f_owed = xv & (((is_out | is_wout | pin_wr) & (lag >= cfg_lat)) |
                      ((is_in | is_win | is_jpin) & (lag > 5'd15)) |
                      (is_w & ((lag > 5'd16) | ((am == A_HI | am == A_LO) & (lag > 5'd15)))) |
                      (lag == 5'd31));
  reg f_owed_q = 1'b0;
  always @(posedge clk) f_owed_q <= rst_n & f_owed;
  always @(posedge clk) if (rst_n) assert (ev_late == f_owed_q);
`endif

`ifdef F_COVER   // needs F_PAST and F_FUTURE
  // ------------------------------------------------------------ reachability
  // The properties above are not true for want of activity: these situations do occur.
  always @(posedge clk) if (rst_n) begin
    cover (f_due && f_ord == 2'd3 && f_p == 5'd3);                       // a scheduled drive reaches a pin
    cover (xv && is_in && f_seen && xt == f_t && f_k == 16'd9);          // an instruction reads 9 cycles back
    cover (pick_v && rdy != (rdy & -rdy));                               // a pick among several ready threads
    cover (ev_late);
  end
`endif
