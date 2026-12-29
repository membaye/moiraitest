// Every instruction does what docs/ISA.md says.  Included by core_props.vh when F_ISA is defined.
//
// f_spec below is the instruction set written out a second time: one procedure that follows the reference
// model (tools/golden.py, `step`) statement for statement, in the model's own order and with the model's own
// names.  It reads the state as the instruction in stage X finds it and says what the solver's choice of
// things must be once the instruction has had its effect:
//
//     any register (f_R)                                   e_r
//     the thread's flag, loop counter, frame, next pc      e_T, e_n, e_f, e_nxt
//     any frame's CRC, polynomial, run monitor, line,      e_crc, e_poly, e_run, e_last, e_line,
//       pin remap and memory pointer (f_F)                 e_px, e_mp
//     what is ordered for any pin (f_P)                    e_drv   (0 low, 1 high, 2 release, 3 nothing)
//     the host FIFOs, the trace port, the data memory      e_pop, e_rec*, e_put
//
// The properties after it compare the chip with that, for every instruction word and every state.  What they
// do not cover is said in formal/README.md: where a wait resumes, families (spin, cut, usurp, join), and the
// delay that follows a line, which has its own proof (sync).

  (* anyconst *) reg [4:0] f_R;
  (* anyconst *) reg [1:0] f_F;
  (* anyconst *) reg [4:0] f_P;
  always @* assume (f_P < 5'd24);

  // the model's reg(f, i): r0-r7 are the frame's own, g0-g7 are frame 0's.  i4 is the four-bit register field.
`define F_RI (i4[3] ? {2'd0, i4[2:0]} : {f, i4[2:0]})

  // the pins as they were at the instruction's own time (that the history holds them is the proof `past`)
  wire [15:0] f_behind = now - xt;
  wire [31:0] f_cur    = hist[(f_behind > 16'd15) ? 5'd15 : f_behind[4:0]];
  reg         f_anyfree;
  always @* begin : f_free_blk
    integer i;
    f_anyfree = 1'b0;
    for (i = 0; i < NT; i = i + 1) if (st[i] == S_FREE) f_anyfree = 1'b1;
  end

  reg [15:0]   e_r;
  reg          e_T;
  reg [4:0]    e_n;
  reg [1:0]    e_f;
  reg [8:0]    e_nxt;
  reg [31:0]   e_crc, e_poly;
  reg [2:0]    e_run;
  reg          e_last, e_line;
  reg [4:0]    e_px;
  reg [4:0]    e_lat;
  reg [MW-1:0] e_mp;
  reg [1:0]    e_drv;
  reg [3:0]    e_pop;
  reg          e_wait;                // a pop that found nothing and waits: the instruction has not happened
  reg          e_recv;                // a record for the trace port
  reg [3:0]    e_reck;
  reg [15:0]   e_recd;
  reg          e_get, e_put;          // data memory
  reg [15:0]   e_putd;
  reg [3:0]    e_sig;
  reg          e_retry;               // a port the instruction needs is busy: no effect, fetched again
  reg          e_timed;               // the advance is a plain delay,
  reg [15:0]   e_delay;               //   of this many cycles

  always @* begin : f_spec
    // the model's names
    reg [1:0]  f, loopb, ch, cb2, vdrv;
    reg [3:0]  op_, c, fn, i4;
    reg [2:0]  am_;
    reg [6:0]  aa_, q7;
    reg [17:0] lo;
    reg [4:0]  p, q, ri, pn, n, wd;
    reg [15:0] v, x, d, g;
    reg        msb, inv, hold, pair, nrzi, fc, frn, inp, z;
    reg        top, raw, b, lvl, xx, data, hit, empty, tk, tr, have;
    reg [7:0]  byt;
    reg [31:0] c_crc, c_poly;         // the state of the thread's own frame, as the instruction leaves it
    reg [2:0]  c_run;
    reg        c_last, c_line;
    reg [4:0]  c_px;
    reg [4:0]  c_lat;
    reg [MW-1:0] c_mp;
    integer    i, j;

    f = xf; lo = ir[17:0]; op_ = ir[31:28]; am_ = ir[27:25]; aa_ = ir[24:18];
    e_nxt = xpc + 9'd1;
    e_r = rf[f_R]; e_T = xfl; n = xn; e_f = f;
    c_crc = crc[f]; c_poly = poly[f]; c_run = run[f]; c_last = lastb[f]; c_line = line[f]; c_px = pinx[f]; c_lat = flat[f]; c_mp = mp[f];
    e_drv = 2'd3; e_pop = 4'd0; e_wait = 1'b0; e_recv = 1'b0; e_reck = 4'd0; e_recd = 16'd0;
    e_get = 1'b0; e_put = 1'b0; e_putd = 16'd0; e_sig = 4'd0;
    i4 = 0; p = 0; q = 0; ri = 0; pn = 0; wd = 0; v = 0; x = 0; d = 0; g = 0; q7 = 0; c = 0; fn = 0; ch = 0; cb2 = 0; vdrv = 0;
    msb = 0; inv = 0; hold = 0; pair = 0; nrzi = 0; fc = 0; frn = 0; inp = 0; z = 0;
    top = 0; raw = 0; b = 0; lvl = 0; xx = 0; data = 0; hit = 0; empty = 0; tk = 0; tr = 0; have = 0; byt = 0;

    // delay = None / the register, whole, halved, quartered or one and a half times / the number in the word
    e_timed = 1'b0; e_delay = 16'd0;
    if (am_ == 3'd1) begin
      i4 = aa_[3:0]; v = rf[`F_RI];
      case (aa_[5:4])
        2'd0: e_delay = v;
        2'd1: e_delay = v / 2;
        2'd2: e_delay = v / 4;
        2'd3: e_delay = v + v / 2;
      endcase
      e_timed = ~aa_[6] | (e_delay == 16'd0);
    end else if (am_ == 3'd0) begin
      e_delay = {9'd0, aa_}; e_timed = 1'b1;
    end
    loopb = (op_ == 4'd0 || op_ == 4'd1 || op_ == 4'd2 || op_ == 4'd11 || op_ == 4'd12 || op_ == 4'd13 || op_ == 4'd14)
            ? lo[17:16] : 2'd0;

    case (op_)
      4'd5: begin                                           // ldi
        i4 = ir[27:24];
        if (`F_RI == f_R) e_r = ir[15:0];
        am_ = 3'd0; e_delay = 16'd0; aa_ = 7'd0; e_timed = 1'b1;
      end
      4'd0: begin                                           // pin
        for (i = 0; i < 2; i = i + 1) begin
          q7 = (i == 0) ? lo[6:0] : lo[13:7];
          if (q7[6:5] < 2'd3 && ((q7[4:0] ^ c_px) == f_P) && q7[6:5] < e_drv) e_drv = q7[6:5];
        end
      end
      4'd1, 4'd2, 4'd11, 4'd12, 4'd13: begin               // out, in, outc, inc, outs
        p = lo[15:11] ^ c_px; q = p ^ 5'd1; i4 = lo[10:7]; ri = `F_RI; v = rf[ri];
        {msb, inv, hold, pair, nrzi, fc, frn} = lo[6:0];
        top = c_crc[31];
        if (op_ == 4'd1 || op_ == 4'd11 || op_ == 4'd13) begin
          raw = (op_ == 4'd11) ? top : (op_ == 4'd13) ? ~c_last : (msb ? v[15] : v[0]);
          b = raw ^ inv; lvl = b;
          if (nrzi) begin lvl = b ? c_line : ~c_line; c_line = lvl; end
          if (p == f_P && {1'b0, lvl} < e_drv) e_drv = {1'b0, lvl};
          if (pair && q == f_P && {1'b0, ~lvl} < e_drv) e_drv = {1'b0, ~lvl};
          if (op_ == 4'd1 && !hold && ri == f_R) e_r = msb ? (v << 1) : (v >> 1);
          data = raw;
        end else begin
          xx = f_cur[p]; b = nrzi ? (xx == c_line) : xx;
          b = b ^ inv;
          if (nrzi) c_line = xx;
          if (op_ == 4'd2) begin
            e_T = pair ? (xx == f_cur[q]) : b;
            if (!hold && ri == f_R) e_r = msb ? ((v << 1) | {15'd0, b}) : ((v >> 1) | {b, 15'd0});
          end else e_T = e_T | (b != top);
          data = b;
        end
        if (op_ == 4'd11 || op_ == 4'd12) begin
          if (!hold) c_crc = c_crc << 1;
        end else if (fc && op_ != 4'd13) c_crc = (c_crc << 1) ^ ((data ^ top) ? c_poly : 32'd0);
        if (frn) begin
          c_run = (c_run != 3'd0 && b == c_last) ? ((c_run == 3'd7) ? 3'd7 : c_run + 3'd1) : 3'd1;
          c_last = b;
        end
      end
      4'd3: begin                                           // branches
        c = lo[17:14]; i4 = lo[12:9]; ri = `F_RI; v = rf[ri]; pn = lo[13:9] ^ c_px;
        hit = (c_run == lo[11:9]) && (!lo[12] || c_last);
        empty = 1'b0;
        if (c == 4'd12) begin
          cb2 = lo[10:9] ^ f; empty = ~tx_ne[cb2];
          if (cfg_det) begin e_recv = 1'b1; e_reck = {2'd3, cb2}; e_recd = empty ? 16'h0100 : 16'h0200; end
        end
        case (c)
          4'd0:  tk = 1'b1;
          4'd1:  tk = (v == 16'd0);
          4'd2:  tk = (v != 16'd0);
          4'd3:  tk = v[0];
          4'd4:  tk = (v != 16'd1);
          4'd5:  tk = f_cur[pn];
          4'd6:  tk = ~f_cur[pn];
          4'd7:  tk = e_T;
          4'd8:  tk = ~e_T;
          4'd9:  tk = hit;
          4'd10: tk = ~hit;
          4'd11: tk = v[15];
          4'd12: tk = empty;
          4'd13: tk = 1'b1;
          4'd14: tk = 1'b1;
          4'd15: tk = c_last;
        endcase
        if (c == 4'd4  && ri == f_R) e_r = v - 16'd1;
        if (c == 4'd13 && ri == f_R) e_r = {7'd0, e_nxt};
        if (tk) e_nxt = (c == 4'd14) ? v[8:0] : lo[8:0];
      end
      4'd4: begin                                           // arithmetic and tests
        fn = lo[17:14]; i4 = lo[13:10]; ri = `F_RI; d = rf[ri];
        i4 = (am_ == 3'd1) ? aa_[3:0] : lo[3:0];             // the source shares its field with a register delay
        x = lo[9] ? {7'd0, lo[8:0]} : rf[`F_RI];
        case (fn)
          4'd9:  e_T = (d == x);
          4'd10: e_T = (d < x);
          4'd11: e_T = d[x[3:0]];
          4'd15: e_T = ^(d & x);
          default: if (ri == f_R) case (fn)
            4'd0:  e_r = x;
            4'd1:  e_r = d + x;
            4'd2:  e_r = d - x;
            4'd3:  e_r = d & x;
            4'd4:  e_r = d | x;
            4'd5:  e_r = d ^ x;
            4'd6:  e_r = d << x[3:0];
            4'd7:  e_r = d >> x[3:0];
            4'd8:  e_r = xt - x;
            4'd12: e_r = {x[7:0], x[15:8]};
            4'd13: e_r = c_crc[31:16];
            4'd14: e_r = c_crc[15:0];
            default: ;
          endcase
        endcase
      end
      4'd6: e_T = f_anyfree;                                // spin: T says whether a thread was free
      4'd7: if (lo[9]) e_nxt = lo[8:0];                     // cut, usurp: may go somewhere else afterwards
      4'd8: begin                                           // the host FIFOs
        ch = lo[11:10] ^ f; i4 = lo[15:12]; ri = `F_RI;
        if (lo[17]) begin
          e_recv = 1'b1;
          if (lo[9]) begin e_reck = {2'd2, ch}; e_recd = rf[ri]; end
          else begin e_reck = {2'd1, ch}; e_recd = lo[16] ? {8'd0, rf[ri][15:8]} : {8'd0, rf[ri][7:0]}; end
        end else begin
          tr = lo[8];
          have = tx_ne[ch]; byt = tx_data[8*ch +: 8];
          if (have) begin
            e_pop[ch] = 1'b1;
            if (ri == f_R) e_r = {byt, byt};
            if (tr) e_T = 1'b1;
            if (cfg_det) begin e_recv = 1'b1; e_reck = {2'd3, ch}; e_recd = {8'd0, byt}; end
          end else if (tr) begin
            e_T = 1'b0;
            if (cfg_det) begin e_recv = 1'b1; e_reck = {2'd3, ch}; e_recd = 16'h0100; end
          end else e_wait = 1'b1;
        end
      end
      4'd9: begin                                           // setn
        i4 = lo[13:10]; v = rf[`F_RI];
        n = (lo[5] ? v[4:0] : lo[4:0]) - 5'd1;
      end
      4'd10: begin                                          // the frame's own state
        fn = lo[17:14]; i4 = lo[13:10]; v = rf[`F_RI];
        case (fn)
          4'd0: c_crc = 32'd0;
          4'd1: for (i = 0; i < 32; i = i + 1) begin       // ones from the top down to the polynomial's lowest term
                  c_crc[i] = 1'b0;
                  for (j = 0; j <= i; j = j + 1) if (c_poly[j]) c_crc[i] = 1'b1;
                end
          4'd2: c_poly = {v, c_poly[15:0]};
          4'd3: c_poly = {c_poly[31:16], v};
          4'd4: begin c_run = 3'd0; c_line = lo[0]; end
          4'd5: c_px = lo[4:0];
          4'd8: c_lat = (lo[4:0] > 5'd16) ? 5'd16 : lo[4:0];
          4'd6: e_f = lo[1:0];
          4'd7: e_T = lo[0];
          default: ;
        endcase
      end
      4'd14: begin                                          // 2, 4, 8 or 16 pins at once
        p = lo[15:11] ^ c_px; i4 = lo[10:7]; ri = `F_RI; v = rf[ri];
        msb = lo[6]; inp = lo[5]; hold = lo[4]; z = lo[1]; wd = 5'd2 << lo[3:2];
        if (inp) begin
          g = 16'd0;
          for (i = 0; i < 16; i = i + 1)
            if (i < wd && ({1'b0, p} + i) < 32) g[i] = f_cur[p + i[4:0]];
          if (!hold && ri == f_R)
            e_r = (wd == 5'd16) ? g : msb ? ((v << wd) | g) : ((v >> wd) | (g << (5'd16 - wd)));
        end else begin
          g = (wd == 5'd16 || !msb) ? v : (v >> (5'd16 - wd));
          for (i = 0; i < 16; i = i + 1) begin
            vdrv = z ? 2'd2 : {1'b0, g[i]};
            if (i < wd && ({1'b0, p} + i) < 24 && (p + i[4:0]) == f_P && vdrv < e_drv) e_drv = vdrv;
          end
          if (!hold && !z && wd != 5'd16 && ri == f_R) e_r = msb ? (v << wd) : (v >> wd);
        end
      end
      4'd15: begin                                          // signals, the data memory, the trace
        fn = lo[17:14]; i4 = lo[13:10]; ri = `F_RI;
        case (fn)
          4'd1: begin
            e_sig = lo[3:0];
            if (cfg_mark) begin e_recv = 1'b1; e_reck = 4'd3; e_recd = {3'd0, lo[3:0], xpc}; end
          end
          4'd2: c_mp = rf[ri][MW-1:0];
          4'd3: begin e_get = 1'b1; if (ri == f_R) e_r = dm_q; c_mp = c_mp + 1'b1; end
          4'd4: begin e_put = 1'b1; e_putd = rf[ri]; c_mp = c_mp + 1'b1; end
          4'd5: if (lo[0]) begin e_recv = 1'b1; e_reck = 4'd3; e_recd = {3'd2, xth, xpc}; end
          default: ;
        endcase
      end
      default: ;
    endcase

    if (loopb != 2'd0 && n != 5'd0) begin
      n = n - 5'd1;
      e_nxt = xpc - ((loopb == 2'd1) ? 9'd0 : (loopb == 2'd2) ? 9'd1 : 9'd3);
    end
    e_n = n;

    e_crc  = (f == f_F) ? c_crc  : crc[f_F];
    e_poly = (f == f_F) ? c_poly : poly[f_F];
    e_run  = (f == f_F) ? c_run  : run[f_F];
    e_last = (f == f_F) ? c_last : lastb[f_F];
    e_line = (f == f_F) ? c_line : line[f_F];
    e_px   = (f == f_F) ? c_px   : pinx[f_F];
    e_lat  = (f == f_F) ? c_lat  : flat[f_F];
    e_mp   = (f == f_F) ? c_mp   : mp[f_F];

    // docs/TRACE.md: a record, a load or a store that finds its port busy has no effect and is fetched again
    e_retry = (e_recv & ~rec_free) | (e_get & ~dm_hit) | (e_put & ~dm_put_free);
  end

  // ---- the chip against it
  // One opcode to a proof (F_OP), which is only a way of handing the solver sixteen smaller questions: each
  // assertion below is guarded by "the instruction has this opcode", and the sixteen guards cover every word.
  // The task without F_OP proves the rest: when no instruction takes effect, nothing changes.
`ifdef F_OP
  wire f_case = xv & (ir[31:28] == `F_OP);
  wire f_did  = f_case & ~e_retry & ~e_wait;                // the instruction happens in this cycle
  always @(posedge clk) if (rst_n && f_case) begin
    assert (fx == ~e_retry);
    // what it orders for the pin, and nothing else
    assert (wcode[2*f_P +: 2] == 2'd3 - e_drv);
    // the thread: flag, loop counter, frame, where it goes next, and when if the advance is a plain delay
    if (fx) begin
      assert (nfl == e_T);
      assert (nn == e_n);
      assert (nf == e_f);
      assert (pop_wait == e_wait);
      if (!e_wait) assert (npc == e_nxt);
      if (!e_wait && e_timed) assert (nt == xt + e_delay);
    end
    // the ports
    assert (tx_pop == (fx ? e_pop : 4'd0));
    assert (rec_v == (fx & e_recv));
    if (rec_v) assert (rec_kind == e_reck && rec_data == e_recd && rec_t == xt);
    assert (dm_put == (fx & e_put));
    if (dm_put) assert (dm_d == e_putd);
    if (e_get | e_put) assert (dm_addr == mp[xf]);
  end
  // the state it leaves
  reg f_ok = 1'b0;
  always @(posedge clk) f_ok <= rst_n;
  always @(posedge clk) if (rst_n && f_ok && $past(f_did)) begin
    assert (rf[f_R]    == $past(e_r));
    assert (crc[f_F]   == $past(e_crc));
    assert (poly[f_F]  == $past(e_poly));
    assert (run[f_F]   == $past(e_run));
    assert (lastb[f_F] == $past(e_last));
    assert (line[f_F]  == $past(e_line));
    assert (pinx[f_F]  == $past(e_px));
    assert (flat[f_F]  == ($past(kill_all) ? 5'd0 : $past(e_lat)));      // (a kill gives every frame the host's latency back)
    assert (mp[f_F]    == $past(e_mp));
    assert (sig        == $past(e_sig));
  end
`else
  // no instruction, one that is fetched again, a pop that waits: nothing is ordered and nothing changes
  wire f_none = ~xv | e_retry | e_wait;
  always @(posedge clk) if (rst_n && !xv) begin
    assert (!fx && wcode[2*f_P +: 2] == 2'd0 && tx_pop == 4'd0 && !rec_v && !dm_put);
  end
  reg f_ok = 1'b0;
  always @(posedge clk) f_ok <= rst_n;
  always @(posedge clk) if (rst_n && f_ok && $past(f_none)) begin
    assert (rf[f_R]    == $past(rf[f_R]));
    assert (crc[f_F]   == $past(crc[f_F]));
    assert (poly[f_F]  == $past(poly[f_F]));
    assert (run[f_F]   == $past(run[f_F]));
    assert (lastb[f_F] == $past(lastb[f_F]));
    assert (line[f_F]  == $past(line[f_F]));
    assert (pinx[f_F]  == $past(pinx[f_F]));
    assert (flat[f_F]  == ($past(kill_all) ? 5'd0 : $past(flat[f_F])));
    assert (mp[f_F]    == $past(mp[f_F]));
    assert (sig        == 4'd0);
  end
`endif
