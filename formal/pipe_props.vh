// The pipeline cannot be seen.  Included by core_props.vh when F_PIPE is defined.
//
// Three stages, a guess at what each thread will do next, squashes, instructions fetched again, a thread that
// runs on without going back to the queue: none of it shows in what a program does.  Two statements say so.
//
//  1. Every instruction executed is the word the program memory holds at the thread's pc.
//     Take any address f_A, and call f_W the word the memory returns whenever that address is read.  Then an
//     instruction in stage X with pc f_A is f_W.
//
//  2. Every instruction finds its thread as the thread's last instruction left it.
//     Take any thread f_i.  sh_pc, sh_n, sh_T and sh_f follow what its instructions say comes next: the next
//     pc, the loop counter, the flag and the frame that the instruction in X hands on when it takes effect
//     (that those are what docs/ISA.md says is the proof `isa`), or what a start gives a new thread (the pc
//     and frame asked for, counter and flag zero).  Then whenever an instruction of thread f_i is in X, it is
//     at sh_pc and sees sh_n, sh_T and sh_f, however many cycles, squashes and other threads lay between.
//
// The other assertions are what makes these two provable by induction: where a thread's state lives while it
// is in the queue (the per-thread registers), while it is in X, and in the one-cycle gap of a refetch.

  // ---- 1. fetch
  (* anyconst *) reg [8:0]  f_A;
  (* anyconst *) reg [31:0] f_W;
  reg f_rdA = 1'b0;                                         // address f_A was read in the last cycle
  always @(posedge clk) f_rdA <= rst_n & imem_en & (imem_addr == f_A);
  always @* if (f_rdA) assume (imem_q == f_W);              // the program does not change while it runs
  always @(posedge clk) if (rst_n) begin
    if (dv) assert (f_rdA == (dpc == f_A));                 // D knows which address its word came from
    if (xv && xpc == f_A) assert (ir == f_W);
  end

  // ---- 2. thread state
  (* anyconst *) reg [TW-1:0] f_i;
  always @* assume (f_i < NT);
  reg [8:0] sh_pc;
  reg [4:0] sh_n;
  reg       sh_T;
  reg [1:0] sh_f;
  always @(posedge clk) begin
    if (spawn_ack && fslot == f_i) begin                    // started by the host
      sh_pc <= spawn_pc; sh_n <= 5'd0; sh_T <= 1'b0; sh_f <= spawn_frame;
    end
    if (do_spin && any_free && fslot == f_i) begin          // started by a thread: its frame, or the one it names
      sh_pc <= ir[8:0]; sh_n <= 5'd0; sh_T <= 1'b0; sh_f <= ir[13] ? ir[15:14] : xf;
    end
    if (fx && xth == f_i) begin                             // its own instruction takes effect
      sh_pc <= pop_wait ? xpc : npc; sh_n <= nn; sh_T <= nfl; sh_f <= nf;
    end
  end

  // (that no thread is its own ancestor, and that the thread in the pipeline is one that exists, which
  // matters in a build with fewer than sixteen, are statements of the family proofs; taken from there)
  always @* begin : f_tree1
    integer k;
    for (k = 0; k < NT; k = k + 1) if (st[k] != S_FREE) assume (!anc[k][k]);
    if (xv) assume (xth < NT);
    if (dv) assume (dth < NT);
  end
  always @(posedge clk) if (rst_n) begin                              // whoever is in the pipeline is alive
    if (xv) assert (st[xth] != S_FREE);
    if (dv) assert (st[dth] != S_FREE);
  end

  wire f_alive = (st[f_i] != S_FREE);
  wire f_inx   = xv & (xth == f_i);                                   // its instruction is in X
  wire f_gap   = ~xv & dv & ~dnew & (dth == f_i);                     // X is empty for a cycle while its next word is fetched again
  always @(posedge clk) if (rst_n) begin
    // the statement
    if (f_inx) assert (xpc == sh_pc && xn == sh_n && xfl == sh_T && xf == sh_f);
    // what it rests on
    if (f_inx | f_gap) assert (f_alive);
    if (f_gap) assert (xth == f_i && dpc == sh_pc && xn == sh_n && xfl == sh_T && xf == sh_f);
    if (dv && !dnew) assert (dth == xth);                             // a word fetched to follow belongs to the thread in X
    if (dv && dnew && xv) assert (dth != xth);                        // a thread is never issued twice
    if (dv && dnew && dth == f_i) assert (f_alive && dpc == pc[f_i]);
    if (f_alive && !f_inx && !f_gap)                                  // in the queue: the per-thread registers hold it
      assert (pc[f_i] == sh_pc && cnt[f_i] == sh_n && tf[f_i] == sh_T && fr[f_i] == sh_f);
  end
