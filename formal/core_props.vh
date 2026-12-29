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

  // What the proofs of the trace memory and of the host port assume of the core: a record or a store is
  // offered only when there is room for it, and a thread start is acknowledged only when one was asked for.
  always @* begin
    if (rec_v)     assert (rec_free);
    if (dm_put)    assert (dm_put_free);
    if (spawn_ack) assert (spawn_req);
  end

  // ------------------------------------------------------------ in every proof of the kernel
  // The latency an instruction is held to is its frame's own if the program set one, and the host's if not;
  // either way it is 1 to 16, the sixteen slots of the schedule.
  always @(posedge clk) if (rst_n) begin
    assert (flat[0] <= 5'd16 && flat[1] <= 5'd16 && flat[2] <= 5'd16 && flat[3] <= 5'd16);
    assert (xlat == ((flat[xf] != 5'd0) ? flat[xf] : cfg_lat) && xlat >= 5'd1 && xlat <= 5'd16);
  end
  // A dedicated output that is released is low in its own flip-flop: the pad is driven by pin_o alone.
  always @(posedge clk) if (rst_n) assert ((pin_o[15:8] & ~pin_oe[15:8]) == 8'd0);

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
  // A thread that steps in time may keep the processor without going back to the pick.  It does so only where
  // the pick would have chosen it anyway: its new time lies strictly before the present cycle, no thread is
  // ready and none is on its way through the pipeline.  (Whoever wakes later is given the cycle it wakes in
  // as its time, which is not before now.)
  // A thread is put to a timed wait only for a time that is still to come, however far behind it is: a wait for
  // a time already past would end when the 16-bit clock came round again, 65,536 cycles later.
  always @(posedge clk) if (rst_n && fx && is_t && !sin && !at_once) assert (dly > (now - xt));
  always @(posedge clk) if (rst_n && step_ok) begin
    assert (nt != now);
    if ((now - xt) <= 16'd31) assert ((now - nt) <= 16'd31);       // (further behind than that, the late flag is up)
    assert (rdy == {NT{1'b0}} && !(dv && dth != xth));
  end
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
  wire [15:0] f_tgt  = late ? now + 16'd1 : xt + {11'd0, xlat};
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
      // (pins 8 to 15 are dedicated outputs, which cannot float: released, such a pin is low in pin_o itself)
      2'd2: assert (pin_o[f_p[3:0]] == (f_p < 5'd8 || !$past(cfg_od[f_p[3:0]])) && pin_oe[f_p[3:0]] == ~$past(cfg_od[f_p[3:0]]));
      2'd1: assert (pin_oe[f_p[3:0]] == 1'b0 && pin_o[f_p[3:0]] == ((f_p < 5'd8) ? f_o_was[f_p[3:0]] : 1'b0));
      2'd0: assert (pin_o[f_p[3:0]] == f_o_was[f_p[3:0]] && pin_oe[f_p[3:0]] == f_oe_was[f_p[3:0]]);
    endcase else case (f_ord)
      2'd3: assert (vlow[f_p[2:0]] == 1'b1);
      2'd0: assert (vlow[f_p[2:0]] == f_vl_was[f_p[2:0]]);
      default: assert (vlow[f_p[2:0]] == 1'b0);
    endcase
  end
`endif

// A delay marked sync, written the way the manual defines it (docs/ISA.md): from the thread's own time t,
// look back one bit time for the last change of the instruction's pin.  f_j is how many cycles before t
// it was.  Used by groups 4 and 5.
  wire        f_sync = (op != O_LDI) & (ir[27:25] == A_REG) & ir[24];
  wire [15:0] f_reg  = rf[rmap(xf, ir[21:18])];
  wire [15:0] f_bit  = (ir[23:22] == 2'd0) ? f_reg : (ir[23:22] == 2'd1) ? f_reg >> 1 :
                       (ir[23:22] == 2'd2) ? f_reg >> 2 : f_reg + (f_reg >> 1);
  wire [4:0]  f_spin = (((op == O_OUT) | (op == O_IN) | (op == O_OUTC) | (op == O_INC) | (op == O_OUTS) | (op == O_WIO))
                        ? ir[15:11] : (op == O_BR) ? ir[13:9] : ir[4:0]) ^ pinx[xf];
  reg         f_edge;
  reg  [4:0]  f_j;
  always @* begin : f_sync_blk
    integer j;
    f_edge = 1'b0; f_j = 5'd0;
    for (j = 15; j >= 0; j = j - 1)                     // the smallest j wins: the most recent change
      if ({11'd0, j[4:0]} < f_bit && lag + j[4:0] <= 5'd15 && lag <= 5'd15 &&
          hist[lag + j[4:0]][f_spin] != hist[lag + j[4:0] + 5'd1][f_spin]) begin f_edge = 1'b1; f_j = j[4:0]; end
  end

`ifdef F_LATE
  // ------------------------------------------------------------ 4. the late flag is never silent
  // The flag goes up the cycle after X held an instruction that could not keep the contract: a pin write at
  // or beyond the latency, a pin read or a wait beyond the history, or anything at all 31 cycles behind.
  wire f_owed = xv & (((is_out | is_wout | pin_wr) & (lag >= xlat)) |
                      ((is_in | is_win | is_jpin) & (lag > 5'd15)) |
                      (is_w & ((lag > 5'd16) | ((am == A_HI | am == A_LO) & (lag > 5'd15)))) |
                      (f_sync & (f_bit != 16'd0) & ({11'd0, lag} + (f_bit > 16'd16 ? 16'd16 : f_bit) > 16'd16)) |
                      (lag == 5'd31));
  reg f_owed_q = 1'b0;
  always @(posedge clk) f_owed_q <= rst_n & f_owed;
  always @(posedge clk) if (rst_n) assert (ev_late == f_owed_q);
`endif

`ifdef F_SYNC
  // ------------------------------------------------------------ 5. a bit clock that follows the line
  // Whenever the window of a sync delay lies inside the history (otherwise the late flag goes up, group 4),
  // the thread's next time is what the definition says: one and a half bit times after the last change of
  // the pin if there was one within the last bit time, one bit time after t if not.  And that time is what
  // the thread is given, asleep or not.
  wire f_fits = {11'd0, lag} + (f_bit > 16'd16 ? 16'd16 : f_bit) <= 16'd16;
  wire [15:0] f_next = f_edge ? xt + f_bit + (f_bit >> 1) - {11'd0, f_j} : xt + f_bit;
  always @* if (rst_n && xv && f_sync && f_fits) begin
    assert (nt == f_next);
    assert (at_once == (f_next - xt <= {11'd0, lag}) || f_bit[15:5] != 11'd0);
  end
  // (From the family proofs: the thread in the pipeline is one that exists.  In the 16-thread build every
  // number does; in a smaller one this proof has to be told.)
  always @* if (xv) assume (xth < NT);
  reg         f_sy_q = 1'b0;
  reg [15:0]  f_sy_t;
  reg [TW-1:0] f_sy_th;
  always @(posedge clk) begin
    f_sy_q <= rst_n & fx & ~runs & ~pop_wait & f_sync & f_fits & ~victims[xth] & ~kill_all;
    f_sy_t <= f_next; f_sy_th <= xth;
    if (rst_n && f_sy_q) assert (tm[f_sy_th] == f_sy_t);
  end
  // The proof above is not about nothing: such instructions occur, with the change early, on time and late.
  always @* begin
    cover (rst_n && xv && f_sync && f_fits && f_edge && f_bit == 16'd5 && f_j == 5'd0);
    cover (rst_n && xv && f_sync && f_fits && f_edge && f_bit == 16'd5 && f_j == 5'd2 && lag == 5'd9);
    cover (rst_n && xv && f_sync && f_fits && f_edge && f_bit == 16'd5 && f_j == 5'd4 && at_once);
    cover (rst_n && xv && f_sync && f_fits && !f_edge && f_bit == 16'd12 && hist[3][24]);
  end
  // Pins 24 and 26 are what the manual says of them, for as far back as the history goes.
  reg [4:0] f_age = 5'd0;
  always @(posedge clk) f_age <= !rst_n ? 5'd0 : (f_age == 5'd17) ? 5'd17 : f_age + 5'd1;
  always @* if (rst_n) begin : f_vpin_blk
    integer k;
    for (k = 0; k < HD-1; k = k + 1) if (k[4:0] < f_age) begin
      assert (hist[k][24] == ~(hist[k][0] | hist[k][1] | hist[k+1][0] | hist[k+1][1]));
      assert (hist[k][26] == ~(hist[k][2] | hist[k][3] | hist[k+1][2] | hist[k+1][3]));
      assert (hist[k][31:27] == 5'd0 && !hist[k][25]);
    end
  end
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

`ifdef F_ISA
`include "isa_props.vh"
`endif

`ifdef F_PIPE
`include "pipe_props.vh"
`endif

`ifdef F_KIN
`define F_FAMILY
`endif
`ifdef F_FAMILY
`include "family_props.vh"
`endif
`ifdef F_KIN
`include "kin_props.vh"
`endif

`ifdef F_WAIT
`include "wait_props.vh"
`endif
