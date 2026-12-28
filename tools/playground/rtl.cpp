// SPDX-License-Identifier: Apache-2.0
// The chip's RTL for the playground: the Verilator model of sim/sys_top.v (the kernel with its two
// memories, as the lockstep test runs it) behind a few plain functions, compiled to WebAssembly by
// tools/playground/build.py.  The host FIFOs and the two input flip-flops of src/project.v, which sit
// outside that block, are modelled here.
#include "Vsys_top.h"
#include "Vsys_top___024root.h"
#include "verilated.h"
#include <cstdint>
#include <vector>
#include <deque>
#define CORE(x) r->sys_top__DOT__sys__DOT__core__DOT__##x

static Vsys_top* d;
static Vsys_top___024root* r;
static std::deque<uint8_t> fifo[4];
static std::deque<uint32_t> spawns;
static std::vector<uint32_t> ev;          // pairs: what, logical time (or cycle)
static uint32_t cyc, s1, s2, late_seen, late_cycle, maxlag_w, maxlag_any, lat_;
static int over;

extern "C" {

// Reset, with the settings the host would write before starting threads.
void pg_reset(uint32_t lat, uint32_t od) {
  if (d) delete d;
  d = new Vsys_top; r = d->rootp;
  for (auto& f : fifo) f.clear();
  spawns.clear(); ev.clear(); cyc = 0; s1 = s2 = 0x8000; late_seen = 0; late_cycle = 0; maxlag_w = maxlag_any = 0; lat_ = lat; over = -1;
  d->rst_n = 0; d->clk = 0; d->spawn_req = 0; d->pin_i = s2;
  d->h_reset = 0; d->h_arm = 0; d->h_freeze = 0; d->h_addr_set = 0; d->h_next = 0; d->h_ptr = 0;
  d->cfg_lat = lat; d->cfg_od = od; d->cfg_det = 1;        /* also record what threads saw in the host FIFOs */ d->cfg_mark = 0; d->cfg_wrap = 0;
  d->cfg_maska = 0; d->cfg_maskb = 0; d->cfg_split = 511; d->cfg_post = 0; d->tx_ne = 0; d->tx_data = 0;
  d->eval(); d->rst_n = 1;
}
void pg_word(uint32_t a, uint32_t w) { r->sys_top__DOT__imem__DOT__m[a & 511] = w; }
void pg_mem(uint32_t a, uint32_t w)  { r->sys_top__DOT__dmem__DOT__m[a & 511] = w; }
void pg_spawn(uint32_t pc, uint32_t frame) { spawns.push_back(pc | frame << 9); }
void pg_host(uint32_t ch, uint32_t byte) { fifo[ch & 3].push_back((uint8_t)byte); }

// One clock cycle.  pads: the sixteen pads as they are before this cycle's clock edge.
// Returns what the chip drives after the edge: pin_oe << 16 | pin_o.
uint32_t pg_step(uint32_t pads) {
  d->pin_i = s2 & 0xffff;
  d->h_freeze = (cyc == 0);                       // the memory is kept for data; nothing is traced here
  d->spawn_req = !spawns.empty();
  if (!spawns.empty()) { d->spawn_pc = spawns.front() & 511; d->spawn_frame = spawns.front() >> 9; }
  uint32_t ne = 0, td = 0;
  for (int i = 0; i < 4; i++) if (!fifo[i].empty()) { ne |= 1u << i; td |= (uint32_t)fifo[i].front() << (8 * i); }
  d->tx_ne = ne; d->tx_data = td; d->eval();
  uint32_t lag_now = 0;
  if (CORE(xv)) {
    uint32_t lag = (CORE(now) - CORE(xt)) & 0xffff, ir = CORE(ir), o = ir >> 28, t = cyc - lag;
    bool wr = o == 1 || o == 11 || o == 13 || (o == 14 && !(ir >> 5 & 1)) || (o == 0 && ((ir >> 5 & 3) != 3 || (ir >> 12 & 3) != 3));
    lag_now = lag;
    if (lag > maxlag_any) maxlag_any = lag;
    if (wr && lag > maxlag_w) maxlag_w = lag;
    if (CORE(fx)) {
      ev.push_back(8u << 28 | CORE(xth) << 17 | CORE(xpc) << 8 | (lag > 255 ? 255 : lag)); ev.push_back(t);
      if (CORE(rec_v)) { ev.push_back(1u << 28 | CORE(rec_kind) << 16 | CORE(rec_data)); ev.push_back(t); }
      if (o == 15 && (ir >> 14 & 15) == 1) { ev.push_back(3u << 28 | (ir & 15)); ev.push_back(t); }
    }
  }
  if (d->spawn_ack) { ev.push_back(2u << 28 | spawns.front()); ev.push_back(cyc); }
  bool ack = d->spawn_ack; uint32_t pp = d->tx_pop;
  d->clk = 1; d->eval();
  if (ack) spawns.pop_front();
  for (int i = 0; i < 4; i++) if (pp >> i & 1) fifo[i].pop_front();
  if (d->ev_late) {
    if (!late_seen) { late_cycle = cyc; over = (int)(cyc - lag_now + lat_); }   // the chip and the model are compared up to here
    late_seen = 1; ev.push_back(5u << 28); ev.push_back(cyc);
  }
  d->clk = 0; d->eval();
  s2 = s1; s1 = pads & 0xffff;                    // the two flip-flops every input passes
  cyc++;
  return (uint32_t)d->pin_oe << 16 | d->pin_o;
}
uint32_t pg_late() { return late_seen ? late_cycle + 1 : 0; }      // 0: never; else the cycle + 1
int pg_over() { return over; }
uint32_t pg_lag(uint32_t which) { return which ? maxlag_any : maxlag_w; }
uint32_t pg_nev() { return ev.size() / 2; }
uint32_t pg_ev(uint32_t i, uint32_t k) { return ev[2 * i + k]; }
uint32_t pg_data(uint32_t a) { return r->sys_top__DOT__dmem__DOT__m[a & 511]; }

}
