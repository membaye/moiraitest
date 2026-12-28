#!/usr/bin/env python3
"""Do the proofs notice a broken chip?

Each entry plants one fault in a copy of the RTL and runs the proof that should catch it.  The proof must no
longer go through: either the solver finds a run from reset that breaks a property (FAIL), or the properties
stop being inductive (reported here as "no proof").  A proof that still passes says less than it seems to.

    python3 formal/planted.py            all faults
    python3 formal/planted.py merge      the ones whose name contains "merge"
"""
import os, re, shutil, subprocess, sys, tempfile

here = os.path.dirname(os.path.abspath(__file__))
src = os.path.join(here, '..', 'src')

# (name, file, text to find, replacement, sby file, task)
FAULTS = [
    ('merge: the last writer wins', 'moirai_core.v',
     "wmerge[2*k +: 2] = (a[2*k +: 2] > b[2*k +: 2]) ? a[2*k +: 2] : b[2*k +: 2];",
     "wmerge[2*k +: 2] = (b[2*k +: 2] != 2'd0) ? b[2*k +: 2] : a[2*k +: 2];", 'core.sby', 'future'),
    ('slot: one cycle further out', 'moirai_core.v',
     "xt[FW-1:0] + cfg_lat[FW-1:0];", "xt[FW-1:0] + cfg_lat[FW-1:0] + 1'b1;", 'core.sby', 'future'),
    ('schedule: the slot in use is not cleared', 'moirai_core.v',
     "if (i[FW-1:0] == now[FW-1:0])  fut[i] <= 48'd0;", "if (1'b0)  fut[i] <= 48'd0;", 'core.sby', 'future'),
    ('pins: high beats low when applied', 'moirai_core.v',
     "2'd3: begin pin_o[i] <= 1'b0; pin_oe[i] <= 1'b1; end", "2'd3: begin pin_o[i] <= 1'b1; pin_oe[i] <= 1'b1; end", 'core.sby', 'future'),
    ('pick: a tie goes to the higher id', 'moirai_core.v',
     "wire r = key[2*g+1] > key[2*g];", "wire r = key[2*g+1] >= key[2*g];", 'core.sby', 'order16'),
    ('pick: ages compared in four bits', 'moirai_core.v',
     "wire [4:0] age = now[4:0] - tm[ID][4:0];", "wire [4:0] age = {1'b0, now[3:0] - tm[ID][3:0]};", 'core.sby', 'order16'),
    ('pick: the thread in D can be picked again', 'moirai_core.v',
     "& ~(dv & dth == k[TW-1:0]);", ";", 'core.sby', 'order16'),
    ('pick, 12 threads: ids dealt to the leaves in plain order', 'moirai_core.v',
     "localparam integer ID = (g + 2*NT - LP) % NT;", "localparam integer ID = g;", 'core.sby', 'order12'),
    ('pick, 14 threads: ids dealt to the leaves in plain order', 'moirai_core.v',
     "localparam integer ID = (g + 2*NT - LP) % NT;", "localparam integer ID = g;", 'core.sby', 'order14'),
    ('history: one sample skipped', 'moirai_core.v',
     "for (i = 1; i < HD; i = i + 1) hist[i] <= hist[i-1];",
     "for (i = 1; i < HD; i = i + 1) hist[i] <= (i == 5) ? hist[i-2] : hist[i-1];", 'core.sby', 'past'),
    ('history: read one cycle too far back', 'moirai_core.v',
     "wire [4:0] hidx = (lag > 5'd15) ? 5'd15 : lag;", "wire [4:0] hidx = (lag > 5'd14) ? 5'd15 : lag + 5'd1;", 'core.sby', 'past'),
    ('late flag: nothing said at 31 cycles behind', 'moirai_core.v',
     "if (lag == 5'd31) ev_late <= 1'b1;", "", 'core.sby', 'late'),
    ('late flag: a write exactly at the latency passes', 'moirai_core.v',
     "wire        late  = (lag >= cfg_lat);", "wire        late  = (lag > cfg_lat);", 'core.sby', 'late'),
    ('sync: the oldest change in the window is taken', 'moirai_core.v',
     "for (k = HD-2; k >= 0; k = k - 1)\n      if (k[4:0] >= lag && hist[k][wpin] != hist[k+1][wpin])",
     "for (k = 0; k < HD-1; k = k + 1)\n      if (k[4:0] >= lag && hist[k][wpin] != hist[k+1][wpin])", 'core.sby', 'sync'),
    ('sync: a change after the thread\'s own time counts', 'moirai_core.v',
     "if (k[4:0] >= lag && hist[k][wpin] != hist[k+1][wpin])", "if (k[4:0] + 5'd1 >= lag && hist[k][wpin] != hist[k+1][wpin])", 'core.sby', 'sync'),
    ('sync: the window is a cycle too long', 'moirai_core.v', "({2'b0, sk} < slim)", "({2'b0, sk} <= slim)", 'core.sby', 'sync'),
    ('sync: one bit after an edge, not one and a half', 'moirai_core.v',
     "wire [16:0] sadv = {1'b0, dreg} + {2'b0, dreg[15:1]};", "wire [16:0] sadv = {1'b0, dreg};", 'core.sby', 'sync'),
    ('sync: the pin field of a wait is followed', 'moirai_core.v',
     "wire [4:0] wpin = sync ? pa : aa[4:0] ^ pinx[xf];", "wire [4:0] wpin = aa[4:0] ^ pinx[xf];", 'core.sby', 'sync'),
    ('sync: a thread far behind is put to sleep', 'moirai_core.v', "sin ? (sadv <= {13'd0, sk}) :", "sin ? 1'b0 :", 'core.sby', 'sync'),
    ('sync: the scaled bit time is ignored for the half', 'moirai_core.v',
     "wire [16:0] sadv = {1'b0, dreg} + {2'b0, dreg[15:1]};", "wire [16:0] sadv = {1'b0, dreg} + {2'b0, vb[15:1]};", 'core.sby', 'sync'),
    ('late flag: a sync window past the history passes', 'moirai_core.v', "if (slate) ev_late <= 1'b1;", "", 'core.sby', 'late'),
    ('late flag: a sync window one cycle past the history passes', 'moirai_core.v', "(slim > 6'd16)", "(slim > 6'd17)", 'core.sby', 'late'),
    ('pin 26 watches pins 1 and 2', 'moirai_core.v',
     "~(pin_i[3] | pin_i[2] | hist[0][3] | hist[0][2])", "~(pin_i[2] | pin_i[1] | hist[0][2] | hist[0][1])", 'core.sby', 'sync'),
    ('pin 24 is high after a single cycle of both low', 'moirai_core.v',
     "~(pin_i[1] | pin_i[0] | hist[0][1] | hist[0][0])", "~(pin_i[1] | pin_i[0])", 'core.sby', 'sync'),
    ('fifo: full one byte early is ignored', 'moirai_fifo.v',
     "if (push & ~full) begin", "if (push) begin", 'fifo.sby', 'prove'),
    ('fifo: pop moves the write pointer', 'moirai_fifo.v',
     "if (pop & ne) rp <= rp + 1'b1;", "if (pop & ne) begin rp <= rp + 1'b1; wp <= wp + 1'b1; end", 'fifo.sby', 'prove'),
    # ---- the trace and data memory (tape prove)
    ('tape: a record landing on the word a thread has loaded leaves it loaded', 'moirai_tape.v',
     "if (rec_wr & (wp == ha))    head_v <= 1'b0;", "if (1'b0)    head_v <= 1'b0;", 'tape.sby', 'prove'),
    ('tape: so does a word written there by the host', 'moirai_tape.v',
     "if (hw_wr & (h_addr == ha)) head_v <= 1'b0;", "if (1'b0) head_v <= 1'b0;", 'tape.sby', 'prove'),
    ('tape: the host keeps its copy of a word a thread stores to', 'moirai_tape.v',
     "if ((rec_wr & (wp == h_addr)) | (put_wr & (put_a[AW:1] == h_addr))) hq_v <= 1'b0;",
     "if (rec_wr & (wp == h_addr)) hq_v <= 1'b0;", 'tape.sby', 'prove'),
    ('tape: the host keeps its copy of a word a record is written to', 'moirai_tape.v',
     "if ((rec_wr & (wp == h_addr)) | (put_wr & (put_a[AW:1] == h_addr))) hq_v <= 1'b0;",
     "if (put_wr & (put_a[AW:1] == h_addr)) hq_v <= 1'b0;", 'tape.sby', 'prove'),
    ('tape: a store patches the other half of the loaded word', 'moirai_tape.v',
     "if (paddr[0]) head_d[31:16] <= pdata; else head_d[15:0] <= pdata;",
     "if (paddr[0]) head_d[15:0] <= pdata; else head_d[31:16] <= pdata;", 'tape.sby', 'prove'),
    ('tape: a store is written to both halves of the word', 'moirai_tape.v',
     "assign mem_bm   = put_wr ? (put_a[0] ? 32'hFFFF0000 : 32'h0000FFFF) : 32'hFFFFFFFF;",
     "assign mem_bm   = 32'hFFFFFFFF;", 'tape.sby', 'prove'),
    ('tape: a host write does not wait for a store', 'moirai_tape.v',
     "wire hw_wr  = ~rec_wr & ~put_wr & ~hd_rd & hw_v;", "wire hw_wr  = ~rec_wr & ~hd_rd & hw_v;", 'tape.sby', 'prove'),
    ('tape: a read goes on when the host has moved its address', 'moirai_tape.v',
     "rd_host  <= hq_rd & ~h_next & ~h_addr_set;", "rd_host  <= hq_rd;", 'tape.sby', 'prove'),
    ('tape: a loaded word is filed under the address asked for next', 'moirai_tape.v',
     "if (rd_head) begin head_a <= rd_a; head_v <= 1'b1; end", "if (rd_head) begin head_a <= want_a; head_v <= 1'b1; end", 'tape.sby', 'prove'),
    ('tape: a store that arrives with the word being loaded is not put into it', 'moirai_tape.v',
     "wire          pv    = put_v | dm_put;", "wire          pv    = put_v;", 'tape.sby', 'prove'),
    ('tape: a thread record leaves when another source is written', 'moirai_tape.v',
     "if (leave_t & ~rec_v)     pt_v <= 1'b0;", "if (leave & ~rec_v)     pt_v <= 1'b0;", 'tape.sby', 'prove'),
    ('tape: a record that finds the ring full is dropped without the flag', 'moirai_tape.v',
     "if (w_drop) ovf <= 1'b1;", "", 'tape.sby', 'prove'),
    ('tape: no epoch word when the epoch changes', 'moirai_tape.v',
     "wire        need_ep = ~ep_ok | (last_ep != cur_ep);", "wire        need_ep = ~ep_ok;", 'tape.sby', 'prove'),
    ('tape: no fresh epoch word every 32 records', 'moirai_tape.v',
     "if (anchor == 5'd31) ep_ok <= 1'b0;", "", 'tape.sby', 'prove'),
    ('tape: the ring wraps to word 0, not to its first word', 'moirai_tape.v',
     "wire [AW-1:0] wp_n = (wp == TOP) ? cfg_split : wp + 1'b1;", "wire [AW-1:0] wp_n = wp + 1'b1;", 'tape.sby', 'prove'),
    ('tape: a frozen ring takes one more record', 'moirai_tape.v',
     "wire        w_go   = any & ~frozen;", "wire        w_go   = any;", 'tape.sby', 'prove'),
    ('tape: a thread start that waits while the ring is frozen is still there when it is armed again', 'moirai_tape.v',
     "pa_v <= 1'b0; pb_v <= 1'b0; ps_v <= 1'b0; pt_v <= 1'b0;\n      end\n\n      if (h_freeze)",
     "pa_v <= 1'b0; pb_v <= 1'b0; pt_v <= 1'b0;\n      end\n\n      if (h_freeze)", 'tape.sby', 'prove'),
    ('tape: a change in what the chip drives replaces one still waiting without the flag', 'moirai_tape.v',
     "if (pb_v & ~leave_b & ~frozen) dropped <= 1'b1;", "", 'tape.sby', 'prove'),
    # ---- the host port (host prove)
    ('host: the next memory word is asked for when the first byte begins, also after the last word', 'moirai_host.v',
     "idx[1:0] == 2'd1) begin\n            h_next <= 1'b1;", "idx[1:0] == 2'd0) begin\n            h_next <= 1'b1;", 'host.sby', 'prove'),
    ('host: a memory word that had not arrived is sent without the flag', 'moirai_host.v',
     "if (!hv) stale <= 1'b1;", "", 'host.sby', 'prove'),
    ('host: the second byte of a memory word comes from the memory as it is by then', 'moirai_host.v',
     "2'd1:    rd = hold[23:16];", "2'd1:    rd = h_q[23:16];", 'host.sby', 'prove'),
    ('host: a byte for a full FIFO is dropped in silence', 'moirai_host.v',
     "if (|(tx_push & tx_full)) lost <= 1'b1;", "", 'host.sby', 'prove'),
    ('host: a start on top of a waiting start says nothing', 'moirai_host.v',
     "if (spawn_req & ~spawn_ack) lost <= 1'b1;", "", 'host.sby', 'prove'),
    ('host: kill leaves a waiting start', 'moirai_host.v',
     "if (din[0]) spawn_req <= 1'b0;", "", 'host.sby', 'prove'),
    ('host: a program word is offered after three bytes', 'moirai_host.v',
     "if (idx == 4'd5) mw_req <= 1'b1;", "if (idx == 4'd4) mw_req <= 1'b1;", 'host.sby', 'prove'),
    ('host: the program address does not advance', 'moirai_host.v',
     "if (mw_ack) begin mw_req <= 1'b0; mw_addr <= mw_addr + 9'd1; end", "if (mw_ack) begin mw_req <= 1'b0; end", 'host.sby', 'prove'),
    ('host: a FIFO byte goes to the next FIFO', 'moirai_host.v',
     "tx_push <= 4'd1 << a[1:0]; tx_din <= din;", "tx_push <= 4'd2 << a[1:0]; tx_din <= din;", 'host.sby', 'prove'),
    ('host: bytes are shifted out the wrong way', 'moirai_host.v',
     "? rd : {so[6:0], 1'b0};", "? rd : {1'b0, so[7:1]};", 'host.sby', 'prove'),
    ('host: the trace read pointer takes eight bits', 'moirai_host.v',
     "else if (idx == 4'd1) begin h_ptr <= {ph, din}; h_rp_set <= 1'b1; end", "else if (idx == 4'd1) begin h_ptr <= {1'b0, din}; h_rp_set <= 1'b1; end", 'host.sby', 'prove'),
    ('host: clear flags leaves "write lost" up', 'moirai_host.v',
     "if (din[1]) begin stale <= 1'b0; lost <= 1'b0; end", "if (din[1]) begin stale <= 1'b0; end", 'host.sby', 'prove'),
    ('host: the trace state is read as it is, not as it was when the read began', 'moirai_host.v',
     "4'd1:    rd = s_wp[7:0];", "4'd1:    rd = wp[7:0];", 'host.sby', 'prove'),
    ('host: the latency is taken from the top of the byte', 'moirai_host.v',
     "7'h01: cfg_lat <= din[4:0];", "7'h01: cfg_lat <= din[7:3];", 'host.sby', 'prove'),
    ('host: a data word on top of a waiting program word says nothing', 'moirai_host.v',
     "if ((mw_req & ~mw_ack) | (h_wr & ~h_wr_ack)) lost <= 1'b1;", "if (h_wr & ~h_wr_ack) lost <= 1'b1;", 'host.sby', 'prove'),
    ('host: a thread start takes its address from the first byte', 'moirai_host.v',
     "else begin spawn_pc[7:0] <= din; spawn_req <= 1'b1; idx <= 4'd0; end", "else begin spawn_req <= 1'b1; idx <= 4'd0; end", 'host.sby', 'prove'),
    # ---- the instruction set (isa_pin .. isa_misc, one proof for each opcode, and isa_rest)
    ('isa: sub adds', 'moirai_core.v',
     "wire [15:0] addsub = (ir[17:14] == 4'd1) ? va + src : va - src;", "wire [15:0] addsub = va + src;", 'core.sby', 'isa_alu'),
    ('isa: shr looks at three bits of the count', 'moirai_core.v',
     "4'd7: wd = va >> src[3:0];", "4'd7: wd = va >> src[2:0];", 'core.sby', 'isa_alu'),
    ('isa: par is the parity of the OR', 'moirai_core.v',
     "4'd15: nfl = ^(va & src);", "4'd15: nfl = ^(va | src);", 'core.sby', 'isa_alu'),
    ('isa: tlt is less or equal', 'moirai_core.v',
     "4'd10: nfl = (va < src);", "4'd10: nfl = (va <= src);", 'core.sby', 'isa_alu'),
    ('isa: g registers are the frame\'s own', 'moirai_core.v',
     "rmap = r[3] ? {2'b00, r[2:0]} : {f, r[2:0]};", "rmap = {f, r[2:0]};", 'core.sby', 'isa_alu'),
    ('isa: NRZI changes the line for a 1', 'moirai_core.v',
     "wire        o_lvl = ir[2] ? (line[xf] ^ ~o_bit) : o_bit;", "wire        o_lvl = ir[2] ? (line[xf] ^ o_bit) : o_bit;", 'core.sby', 'isa_out'),
    ('isa: out shifts although told to hold', 'moirai_core.v',
     "O_OUT: begin we = ~ir[4];", "O_OUT: begin we = 1'b1;", 'core.sby', 'isa_out'),
    ('isa: the CRC is fed the bit after inversion', 'moirai_core.v',
     "wire        c_in  = (is_in ? i_bit : o_raw) ^ cb;", "wire        c_in  = (is_in ? i_bit : o_bit) ^ cb;", 'core.sby', 'isa_out'),
    ('isa: pair drives both lines the same way', 'moirai_core.v',
     "if (ir[3] && pb == k[4:0]) c2 = o_lvl ? 2'd3 : 2'd2;", "if (ir[3] && pb == k[4:0]) c2 = o_lvl ? 2'd2 : 2'd3;", 'core.sby', 'isa_out'),
    ('isa: in, least significant first, enters one place low', 'moirai_core.v',
     "wd = ir[6] ? {va[14:0], i_bit} : {i_bit, va[15:1]}; end", "wd = ir[6] ? {va[14:0], i_bit} : {1'b0, i_bit, va[14:1]}; end", 'core.sby', 'isa_in'),
    ('isa: the run monitor stops at six', 'moirai_core.v',
     "(run[xf] == 3'd7) ? 3'd7 : run[xf] + 3'd1;", "(run[xf] >= 3'd6) ? 3'd6 : run[xf] + 3'd1;", 'core.sby', 'isa_in'),
    ('isa: djnz loops once more', 'moirai_core.v',
     "4'd4:  taken = (va != 16'd1);", "4'd4:  taken = (va != 16'd0);", 'core.sby', 'isa_br'),
    ('isa: call saves its own address', 'moirai_core.v',
     "wd = (cond == 4'd4) ? va - 16'd1 : {7'd0, pcp1};", "wd = (cond == 4'd4) ? va - 16'd1 : {7'd0, xpc};", 'core.sby', 'isa_br'),
    ('isa: loop3 goes back two', 'moirai_core.v',
     "(lb == 2'd1) ? 9'd0 : (lb == 2'd2) ? 9'd1 : 9'd3;\n  wire [8:0] pcp1", "(lb == 2'd1) ? 9'd0 : (lb == 2'd2) ? 9'd1 : 9'd2;\n  wire [8:0] pcp1", 'core.sby', 'isa_pin'),
    ('isa: the second pin of a pin instruction takes the first one\'s level', 'moirai_core.v',
     "if (pb == k[4:0]) c2 = 2'd3 - ir[13:12];", "if (pb == k[4:0]) c2 = 2'd3 - ir[6:5];", 'core.sby', 'isa_pin'),
    ('isa: setn from a register takes four bits', 'moirai_core.v',
     "(ir[5] ? va[4:0] : ir[4:0]) - 5'd1", "(ir[5] ? {1'b0, va[3:0]} : ir[4:0]) - 5'd1", 'core.sby', 'isa_setn'),
    ('isa: crc1 sets all 32 bits whatever the width', 'moirai_core.v',
     "wire [31:0] cmask = pol | (~pol + 32'd1);", "wire [31:0] cmask = 32'hffffffff;", 'core.sby', 'isa_sys'),
    ('isa: the frame instruction is read as pinx', 'moirai_core.v',
     "wire [1:0] nf = (op == O_SYS & ir[17:14] == 4'd6) ? ir[1:0] : xf;", "wire [1:0] nf = (op == O_SYS & ir[17:14] == 4'd5) ? ir[1:0] : xf;", 'core.sby', 'isa_sys'),
    ('isa: outc shifts the CRC although told to hold', 'moirai_core.v',
     "if (op == O_OUTC | op == O_INC) begin if (!ir[4]) crc[xf] <= csh; end", "if (op == O_OUTC | op == O_INC) begin crc[xf] <= csh; end", 'core.sby', 'isa_outc'),
    ('isa: inc forgets an earlier mismatch', 'moirai_core.v',
     "O_INC: nfl = xfl | (i_bit != cb);", "O_INC: nfl = (i_bit != cb);", 'core.sby', 'isa_inc'),
    ('isa: outs repeats the last bit', 'moirai_core.v',
     "(op == O_OUTS) ? ~lastb[xf]", "(op == O_OUTS) ? lastb[xf]", 'core.sby', 'isa_outs'),
    ('isa: wide out drives the levels the wrong way round', 'moirai_core.v',
     "c1 = ir[1] ? 2'd1 : wgrp[d[3:0]] ? 2'd2 : 2'd3;", "c1 = ir[1] ? 2'd1 : wgrp[d[3:0]] ? 2'd3 : 2'd2;", 'core.sby', 'isa_wio'),
    ('isa: wide in of four pins, most significant first, keeps the wrong bits', 'moirai_core.v',
     "wi_next = {va[11:0], win[3:0]}; end", "wi_next = {va[12:1], win[3:0]}; end", 'core.sby', 'isa_wio'),
    ('isa: pop fills one half of the register', 'moirai_core.v',
     "O_FIFO: begin we = is_pop & pop_ok; wd = {txd, txd}; end", "O_FIFO: begin we = is_pop & pop_ok; wd = {8'd0, txd}; end", 'core.sby', 'isa_fifo'),
    ('isa: push sends the other byte', 'moirai_core.v',
     "{8'd0, ir[16] ? va[15:8] : va[7:0]}", "{8'd0, ir[16] ? va[7:0] : va[15:8]}", 'core.sby', 'isa_fifo'),
    ('isa: a pop that only tries reports the opposite', 'moirai_core.v',
     "O_FIFO: if (ir[8] & is_pop) nfl = pop_ok;", "O_FIFO: if (ir[8] & is_pop) nfl = ~pop_ok;", 'core.sby', 'isa_fifo'),
    ('isa: tget does not step the pointer', 'moirai_core.v',
     "if (is_tget | is_tput) mp[xf] <= mp_w;", "if (is_tput) mp[xf] <= mp_w;", 'core.sby', 'isa_misc'),
    ('isa: seek moves frame 0\'s pointer', 'moirai_core.v',
     "if (is_seek)           mp[xf] <= va[MW-1:0];", "if (is_seek)           mp[2'd0] <= va[MW-1:0];", 'core.sby', 'isa_misc'),
    ('isa: a quarter of the register delay is an eighth', 'moirai_core.v',
     "(aa[5:4] == 2'd2) ? {2'b0, vb[15:2]} : vb + {1'b0, vb[15:1]};", "(aa[5:4] == 2'd2) ? {3'b0, vb[15:3]} : vb + {1'b0, vb[15:1]};", 'core.sby', 'isa_misc'),
    ('isa: an instruction that is fetched again writes its register all the same', 'moirai_core.v',
     "we = we & fx;", "we = we & xv;", 'core.sby', 'isa_rest'),
    ('isa: ldi counts as a delay of what its top bits say', 'moirai_core.v',
     "wire [6:0]  aa  = (op == O_LDI) ? 7'd0  : ir[24:18];", "wire [6:0]  aa  = ir[24:18];", 'core.sby', 'isa_ldi'),
    ('isa: spin leaves the flag alone', 'moirai_core.v',
     "O_SPIN: nfl = any_free;", "O_SPIN: nfl = xfl;", 'core.sby', 'isa_spin'),
    ('isa: cut with a label goes on to the next word', 'moirai_core.v',
     "(br_t | cut_j) ? ir[8:0] : pcp1;", "br_t ? ir[8:0] : pcp1;", 'core.sby', 'isa_cut'),
    # ---- the pipeline (pipe) and families (family6)
    ('pipe: a thread runs on with a word from the wrong address', 'moirai_core.v',
     "wire wrong  = runs & ~(dv & (dth == xth) & (dpc == npc));", "wire wrong  = runs & ~(dv & (dth == xth));", 'core.sby', 'pipe'),
    ('pipe: a word fetched for a thread that then did not run on is executed', 'moirai_core.v',
     "wire        go  = dv & ~wrong & ~redo & ~drop;", "wire        go  = dv & ~wrong & ~redo;", 'core.sby', 'pipe'),
    ('pipe: a thread entering X gets the flag of the thread before it', 'moirai_core.v',
     "xt <= tm[dth]; xn <= cnt[dth]; xfl <= tf[dth]; xf <= fr[dth];", "xt <= tm[dth]; xn <= cnt[dth]; xfl <= tf[xth]; xf <= fr[dth];", 'core.sby', 'pipe'),
    ('pipe: a thread that runs on keeps its old loop counter', 'moirai_core.v',
     "xn <= nn; xfl <= nfl; xf <= nf;\n        if (step_ok) xt <= nt;", "xfl <= nfl; xf <= nf;\n        if (step_ok) xt <= nt;", 'core.sby', 'pipe'),
    ('pipe: a pop that waits moves on to the next word', 'moirai_core.v',
     "wire [8:0]  pc_w  = fx ? (pop_wait ? xpc : npc) : pc[xth];", "wire [8:0]  pc_w  = fx ? npc : pc[xth];", 'core.sby', 'pipe'),
    ('pipe: D forgets which address it read', 'moirai_core.v',
     "else if (follow) begin dth <= dth;  dpc <= q_next;   dnew <= 1'b0; end", "else if (follow) begin dth <= dth;  dpc <= dpc + 9'd1;   dnew <= 1'b0; end", 'core.sby', 'pipe'),
    ('family: a thread that ends stays in its descendants\' ancestry', 'moirai_core.v',
     "if (ended) for (i = 0; i < NT; i = i + 1) anc[i][xth] <= 1'b0;", "if (1'b0) for (i = 0; i < NT; i = i + 1) anc[i][xth] <= 1'b0;", 'core.sby', 'family6'),
    ('family: a new thread does not inherit its grandparents', 'moirai_core.v',
     "anc[fslot] <= anc[xth] | me; par[fslot] <= xth;", "anc[fslot] <= me; par[fslot] <= xth;", 'core.sby', 'family6'),
    ('family: usurp leaves the parent among the descendants\' ancestors', 'moirai_core.v',
     "if (desc[i]) anc[i][par[xth]] <= 1'b0;", "if (1'b0) anc[i][par[xth]] <= 1'b0;", 'core.sby', 'family6'),
    ('family: cut frees the whole of the parent\'s family', 'moirai_core.v',
     "~is_cut ? {NT{1'b0}} : ~ir[16] ? desc :", "~is_cut ? {NT{1'b0}} : ~ir[16] ? pdesc :", 'core.sby', 'family6'),
    # the same four against the proof by threads, where one task has to notice (14 threads, the task of thread 3)
    ('family, by threads: a thread that ends stays in its descendants\' ancestry', 'moirai_core.v',
     "if (ended) for (i = 0; i < NT; i = i + 1) anc[i][xth] <= 1'b0;", "if (1'b0) for (i = 0; i < NT; i = i + 1) anc[i][xth] <= 1'b0;", 'core.sby', 'fam14_3'),
    ('family, by threads: a new thread does not inherit its grandparents', 'moirai_core.v',
     "anc[fslot] <= anc[xth] | me; par[fslot] <= xth;", "anc[fslot] <= me; par[fslot] <= xth;", 'core.sby', 'fam14_3'),
    ('family, by threads: usurp leaves the parent among the descendants\' ancestors', 'moirai_core.v',
     "if (desc[i]) anc[i][par[xth]] <= 1'b0;", "if (1'b0) anc[i][par[xth]] <= 1'b0;", 'core.sby', 'fam14_3'),
    ('family, by threads: cut frees the whole of the parent\'s family', 'moirai_core.v',
     "~is_cut ? {NT{1'b0}} : ~ir[16] ? desc :", "~is_cut ? {NT{1'b0}} : ~ir[16] ? pdesc :", 'core.sby', 'fam14_3'),
    # ---- what the family instructions do (kin6: the RTL is the same text for any number of threads)
    ('kin: cut frees the whole of the parent\'s family', 'moirai_core.v',
     "~is_cut ? {NT{1'b0}} : ~ir[16] ? desc :", "~is_cut ? {NT{1'b0}} : ~ir[16] ? pdesc :", 'core.sby', 'kin6'),
    ('kin: usurp leaves the parent among the descendants\' ancestors', 'moirai_core.v',
     "if (desc[i]) anc[i][par[xth]] <= 1'b0;", "if (1'b0) anc[i][par[xth]] <= 1'b0;", 'core.sby', 'kin6'),
    ('kin: usurp spares the parent itself', 'moirai_core.v',
     "has_par ? (pdesc | ({{(NT-1){1'b0}}, 1'b1} << par[xth])) & ~me & ~desc", "has_par ? pdesc & ~me & ~desc", 'core.sby', 'kin6'),
    ('kin: the usurper keeps its own ancestors', 'moirai_core.v',
     "anc[xth] <= anc[par[xth]]; par[xth] <= par[par[xth]];", "par[xth] <= par[par[xth]];", 'core.sby', 'kin6'),
    ('kin: a new thread does not inherit its grandparents', 'moirai_core.v',
     "anc[fslot] <= anc[xth] | me; par[fslot] <= xth;", "anc[fslot] <= me; par[fslot] <= xth;", 'core.sby', 'kin6'),
    ('kin: a new thread takes the highest free number', 'moirai_core.v',
     "for (k = NT-1; k >= 0; k = k - 1) if (freev[k]) fslot = k[TW-1:0];", "for (k = 0; k < NT; k = k + 1) if (freev[k]) fslot = k[TW-1:0];", 'core.sby', 'kin6'),
    ('kin: a new thread starts at the present cycle, not at its parent\'s time', 'moirai_core.v',
     "st[fslot] <= S_READY; pc[fslot] <= ir[8:0]; tm[fslot] <= xt; cnt[fslot] <= 5'd0;", "st[fslot] <= S_READY; pc[fslot] <= ir[8:0]; tm[fslot] <= now; cnt[fslot] <= 5'd0;", 'core.sby', 'kin6'),
    ('kin: a thread that ends stays in its descendants\' ancestry', 'moirai_core.v',
     "if (ended) for (i = 0; i < NT; i = i + 1) anc[i][xth] <= 1'b0;", "if (1'b0) for (i = 0; i < NT; i = i + 1) anc[i][xth] <= 1'b0;", 'core.sby', 'kin6'),
    ('kin: an end wakes a joining ancestor that still has another descendant (the bug of 25 December)', 'moirai_core.v',
     "jwake[a] = isjoin[a] & anc[xth][a] & ~other;", "jwake[a] = isjoin[a] & anc[xth][a];", 'core.sby', 'kin6'),
    ('kin: the last end does not wake the joining ancestor', 'moirai_core.v',
     "S_JOIN: if (ended & jwake[i]) begin st[i] <= S_READY; tm[i] <= xt; end", "S_JOIN: if (1'b0) begin st[i] <= S_READY; tm[i] <= xt; end", 'core.sby', 'kin6'),
    ('kin: a woken joiner resumes at the present cycle, not at the time of the end', 'moirai_core.v',
     "S_JOIN: if (ended & jwake[i]) begin st[i] <= S_READY; tm[i] <= xt; end", "S_JOIN: if (ended & jwake[i]) begin st[i] <= S_READY; tm[i] <= now; end", 'core.sby', 'kin6'),
    ('kin: a thread that forks and joins in one instruction goes on at once', 'moirai_core.v',
     "wire childless = (desc == {NT{1'b0}} & ~(do_spin & any_free)) | (op == O_CUT & ~ir[16]);", "wire childless = (desc == {NT{1'b0}}) | (op == O_CUT & ~ir[16]);", 'core.sby', 'kin6'),
    ('kin: a thread that cuts and joins in one instruction waits for the threads it has just cut', 'moirai_core.v',
     "wire childless = (desc == {NT{1'b0}} & ~(do_spin & any_free)) | (op == O_CUT & ~ir[16]);", "wire childless = (desc == {NT{1'b0}} & ~(do_spin & any_free));", 'core.sby', 'kin6'),
    ('kin: an end that also cuts the last other descendant leaves the joiner waiting', 'moirai_core.v',
     "if (k[TW-1:0] != xth && st[k] != S_FREE && !victims[k] && anc[k][a]) other = 1'b1;", "if (k[TW-1:0] != xth && st[k] != S_FREE && anc[k][a]) other = 1'b1;", 'core.sby', 'kin6'),
    # ---- where a wait resumes (wait)
    ('wait: of several edges in the history the latest is taken', 'moirai_core.v',
     "A_POS: if (k[4:0] < lag  &&  hc && !hpv) begin", "A_POS: if (k[4:0] < lag  &&  hc && !hpv && !hfound) begin", 'core.sby', 'wait'),
    ('wait: a wait for a level does not look at its own instant', 'moirai_core.v',
     "A_HI:  if (k[4:0] <= lag &&  hc)", "A_HI:  if (k[4:0] < lag &&  hc)", 'core.sby', 'wait'),
    ('wait: a wait for an edge counts one at its own instant', 'moirai_core.v',
     "A_NEG: if (k[4:0] < lag  && !hc &&  hpv)", "A_NEG: if (k[4:0] <= lag  && !hc &&  hpv)", 'core.sby', 'wait'),
    ('wait: a parked thread wakes on the other edge', 'moirai_core.v',
     "(wm[i] == A_NEG & ~hist[0][wp[i]] &  hist[1][wp[i]]) |", "(wm[i] == A_NEG & hist[0][wp[i]] & ~hist[1][wp[i]]) |", 'core.sby', 'wait'),
    ('wait: a parked thread is given the cycle after', 'moirai_core.v',
     "(wm[i] == A_LO  & ~hist[0][wp[i]])) begin\n            st[i] <= S_READY; tm[i] <= now;", "(wm[i] == A_LO  & ~hist[0][wp[i]])) begin\n            st[i] <= S_READY; tm[i] <= now + 16'd1;", 'core.sby', 'wait'),
    ('wait: a parked thread forgets the frame\'s pin remap', 'moirai_core.v',
     "wire [4:0]  wp_w  = fx ? (pop_wait ? {3'd0, ch} : wpin) : wp[xth];", "wire [4:0]  wp_w  = fx ? (pop_wait ? {3'd0, ch} : aa[4:0]) : wp[xth];", 'core.sby', 'wait'),
    # ---- the write-back: valid decides where a result goes, "takes effect" and "is put away" only whether
    ('write-back: an instruction that is tried again steps the data pointer', 'moirai_core.v',
     "wire [MW-1:0] mp_w = retry ? mp[xf] : mp[xf] + 1'b1;", "wire [MW-1:0] mp_w = mp[xf] + 1'b1;", 'core.sby', 'isa_rest'),
    ('write-back: an instruction that is tried again writes its register', 'moirai_core.v',
     "    we = we & fx;", "    we = we & xv;", 'core.sby', 'isa_rest'),
    ('write-back: a mark that is tried again is reported twice', 'moirai_core.v',
     "if (fx & is_sig) sig <= ir[3:0];", "if (xv & is_sig) sig <= ir[3:0];", 'core.sby', 'isa_rest'),
    ('write-back: a thread that runs on is put away as if it waited', 'moirai_core.v',
     "wire [2:0]  st_w  = save ? st_n : st[xth];", "wire [2:0]  st_w  = st_n;", 'core.sby', 'kin6'),
    ('write-back: a thread that is put away keeps its old program counter', 'moirai_core.v',
     "wire [8:0]  pc_w  = fx ? (pop_wait ? xpc : npc) : pc[xth];", "wire [8:0]  pc_w  = pc[xth];", 'core.sby', 'pipe'),
    ('write-back: a thread that is put away keeps its old time', 'moirai_core.v',
     "wire [15:0] tm_w  = fx ? (pop_wait ? xt : nt)   : tm[xth];", "wire [15:0] tm_w  = tm[xth];", 'core.sby', 'wait'),
    ('write-back: an instruction that is tried again moves its thread on', 'moirai_core.v',
     "wire [8:0]  pc_w  = fx ? (pop_wait ? xpc : npc) : pc[xth];", "wire [8:0]  pc_w  = xv ? (pop_wait ? xpc : pcp1) : pc[xth];", 'core.sby', 'pipe'),
    # ---- the saved state of a thread that runs on (store_props.vh)
    ('store: a thread put away is given another time than the old rule gives', 'moirai_core.v',
     "wire [15:0] tm_w  = fx ? (pop_wait ? xt : nt)   : tm[xth];", "wire [15:0] tm_w  = fx ? (pop_wait ? xt : nt + 16'd1)   : tm[xth];", 'core.sby', 'store14'),
    ('store: the flag is saved while the thread runs on and not when it is put away', 'moirai_core.v',
     "wire        tf_w  = fx ? nfl : tf[xth];", "wire        tf_w  = (fx & runs) ? nfl : tf[xth];", 'core.sby', 'store14'),
    ('store: the pick may take the thread that is in X', 'moirai_core.v',
     "rdy[k] = (st[k] == S_READY) & ~(xv & xth == k[TW-1:0]) & ~(dv & dth == k[TW-1:0]);", "rdy[k] = (st[k] == S_READY) & ~(dv & dth == k[TW-1:0]);", 'core.sby', 'store14'),
    ('store: a thread that runs on is fetched as if it were new', 'moirai_core.v',
     "if (wrong)       begin dth <= xth;  dpc <= npc;      dnew <= 1'b0; end", "if (wrong)       begin dth <= xth;  dpc <= npc;      dnew <= 1'b1; end", 'core.sby', 'store14'),
    # ---- found by tools/mutate.py on 28 December: lockstep missed it in 1,500 programs
    ('order: a thread runs on to the present instant, where another may be due', 'moirai_core.v',
     "is_w & hfound & (hk != 4'd0);", "is_w & hfound & (hk == 4'd0);", 'core.sby', 'order16'),
    ('pipe: a kill from the host leaves the word in D valid', 'moirai_core.v',
     "xv <= 1'b0; dv <= 1'b0;\n        for (i = 0; i < NT; i = i + 1) st[i] <= S_FREE;", "xv <= 1'b0; dv <= 1'b1;\n        for (i = 0; i < NT; i = i + 1) st[i] <= S_FREE;", 'core.sby', 'pipe'),
]


def run(sbyf, task, srcdir, work):
    t = open(os.path.join(here, sbyf)).read().replace('../src/', srcdir.rstrip('/') + '/')
    t = re.sub(r'^(\w+\.vh)$', lambda m: os.path.join(here, m.group(1)), t, flags=re.M)
    p = os.path.join(work, sbyf)
    open(p, 'w').write(t)
    r = subprocess.run(['sby', '-f', p, task], cwd=work, capture_output=True, text=True)
    m = re.findall(r'DONE \((\w+)', r.stdout)
    return m[-1] if m else 'ERROR'


def plant(fault):
    name, f, a, b, sbyf, task = fault
    work = tempfile.mkdtemp(prefix='planted_')
    try:
        d = os.path.join(work, 'src'); shutil.copytree(src, d)
        t = open(os.path.join(d, f)).read()
        if t.count(a) != 1: return False, f'STALE   {name}: the text to change occurs {t.count(a)} times in {f}'
        open(os.path.join(d, f), 'w').write(t.replace(a, b))
        res = run(sbyf, task, d, work)
        ok = res in ('FAIL', 'UNKNOWN')          # a counterexample from reset, or the induction no longer holds
        return ok, f"{'caught ' if ok else 'MISSED '} {name}  ({sbyf[:-4]} {task}: {'no proof' if res == 'UNKNOWN' else res})"
    finally:
        shutil.rmtree(work, ignore_errors=True)


def main():
    from concurrent.futures import ThreadPoolExecutor
    want = sys.argv[1:]
    todo = [x for x in FAULTS if not want or any(w in x[0] for w in want)]
    missed = 0
    with ThreadPoolExecutor(max_workers=os.cpu_count() or 2) as pool:      # each fault is its own solver process
        for ok, line in pool.map(plant, todo):
            missed += not ok
            print(line, flush=True)
    print(f'{missed} not caught' if missed else f'every planted fault was caught ({len(todo)})')
    return 1 if missed else 0


if __name__ == '__main__':
    sys.exit(main())
