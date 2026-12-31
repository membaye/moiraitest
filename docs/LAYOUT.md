# Layout: what the flow has told us so far

Nothing here is a result on silicon. The layout that is submitted is the
14-thread build: it passes the layout flow, the Tiny Tapeout precheck and the
gate-level tests in CI, and runs at 111.3 MHz at the typical corner, 69.3 MHz
at the slow one and 166.2 MHz at the fast one (30 December, the first section
below). One layout is one draw, and this one was chosen among eleven: of its own
ten neighbours eight finished, all of them above 60 MHz at the slow corner (61.3
to 68.7 with 14 threads), and two did not finish in the time a job has.
This page records what each layout run measured, what was changed because of
it, and how to run the next experiment. The newest runs are first.

![Floorplan, to scale](img/floorplan.svg)

## Runs 112 to 166, 28 December: what a layout's speed is made of, and 65 MHz at the slow corner

**The chip as revised after a review (29 and 30 December).** Four changes were built and verified: the host port clamps the latency to 1..16, the dedicated outputs and the interrupt leave from flip-flops, a frame can have a latency of its own (`lat`), and a thread far behind no longer waits for a time already past. All four together (branch `rev2`) and the first two alone (branch `rev2a`) were each laid out with the settings of the layout on `main` and with ten neighbours. Clock at the slow corner, MHz:

| | base | `m75` | `m97` | `hold10` | `hold20` | `rc25` | `rc45` | `d56` | `d60` | `t13` | `t12` |
|---|---|---|---|---|---|---|---|---|---|---|---|
| the chip on `main` (28 December) | 65.3 | 65.3 | 70.2 | 70.9 | 72.6 | not finished | 70.9 | 58.5 | not routed | not finished | not finished |
| all four changes (`rev2`) | 54.8 | 62.9 | 57.4 | not finished | 53.6 | not finished | not finished | not finished | not finished | 66.7 | 68.9 |
| the first two (`rev2a`) | 63.3 (the job ran out of its six hours after the layout was written) | 60.0 (one endpoint short) | not finished | 71.3 | not finished | **69.3** | 68.7 | not finished | 66.7 | 69.4 | 71.0 |

("Not finished": still in timing repair or routing when the 330 minutes of a job ran out.) With all four changes the layout loses about 10 MHz and half the runs do not finish; with the first two it is where it was. Neither of the other two changes lies on the path that fails (instruction register to the threads' program counters), so the cost is not understood, and they stay on `rev2` until each has had a layout of its own. For `rev2a` the base is now `rc25` (wire capacitance assumed 25 % above the PDK's, not 35 %): 111.3 / 69.3 / 166.2 MHz, +2.162 ns at the slow corner, hold +0.156 ns at the fast one, 38,572 cells, 597,758 um2, in 3 h 40 min. It is the best of the ten that also keeps 0.15 ns of hold at the fast corner (`hold10` is 2 MHz faster with +0.092). That is a choice among draws, and is said as one.

**The layout that is submitted (30 December)** is that one, run again as the base on its own commit: 111.3 / 69.3 / 166.2 MHz to the digit, 38,572 cells, 597,758 um2 (58.1 % of the area outside the memories), 3,649 hold buffers, no routing violations, precheck passed, all 33 tests passed on its netlist; the power grid as described below (nothing unconnected, the same 34 boxes over the macro's blockage). Its neighbours:

| variant | clock MHz typ / slow / fast | slack at the slow corner | hold at the fast corner | cells, um2 |
|---|---|---|---|---|
| base | 111.3 / 69.3 / 166.2 | +2.162 | +0.156 | 38,572, 597,758 |
| `m75` (7 and 5 ns asked of repair, not 8 and 6) | 98.5 / 61.3 / 149.1 | +0.283 | +0.164 | 37,896, 582,718 |
| `m97` (9 and 7 ns) | not finished, twice: still in timing repair after 330 minutes the first time, in detailed routing the second | | | |
| `hold10` (hold repair aiming at 0.10 and 0.05 ns) | 109.0 / 68.0 / 166.7 | +1.903 | +0.086 | 37,356, 578,015 |
| `hold20` (0.20 and 0.15 ns) | 105.6 / 65.1 / 160.7 | +1.229 | +0.214 | 39,024, 605,338 |
| `rc35` (wire capacitance assumed 35 % above the PDK's: the base until now) | 101.1 / 63.3 / 150.2 (the second time; the first did not finish) | +0.793 | +0.146 | 38,892, 605,786 |
| `rc45` (45 %) | 110.9 / 68.7 / 167.1 | +2.051 | +0.158 | 38,711, 600,966 |
| `d56` (placement density 56, not 58) | 103.8 / 65.0 / 154.1 | +1.216 | +0.143 | 38,611, 596,323 |
| `d60` (density 60) | 101.5 / 62.7 / 154.6 | +0.649 | +0.081 | 38,599, 596,600 |
| `t13` (13 threads) | 102.6 / 63.6 / 155.6 | +0.887 | +0.150 | 38,092, 586,824 |
| `t12` (12 threads) | 102.6 / 64.5 / 153.2 | +1.092 | +0.162 | 37,982, 583,252 |

Nine of ten finished and every one of the nine meets 60 MHz at the slow corner; the base is the best of them. (Fewer threads did not help this time: the two smaller builds are slower than the base, which says how much of a layout is drawn.)

**The same sweep, run twice.** The ten neighbours were laid out once on the commit before and once on this one, which differ in no source of the layout. The eight that finished both times came out the same to the last digit of every number in the table: for given sources and settings the flow is repeatable, and "one layout is one draw" is about settings, not chance. What does vary is how long a job takes. The base took 3 h 40 min on one machine and 5 h 10 min on another, and one of them reached the same point of timing repair in 1 h 08 min where the other needed 2 h 04 min; `rc35` ran out of its six hours the first time and finished in 4 h 35 min the second. So a job that stops at the six-hour limit has shown that the layout is slow to make, not that it cannot be made.

**The other two changes, each alone, on this base** (branches `rev2a-b` and `rev2a-dq`, 30 December): the timed wait compared with the whole lag, and a frame's latency decided a stage early and carried down the pipeline in a register so that it adds nothing to stage X. Neither layout finished in the six hours a job has (the base takes 3 h 40 min to 5 h 10 min, by the machine): one was still in detailed routing, the other had not reported timing. Both stay out, and the README lists what they would have cured as limits. After the sweep above had shown how much the time of a job depends on the machine it lands on, both were started again (30 December). Neither finished the second time either: the latency in the pipeline (`rev2a-dq`) was routed and in antenna repair, with 30 routing violations left, when its six hours ended, 40,544 cells against the base's 38,572; the timed wait (`rev2a-b`) spent 3 h 9 min in timing repair after global routing and had just begun detailed routing. So neither has a routed timing figure, and what can be said is that each makes the layout too slow to build here, twice, not that it cannot be built.

**The power grid of the finished layout** (29 December; the layout on `main`). The flow's own check of the power grid runs before the step that extends the stripes over the two memories, so it reports the memories as unconnected and its result is set aside (`ERROR_ON_PDN_VIOLATIONS` 0, `RUN_IRDROP_REPORT` false). The `gds` workflow now asks OpenROAD the same question of the finished layout (`flow/power_grid.tcl`, step "Power grid"):

- **Ground (VGND): every shape is connected.**
- **Supply (VPWR): no shape is unconnected**, but the check does not pass: it calls 34 boxes "shorts", 17 on each memory, all on Metal4. `flow/power_grid.py` places each box in the macro's LEF: every one is where a stripe crosses the 6.6 um between the macro's `VDD!` pin and its `VDDARRAY!` pin in one supply column, and the LEF has a blockage there, which is all the check can see.
- What is under that blockage the layout of the macro itself says (`flow/macro_peek.py`, the `peek` workflow, KLayout on the PDK's GDS): **in all 32 columns that have a `VDD!` pin below and a `VDDARRAY!` pin above, the macro has neither Metal4 nor a via down from Metal4 in the gap.** A stripe that crosses it joins the two pins, which are both meant to be on VPWR (`PDN_MACRO_CONNECTIONS`), and touches nothing else.

So every power shape is connected and the 34 complaints are the stripes doing what they are for.

**Voltage drop** (31 December, `flow/irdrop.tcl`, a step of the layout job). OpenROAD will not compute a drop on a net whose check fails, and the flow's own report is off for that reason. An instance that is not placed is not looked at, so the script marks the two memories as not placed, in its copy in memory only; their blockages go with them, and their pins and the 0.2 mW they use. With that the check passes on both nets and the drop is computed, for the current the timing analysis estimates at the typical corner (21.1 mW without the memories, spread over the cells that use it; an average, not a peak):

| | supply (VPWR), worst / average | ground (VGND), worst / average |
|---|---|---|
| as the layout has it: every Metal4 stripe is a pin of the macro along its whole length | 0.27 mV / 0.05 mV | 0.35 mV / 0.05 mV |
| the harder case: the supply reaches each stripe only at its two ends | 2.5 mV / 0.9 mV | 2.7 mV / 1.0 mV |

So between the stripes and any cell there is at most 0.03 % of the 1.2 V, and 0.22 % if the current had to travel the length of the stripes. What is above the stripes is Tiny Tapeout's grid and its power switch, which this layout does not contain, and the memories' own grid is inside the macro.

**Power**, as the flow's timing analysis estimates it for the routed layout at 60 MHz (it is given no record of what the chip does, so it assumes its default activity on every input): 21.3 mW at the typical corner, 16.9 mW at the slow one, 26.4 mW at the fast one. At the typical corner 13.5 mW of that is inside the 4,125 flip-flops, which are clocked in every cycle whether their thread runs or not, 7.1 mW is the clock tree, 0.5 mW the logic between the flip-flops and 0.2 mW the two memories. At 1.2 V that is 18 mA. The stripe script is another entrant's (`odb_stripes.py`, credited in its header).

**The neighbours of the evening's layout** (`92598fd`: 106.1 / 65.3 / 153.3 MHz, the layout on `main` on 29 December; sweep of 28 December, 22:30 UTC). Its own run on `main` reproduced it to the cell: 39,865 cells, 599,458 um2, precheck and all 30 gate-level tests passed.

| variant | clock MHz typ / slow / fast | slack at the slow corner | hold at the fast corner | cells, um2 |
|---|---|---|---|---|
| `m75` (7 and 5 ns asked of repair, not 8 and 6) | 106.4 / 65.3 / 155.0 | +1.295 | +0.156 | 39,372, 590,206 |
| `m97` (9 and 7 ns) | 111.4 / 70.2 / 154.8 | +2.356 | +0.146 | 40,305, 610,010 |
| `hold10` (hold repair aiming at 0.10 and 0.05 ns) | 111.2 / 70.9 / 156.0 | +2.500 | +0.093 | 38,410, 575,829 |
| `hold20` (0.20 and 0.15 ns) | 113.9 / 72.6 / 157.7 | +2.828 | +0.177 | 40,266, 606,191 |
| `rc45` (wire capacitance assumed 45 % above the PDK's) | 110.0 / 70.9 / 163.3 | +2.503 | +0.125 | 40,071, 603,571 |
| `d56` (placement density 56, not 58) | 93.1 / 58.5 / 136.0 | 4 endpoints short by 0.503 ns | +0.110 | 40,268, 610,223 |
| `d60` (density 60) | not routed: 1,583 violations after the tenth pass of detailed routing, stopped by the watchdog | | | |
| `rc25`, `t13`, `t12` | not finished: all three were still in timing repair or routing when the job's 330 minutes ran out | | | |

Five of ten came out at or above the layout that was kept, one of them (`hold20`) 7 MHz above it at the slow corner with more hold margin as well. One misses 60 MHz at the slow corner, one does not route and three did not finish in the time a job has. So the settings are not the middle of a plateau: a little less placement density loses the slow corner and a little more loses the routing. What is on `main` is a layout that was measured, not a recipe that can be relied on to give it again after a change to the RTL; the next change gets its own layout and its own neighbours, and the time limit is part of the result.

**The neighbours of the morning's layout.** The section below ends on six
layouts between 61.0 and 62.2 MHz at the slow corner and calls the margin
small and its sign safe. The sweep of that layout's neighbours, which ran
after it was checked in, says the sign was not safe:

| variant (the kernel and settings of `fece1b4`: area recipe, 6 / 4 asked) | clock MHz typ / slow / fast | slack at the slow corner | hold at the fast corner | cells, um2 |
|---|---|---|---|---|
| `d56`, `d60` (placement density 56, 60) | 91.6 / 58.0 / 139.7 and 98.1 / 62.8 / 148.9 | 1 endpoint short by 0.63 ns; +0.685 | +0.092, +0.088 | 35,896, 546,457 and 35,999, 546,713 |
| `rc25`, `rc45` (assumed wire capacitance) | 95.6 / 59.7 / 146.6 and 97.7 / 60.5 / 147.5 | 5 short, 0.16; +0.074 | +0.101, +0.097 | 35,744, 541,861 and 35,998, 546,706 |
| `hold05`, `hold15` | 97.6 / 62.4 / 148.1 and 97.0 / 62.1 / 146.0 | +0.571, +0.502 | +0.028, +0.149 | 33,752, 511,102 and 36,936, 562,919 |
| `t13`, `t12` | 95.8 / 61.6 / 138.8 and 99.7 / 62.4 / 153.4 | +0.364, +0.568 | +0.101, +0.068 | as before: the flow repeats |
| `t16` | 95.6 / 59.8 / 146.5 | 1 short, 0.13 | +0.072 | 38,526, 577,244 |

Three of nine miss 60 MHz at the slow corner, by 0.13 to 0.63 ns. All nine
had reached between +2.6 and +3.7 ns in the estimate that timing repair
works from; what differs is how much of that the extracted
wires took back. Over the layouts of this day for which both numbers are on
record the loss runs from 2.1 to 5.0 ns, about 3.5 on average. **So a
layout's slack at the slow corner is what repair was asked for and reached,
less a draw from a distribution about a nanosecond wide**, and a layout asked
for 6 / 4 lands around zero. The way to a margin is to have repair reach
more, which at 14 threads it could not do with the logic as synthesis left
it (`m6t14`, below: five hours for +0.01 ns).

**The kernel's write-back, rebuilt.** The slowest path of `t14` (below) ran
through one signal with 384 loads, "this instruction takes effect". Two
things about that signal are in the RTL's power. Only a FIFO instruction, a
branch or a misc instruction can fail to take effect, so for every other
kind the register that says "stage X is valid" will do; and where the late
signal is needed, it can choose between a new value and the old one, once
per bit, instead of enabling flip-flops, one per bit and per thread. With
that the heaviest late nets of the kernel are gone: which thread and which
register take a result is decided by registers, and the two late decisions
(does it take effect, is the thread put away) each choose a value. The
rebuilt kernel is the same machine, register for register and in every
cycle, and that is proved, not tested
([VERIFICATION.md](VERIFICATION.md), `formal/same.sh`).

On its own it made the layout worse:

| the rebuilt kernel, area recipe | result | clock MHz typ / slow / fast | slow corner | cells, um2 |
|---|---|---|---|---|
| 6 / 4 (`3143aa4`) | passed, and the precheck | 88.1 / 55.1 / 134.8 | 170 endpoints short, 1.55 ns | 35,720, 542,692 |
| 6 / 4, `hold15` | passed | 90.0 / 56.6 / 134.1 | 48 short, 1.06 | 36,881, 561,758 |
| 8 / 6, 10 / 8 | stopped at five and a half hours | | | |
| 16 threads, with and without a limit on switching time | stopped in detailed routing | | | |

The fanout had moved, not gone. The bit that says stage X is valid now has
327 loads, and the slowest path starts there: 19 cells, 11 of them buffers.

**Synthesis for depth.** The area recipe (`AREA 0`) shares logic wherever a
path is not the longest it knows of, and it knows nothing of fanout. Mapped
here with the same recipe, the kernel has about 45 levels of logic in front
of a thread's time and of the fetch address, ripple chains among them (the
16-bit subtraction of a thread's time from now, bit after bit). LibreLane's
speed recipe (`DELAY 4`) leaves 30, for a tenth more logic. That recipe had
been tried in runs 68 to 71 and found slower; it was tried again:

| variant (rebuilt kernel, 14 threads unless said) | result |
|---|---|
| `d4`: `DELAY 4`, 6 / 4 | met both of its repair targets in 26 minutes (+5.72 and +3.94 ns, 21 endpoints and 1 short), then failed: one hold buffer with no legal place |
| `d4h15`, `d4hp`, `d4d56`, `d4d60` | the same failure, after the clock tree or after global routing. The recipe buffers in synthesis, 11,000 buffers, and its netlist is 557,000 um2 before placement; the placer raised the density to 60 by itself |
| `d4t16`, and `d4`, `d4h15`, `d4m53` on the branch `fresh` | global placement failed inside the tool (`RSZ-2001`) |
| `d4m53`, `d4m42`: 5 / 3 and 4 / 2 asked | passed: 88.9 / 56.9 / 134.8 and 80.8 / 52.5 / 119.2 MHz |
| `d1`, `d3`: `DELAY 1`, `DELAY 3` | stopped in detailed routing |

So the restructuring was kept and the recipe's own buffering and sizing left
out (`src/synth_d4n.abc`, written for runs 68 to 71), since the flow does both
again once it knows where things are:

| variant (rebuilt kernel, `synth_d4n`) | asked for | clock MHz typ / slow / fast | slack at the slow corner | hold at the fast corner | cells, um2 |
|---|---|---|---|---|---|
| `d4n` | 6 / 4 | 97.3 / 60.4 / 147.3 | +0.030 | +0.096 | 37,462, 560,069 |
| `d4nh15` | 6 / 4, hold repair to 0.15 and 0.1 ns | 98.8 / 61.0 / 150.1 | +0.219 | +0.158 | 38,980, 584,850 |
| `d2n`: two rounds of restructuring instead of five | 6 / 4 | 99.4 / 61.9 / 151.8 | +0.445 | +0.043 | 36,690, 553,871 |
| `d4a`: a last mapping for area | 6 / 4 | 87.0 / 55.6 / 133.3 | 20 endpoints short, 1.39 | +0.099 | 34,217, 528,077 |
| `d4nm5` | 7 / 5 | 103.6 / 66.1 / 154.4 | +1.482 | +0.093 | 37,764, 564,371 |
| `d4nm6` | 8 / 6 | 111.2 / 70.9 / 156.0 | +2.500 | +0.093 | 38,410, 575,829 |
| `d4nm7` | 9 / 7 | 102.3 / 63.5 / 154.0 | +0.849 | +0.094 | 38,785, 587,069 |
| `d4nm8` | 10 / 8 | stopped at five and a half hours, in detailed routing; repair had reached +4.9 ns with 1,676 endpoints short | | | |
| `d2nm6`: two rounds | 8 / 6 | 104.6 / 64.8 / 157.3 | +1.158 | +0.089 | 37,392, 565,784 |
| **`d4nm6h15`: the build that is submitted** | 8 / 6, hold repair to 0.15 and 0.1 ns | **106.1 / 65.3 / 153.3** | **+1.288** | **+0.142** | 39,865, 599,458 |
| `d4nm6t16`: 16 threads | 8 / 6 | failed after the clock tree: no legal place for the cells | | | |

With 6 / 4 asked this lands where the area recipe did. The difference is
that repair now reaches what it is asked for (+3.9 to +4.0 ns after global
routing, one endpoint short or none, against +2.9 with 250 short), so it can
be asked for more: with 7 / 5 to 9 / 7 it reaches +4.2 to +5.1, and five
layouts of five came out 0.8 to 2.5 ns above the slow corner's check, 1.5 on
average. Asking for 9 / 7 is past the best: repair was short of it on 1,149
endpoints, and 10 / 8 did not finish. The layout that is submitted is in the middle of the five and has
the widest hold margin, by choice: its neighbour `d4nm6` is faster in its one
draw, and the 0.05 ns of hold slack between them is not a draw.

**What the rebuilt kernel is for.** The same recipes on the kernel as it
was (`12c03b7`, hold repair to 0.15 and 0.1 ns):

| variant (the kernel as it was) | asked for | result |
|---|---|---|
| `d4n` | 6 / 4 | repair reached +0.75 ns with 1,536 endpoints short; detailed routing stopped with 2,093 violations after ten passes |
| `d4nm6`, `d4nm6h10` | 8 / 6 | repair reached +0.3 and +0.4 ns with about 2,000 endpoints short; detailed routing stopped with 1,657 and 1,670 violations |
| `d4nm8` | 10 / 8 | repair reached +0.5 ns with 2,108 endpoints short; detailed routing stopped with 1,041 violations |
| `d2nm6`: two rounds | 8 / 6 | passed: 109.7 / 70.2 / 146.3 MHz, +2.353 ns at the slow corner, hold +0.078 at the fast one, 39,422 cells, 604,950 um2 |

One of five routed, and that one is as fast as the best above. With the
rebuilt kernel nine of ten did, all but the one asked for 10 / 8. So the old kernel can be laid out this
fast, with two rounds of restructuring and not with five; what the rebuilt
one buys is that the result does not hang on which.

**A step further that was not taken.** On the branch `fresh` a thread's
saved state is written after every instruction that takes effect, not only
when the thread is put away, which takes the cycle's latest decision out of
41 flip-flop inputs per thread. It is not the same machine register for
register (a thread that runs on has saved state the old kernel would not
have yet), so it rests on the proofs and on one more, that nobody reads
that state. Its layouts: 55.0 and 56.2 MHz at the slow corner with 6 / 4,
61.6 with 8 / 6, and with the area recipe one at 56.6 and one that did not
route. It stays on its branch.

## Runs 80 to 111, 28 December: fourteen threads, and 60 MHz at the slow corner

(The state of the morning. Its settings and its conclusion about the margin
were replaced the same evening: the section above.)

**Sixteen threads do not get there by asking.** The margins of `m4` (6 ns
after the clock tree, 4 ns after global routing) were the right amount to ask
for. More gives one MHz or no layout at all, and less gives less:

| variant (16 threads) | asked for | result | clock MHz typ / slow / fast | slow corner | hold at the fast corner | cells, um2 |
|---|---|---|---|---|---|---|
| `m4`, laid out again as the checked-in build (`9508406`) | 6 / 4 ns | passed, and the precheck, and 27 protocol tests on its netlist | 82.9 / 52.7 / 124.6 | 152 endpoints short, the worst by 2.36 ns | +0.062 | 37,672, 570,573 |
| `m8` | 10 / 8 | passed | 84.4 / 53.6 / 128.7 | 34 short, 2.06 | +0.090 | 38,695, 595,504 |
| `m5`, `m6`, `p8g4` | 7 / 5, 8 / 6, 8 / 4 | stopped at five and a half hours: the first two still in repair, the third in detailed routing | | | | |
| `p6g2` | 6 / 2 | passed | 80.5 / 50.6 / 124.4 | 265 short, 3.16 | +0.059 | 37,659, 570,201 |
| `d60` | 6 / 4, density 60 | passed | 75.3 / 47.7 / 115.4 | 81 short, 4.35 | +0.078 | 37,726, 569,284 |
| `hold05` | 6 / 4, hold repair to 0.05 ns | passed | 79.5 / 50.2 / 122.1 | 21 short, 3.34 | +0.047 | 35,911, 541,326 |
| `t16tr10`, `t16tr07` | 6 / 4, and no output may take longer than 1.0 or 0.75 ns to switch | passed | 88.8 / 56.3 / 135.6 and 89.2 / 56.8 / 136.4 | 6 and 3 short, 1.15 and 1.02 | +0.073, +0.077 | 37,940, 572,276 and 38,223, 575,803 |

The last row is the one new thing in it. `MAX_TRANSITION_CONSTRAINT` had never
been set, so the only limit on how slowly an output switches was the
library's own, 2.5 ns. With a limit of 1 ns the repair steps size the slowest
drivers before timing repair starts, and the 16-thread build gains 4 MHz at
the slow corner. It still misses 60.

**Fourteen threads make it.** Two threads fewer are 156 flip-flops fewer
and, more to the point, two fewer of everything the slowest paths fan out to:

| variant (14 threads) | what differs | result | clock MHz typ / slow / fast | slack at the slow corner | hold at the fast corner | cells, um2 |
|---|---|---|---|---|---|---|
| `m6t14` | asked 8 / 6 ns | passed, in 5 h | 96.7 / 60.3 / 148.1 | +0.014 ns | +0.099 | 36,114, 558,636 |
| `t14` | asked 6 / 4 | passed, in 2 h | 97.4 / 61.4 / 150.8 | +0.303 | +0.085 | 35,359, 541,932 |
| `tns20` | 8 / 6, repair after routing works on the worst fifth of the endpoints | passed | 98.0 / 61.6 / 150.8 | +0.370 | +0.088 | 35,842, 552,425 |
| `tr10m4` | 6 / 4, outputs switch within 1.0 ns | passed | 94.7 / 59.2 / 145.3 | 6 endpoints short, 0.29 | +0.091 | 35,533, 544,166 |
| the host port of 28 December (`d305f6b`) | 6 / 4, the RTL that follows | passed, and the precheck | 96.2 / 61.0 / 147.5 | +0.206 | +0.091 | 35,789, 544,530 |
| **the build that was checked in that morning** (`039b739`, again as `fece1b4`) | 6 / 4, the RTL of that morning | **passed: flow, precheck, 30 protocol tests on its netlist** | **100.0 / 62.2 / 150.1** | **+0.527** | +0.079 | 35,687, 543,298 |
| `sbuf`, `ssize` | the same with buffering, or sizing, done in synthesis | passed | 98.2 / 61.3 / 149.3 and 100.0 / 62.2 / 150.1 | +0.285, +0.527 | +0.091, +0.079 | 538,795 and 543,298 um2 |
| `hold15` | hold repair to 0.15 ns after the clock tree and 0.10 after routing | passed | 97.0 / 62.1 / 146.0 | +0.502 | **+0.149** | 36,936, 562,919 |
| `cu15` | clock uncertainty 0.15 ns instead of 0.1 | passed | 89.6 / 57.2 / 135.1 | 1 endpoint short, 0.89 | +0.068 | 37,048, 563,544 |
| `cu20` | clock uncertainty 0.2 ns | passed | 95.2 / 61.4 / 142.3 | +0.300 | +0.070 | 37,637, 573,858 |
| `t13`, `t12` | 13 and 12 threads | passed | 95.8 / 61.6 / 138.8 and 99.7 / 62.4 / 153.4 | +0.364, +0.568 | +0.101, +0.068 | 34,951, 533,241 and 33,545, 516,200 |
| `gaintr10` | buffers put in before placement, outputs within 1.0 ns | failed: 600,599 um2 of cells after the clock tree, and no legal place for them | | | | |
| `gain`, `sbufgain` | buffers put in before placement, without that limit; the second with buffering in synthesis as well | still in timing repair after four hours when this was written | | | | |
| `tr15`, `tr10`, `tr07`, `tr10grd`, `tr10fo6`, `tr10g2`; `m8t14` | 8 / 6 with a limit on switching time of 1.5, 1.0 or 0.75 ns; 10 / 8 without one | stopped at five and a half hours, still in timing repair | | | | |

Six layouts of the 14-thread build with 6 / 4 asked for and nothing else
changed that bears on setup (`t14`, the two versions of the host port, `sbuf`,
`ssize`, `hold15`) came out between 61.0 and 62.2 MHz at the slow corner, and
the 13- and 12-thread builds at 61.6 and 62.4. That spread, about a third of a
nanosecond, is as large as the margin itself. So `src/config.json` asked for 6
/ 4 that morning, the RTL's default became 14 threads (`MOIRAI_NT`; 16 is
still a build option), and the layout checked in was the row in bold. Asking
for 8 / 6 bought nothing with that synthesis and cost three hours, most of
them in repair after global routing; with a limit on switching time as well
it did not finish.

Hold has more room than setup needs to pay for. `hold15` raises the hold
slack at the fast corner from +0.08 to +0.15 ns (on top of the 0.1 ns of
clock uncertainty the check already holds back) with 1,288 more hold buffers,
20,000 um2, and no loss at the slow corner. Raising the uncertainty instead
counts against setup as well. `cu15` and `cu20` hold back 0.22 and 0.27 ns
in all, against 0.25 for `hold15`: the first lost 5 MHz at the slow corner
and the second cost 30,000 um2.

**Where the time goes now: buffers in a row.** The slowest path of `t14` at
the slow corner runs from the instruction register to a thread's program
counter: 21 cells, 15.3 ns in cells, 0.5 ns in wire. Ten of the 21 are
buffers, and they take 8.0 of the 15.3 ns:

```
dfrbpq_1/Q:11:1.52  inv_1:8:1.33  nor2_1:5:1.07  nand2_1:3:0.64  nor2_1:2:0.47  a22oi_1:1:0.19  and2_1:4:0.27
nand2_1:9:0.95      buf_1:8:1.01  buf_1:10:1.18  buf_1:8:0.92    buf_1:5:0.57   buf_1:7:0.74    buf_1:7:0.88
buf_1:8:0.76        buf_1:8:0.50  buf_1:6:0.64   nor2_1:3:0.38   buf_1:8:0.79   a22oi_1:1:0.36  o21ai_1:1:0.14
```
(cell : fanout : ns)

The `nand2` at the start of the second line is one signal of the kernel:
this instruction takes effect (it is not one that has to be tried again
because the trace or the data memory was busy). In the RTL it gates almost
every register the instruction can write, and after synthesis it has 384
loads. The library allows an output 8. The repair step that mends fanout does
it by hanging a buffer on the net, moving loads to it, and doing the same
again on the buffer: nine deep here, where a tree over 384 loads would be
three. A second signal of the same kind has 126 loads, and each thread's
"save your state" about 55. The flow's own alternatives were tried and do not
help: buffering in synthesis (`sbuf`) changes nothing, since that step runs
before anything is placed, and buffering before placement (`gaintr10`) grows
the design past what can be placed. What remains is to give those signals
fewer loads in the RTL, which is a change to the kernel: the section above.

That morning's layout has a different slowest path, from a thread's
state to a thread's time through the test "is anyone else ready" (22 cells,
3 of them buffers, 15.4 ns): three cells of the smallest size, driving 5, 5
and 8 loads, take 7.7 ns of it. Timing repair works from estimated wires and
stops when its estimate reaches what it was asked for; here it had reached
+2.9 ns, and extraction took 2.3 of them back. Which path is left the slowest
differs from layout to layout. That it lands a few tenths above zero when
6 / 4 is asked for does not.

## Runs 68 to 79, 28 December: where the time goes, and asking repair for more than the check needs

**The second version of the RTL, settings unchanged.** A register delay can now
follow a line (`sync`), and two pins report a differential pair at rest
(docs/USB.md). Laid out with the settings of 27 December (commit `fef9f59`):

| | |
|---|---|
| Result | passed: no routing violations, LVS, antenna; the precheck; 26 protocol tests on the flow's netlist, the full-speed USB device among them; the viewer |
| Fastest clock | 70.9 MHz typical, 43.1 MHz slow (1,427 endpoints miss 60 MHz), 107.6 MHz fast |
| Hold slack | +0.135 ns typical, +0.316 slow, +0.027 fast |
| Cells | 36,848, 556,665 um2 |

The new logic sits in the slowest stage, and cost 1.6 MHz.

**Where the time goes.** `tools/paths.py` reads the slowest paths out of the
sign-off report by name and by cell (the gds workflow prints its table). At the
slow corner the worst path ran from the thread number in stage X to a thread's
timer: 22.4 ns in cells and 0.4 ns in wire, a flop and 31 gates. Wire is not the
problem and neither, mostly, is depth:

- Every cell on the path was the smallest of its kind.
- Two of them, four-input NANDs driving four and five loads, took 2.97 and
  3.78 ns; an inverter driving eight took 1.66; the flop at the start, driving
  six, 1.17. A third of the path was in five cells.
- The timing repair after the clock tree had reported "No setup violations
  found" and touched nothing. It works from estimated wires, and its estimate
  of this path was 5.7 ns better than the routed layout turned out.

A speed-oriented synthesis recipe does not help (runs 68 to 71: `DELAY 4` gave
66.8 MHz typical where the area recipe gave 72.5): it sizes cells before
anything is placed, for loads that are not there yet.

**Asking for more.** `PL_RESIZER_SETUP_SLACK_MARGIN` and
`GRT_RESIZER_SETUP_SLACK_MARGIN` tell the two repair steps how much slack to
work towards, in their own estimate. Asking for about as much as the estimate
is wrong by makes them do the work the routed layout needs:

| variant | asked for, after the clock tree / after global routing | result | clock MHz typ / slow / fast | hold at the fast corner | cells, um2 |
|---|---|---|---|---|---|
| (base until now) | 0 / 0 | passed | 70.9 / 43.1 / 107.6 | +0.027 | 36,848, 556,665 |
| `m4` | 6 ns / 4 ns | **passed** | **82.9 / 52.7 / 124.6** | +0.062 | 37,672, 570,573 |
| `g6` | 0 / 6 ns | 2 routing violations left | 83.9 / 52.3 / 129.8 | +0.020 | 37,167, 561,419 |
| `m8` | 10 ns / 8 ns | passed | 84.4 / 53.6 / 128.7 | +0.090 | 38,695, 595,504 |
| `m6`, `m5`, `p8g4` | 8 / 6, 7 / 5, 8 / 4 | not finished in five and a half hours | | | |

`m4` sized up 1,043 cells and added 690 buffers after the clock tree, 78 and 51
more after global routing: 14,000 um2, 2.5 % more cell area, for 12 MHz at the
typical corner and 9.6 MHz at the slow one. Its settings are now in
`src/config.json`. Asking only after global routing (`g6`) gets the same speed
but changes the netlist when the routing plan already exists, and the detailed
router was left with two violations.

**What limits it now.** At the slow corner 152 endpoints still miss 60 MHz, by
up to 2.4 ns. The worst path has moved to the loop that every single-cycle
processor has: from the instruction register through the decision whether the
thread runs on, to the address of the next fetch (a flop and 45 cells, 17.0 ns
in cells, 0.8 in wire). The timers that led before are at -0.9 ns. So the
layout makes 60 MHz at the typical and the fast corner with 4.5 and 8.6 ns to
spare, and 52.7 MHz at 125 C and 1.08 V.

## Runs 60 to 67, 27 December: the layout that is submitted

The hold target of the timing repair after placement went from 0.05 ns to
0.1 ns (commit `b066b3b`); nothing else changed, and the RTL is that of the
runs below. This is the configuration in `main`.

| | |
|---|---|
| Result | passed: no routing violations, LVS, antenna; the precheck; the 23 protocol tests on the flow's netlist; the viewer |
| Fastest clock | 72.5 MHz typical, 44.8 MHz slow (1,909 endpoints miss 60 MHz), 112.8 MHz fast |
| Hold slack | +0.190 ns typical, +0.370 slow, +0.086 fast |
| Cells | 36,411, 548,889 um2 (28,602 and 454,304 um2 before the flow's buffers and clock tree) |
| Wire | 3.50 m in the global router's plan, 2.64 m as drawn by the detailed router |

It is the `hold10` layout of the sweep below again, to the digit, as a
deterministic flow should give. Its neighbours, one setting changed in each:

| variant | changed | result | clock MHz typ / slow / fast | hold at the fast corner |
|---|---|---|---|---|
| base | | passed, precheck and gate-level tests too | 72.5 / 44.8 / 112.8 | +0.086 ns |
| `hold05` | hold target 0.05 ns (the previous base) | passed | 73.5 / 45.5 / 112.0 | +0.023 |
| `rc25` | capacitance x 1.25 | passed | 70.7 / 43.6 / 105.8 | +0.074 |
| `d56` | target density 56 % | passed | 69.6 / 43.4 / 102.6 | +0.019 |
| `t14` | 14 threads | passed | 74.2 / 46.9 / 113.9 | +0.088 |
| `t12` | 12 threads | passed | 78.4 / 48.4 / 120.8 | +0.072 |
| `rc45` | capacitance x 1.45 | **failed: 9 routing errors** | 75.5 / 46.6 / 116.8 | +0.044 |
| `d60` | target density 60 % | **failed: 41 routing errors** | 68.4 / 43.6 / 101.9 | +0.087 |

- **Two of the seven neighbours did not route, and that is the fact to keep
  in mind about this layout.** `d60` had two nets planned across a memory and
  ended with shorts against the power straps over the data memory, the
  failure of runs 4 to 11. `rc45` had one such net, got down to two shorts
  between a signal and a clock branch on Metal2 in the logic, stayed there
  for three passes, and had nine errors after the antenna repair. Both took
  three and a half hours where a layout that routes takes two and a quarter.
  The base, and every variant that passed, had no net planned across a
  memory. Over the three sweeps 3 of 15 neighbouring 16-thread layouts
  failed (`rc45` twice, `d60` once) and all six with 14 or 12 threads passed.
  So the submitted configuration is a layout that routes clean, repeatably,
  since the flow is deterministic; it is not a configuration with room around
  it. A change to the RTL would need the sweep again, and 14 threads is the
  build to fall back on.
- The base keeps 0.086 ns of hold at the fast corner where the previous
  setting kept 0.023, for 1 MHz. `d56` shows that the target is a target and
  not a floor: it asked for 0.1 ns too and ended with 0.019 after routing.
  Hold is met in every layout that passed, at all three corners.
- Over the three sweeps the 16-thread layouts that passed gave 70 to 75 MHz
  typical and 43 to 47 at the slow corner; 12 threads reached 78 and 48.
- In the tables further down, "wire m" is the global router's planned length,
  which is what decides whether a layout routes. The drawn length is about a
  quarter less (2.5 to 2.7 m at 16 threads, 2.2 m at 12).

## Runs 52 to 59, 27 December: one more line of RTL

The late flag gained a term (anything 31 cycles behind raises it; see
VERIFICATION.md). The netlist is a few gates different, so the placement is a
different one, and the numbers moved by about what a seed moves them:

| variant | changed | result | clock MHz typ / slow | hold at the fast corner |
|---|---|---|---|---|
| base | | passed, precheck and gate-level tests too | 73.5 / 45.5 | +0.023 ns |
| `rc25` | capacitance x 1.25 | passed | 71.1 / 43.9 | +0.052 |
| `rc45` | capacitance x 1.45 | **failed: 2 routing errors** | 77.0 / 47.7 | +0.018 |
| `d56` | target density 56 % | passed | 74.0 / 46.1 | +0.051 |
| `d60` | target density 60 % | passed | 74.4 / 46.9 | +0.031 |
| `hold10` | hold target 0.1 ns | passed | 72.5 / 44.8 | +0.086 |
| `t14` | 14 threads | passed | 76.6 / 48.4 | +0.038 |
| `t12` | 12 threads | passed | 75.8 / 46.7 | +0.070 |

- The base passed with no net planned across a memory. `rc45` did not: the
  global router planned two nets across one, and the detailed router left two
  violations there. With the previous netlist the same variant passed. So the
  margin against that failure is real but not wide; a change to the RTL can
  land on either side of it in a neighbouring configuration. Every RTL change
  from here on gets the full layout and the sweep before it reaches `main`.
- Hold at the fast corner is met with 0.02 ns in the base. The flow's own
  target is 0.05 ns; `hold10` buys 0.06 ns more for 1 MHz. A setup miss can be
  cured on the bench by slowing the clock and a hold miss cannot, so on the
  evening of 27 December, with no further RTL change planned, `hold10` became
  the checked-in configuration (72.5 MHz typical, 44.8 slow, hold +0.086 ns
  in this table). The previous setting stays in the sweep as `hold05`.
- The spread across the passing variants is 71 to 77 MHz typical and 44 to 48
  at the slow corner, as before.

## Runs 44 to 51, 27 December: the 75 MHz settings, and their neighbours

The `t16rc` settings (no padding while spreading, hold target 0.05 ns, wire
capacitance assumed at 1.35 times the PDK's) became the checked-in
configuration as commit `a69437e`. (This was the RTL before the late-flag
line; that build gave 75.1 MHz.) Its own run gave the sweep's numbers again
to the digit: 75.1 MHz typical, 46.6 slow, 114.7 fast, hold met at all three
corners (+0.058 ns at the fast one), no routing violations. The flow is
deterministic, so this was expected; the precheck passed on its GDS.

Seven neighbours of it ran alongside, one setting changed in each, to see
whether the choice sits on a peak or on a slope. All seven passed:

| variant | changed | clock MHz typ / slow |
|---|---|---|
| base | | 75.1 / 46.6 |
| `rc25` | capacitance x 1.25 | 73.7 / 46.1 |
| `rc45` | capacitance x 1.45 | 74.6 / 47.0 |
| `d56` | target density 56 % | 71.1 / 44.4 |
| `d60` | target density 60 % | 73.9 / 45.7 |
| `hold10` | hold target 0.1 ns | 71.8 / 44.7 |
| `t14` | 14 threads | 73.1 / 46.1 |
| `t12` | 12 threads | 76.4 / 47.4 |

- Nothing near the base is better than it by more than run-to-run noise, and
  nothing fails. The spread from one changed setting is 71 to 75 MHz, which is
  the size of effect a placement seed has; the settings are left alone.
- Four fewer threads buy 1.3 MHz. The thread count is not what limits speed.
- The slow corner is 44 to 47 MHz everywhere. Sixty at the slow corner is not
  within reach of flow settings; it would take a shorter execute stage in the
  RTL.

## Runs 28 to 43, 26 and 27 December: sixteen threads through every check, then faster

**The 16-thread build passed everything** as commit `2ffdfeb`: the layout flow,
the precheck, the 18 protocol tests on the flow's own netlist, the viewer.
`main` was fast-forwarded to it.

Two sweeps finished alongside, fifteen layouts. All 16-thread ones:

| run | spread padded | hold target ns | assumed wire capacitance | result | wire m | cells um2 | clock MHz typ / slow / fast |
|---|---|---|---|---|---|---|---|
| `gds` (`2ffdfeb`) | yes | 0.1 | PDK | passed, 9 passes | 3.41 | 546k | 68.0 / 42.1 / 105.9 |
| `hold` | yes | 0.05 | PDK | passed, 10 | 3.29 | 519k | 67.7 / 42.4 / 104.7 |
| `rc` | yes | 0.1 | x 1.35 | passed, 12 | 3.46 | 547k | 71.8 / 44.8 / 111.7 |
| `rc5` | yes | 0.1 | x 1.5 | passed, 13 | 3.49 | 547k | 73.1 / 44.5 / 113.3 |
| `rchold` | yes | 0.05 | x 1.35 | passed, 9 | 3.34 | 519k | 69.4 / 43.7 / 106.6 |
| `t16lean` (earlier) | no | 0.05 | PDK | routed, missed timing by 0.12 ns | 3.27 | 518k | 59.8 / 37.7 / 92.6 |
| `t16fast` | no | 0.05 | PDK, 1.5 ns spare asked | passed, 9 | 3.28 | 519k | 65.8 / 41.7 / 101.1 |
| **`t16rc`** | no | 0.05 | x 1.35 | **passed, 12** | 3.27 | 519k | **75.1 / 46.6 / 114.7** |
| `t16rc5` | no | 0.05 | x 1.5 | passed, 20 | 3.38 | 519k | 73.8 / 46.9 / 110.4 |
| `t16rcfast` | no | 0.05 | x 1.35, 0.5 ns spare asked | passed, 12 | 3.27 | 519k | 73.9 / 46.3 / 113.5 |
| `t16syn`, `syn` | | | synthesis for speed | failed: the cells no longer fit (wire 4.3 m, legalisation fails) | | | |

Smaller builds: `t14` 74.4 / 47.0, `t14lean` 70.2 / 43.2, `t12` 74.5 / 46.9,
12 threads with the capacitance at x 1.35: 76.2 / 47.5.

- **Eleven 16-thread layouts in a row routed clean.** What they share is 90 %
  of Metal3 offered to the global router, the memories side by side and one
  free site beside every cell.
- **Telling the repair steps the truth about the wires is worth 4 to 15 MHz.**
  With the PDK's capacitance per um the flow's own timing estimate before
  detailed routing is about 3.5 ns better than extraction finds afterwards, so
  it stops repairing too early. At 1.35 times the PDK's value every pair of
  layouts that differ only in this is faster: 68.0 -> 71.8, 67.7 -> 69.4,
  59.8 -> 75.1, and 74.5 -> 76.2 at 12 threads. 1.5 times is no better than
  1.35.
- The spread between otherwise similar layouts is several MHz (59.8 against
  68.0 for the same design with and without padded spreading), so one run is
  one sample. The next sweep runs the neighbours of the chosen settings to
  see how much of 75.1 is the setting and how much is chance.
- Hold is met at every corner in every layout that passed, by 0.03 to 0.10 ns
  at the fast corner on top of the 0.1 ns of clock uncertainty in the check.
- Synthesis for speed makes the design too big to place here.

**The checked-in settings are now those of `t16rc`**: 16 threads, cells spread
unpadded and padded when legalised, hold target 0.05 ns, wire capacitance at
1.35 times the PDK's for the placement and repair steps. As a checked-in
layout it still has to pass the precheck and the gate-level tests; until it
has, `main` stays at `2ffdfeb`.

## Runs 20 to 27, 26 December 21:00 UTC: sixteen threads routes

Timing-driven placement as the checked-in setting (commit `0dd7de0`), and a
sweep of seven ways to 14 and 16 threads.

| run | threads | what differs from the checked-in layout | result | wire m | clock MHz typ / slow |
|---|---|---|---|---|---|
| `gds` | 12 | nothing | **passed** again: flow, precheck pending when this was written | 2.93 | 74.5 / 46.9 |
| `fast` | 12 | 1.5 ns of spare time asked of the timing repair | **passed** | 2.97 | 74.7 / 47.3 |
| `t14` | 14 | | failed: 17 nets planned across a memory, stopped at 1,542 | 3.62 | |
| `t16` | 16 | | failed: 22 nets across a memory, stopped at 1,638 | 3.72 | |
| `t16dpl` | 16 | padding only at legalisation | failed: 16 nets across a memory, stopped at 1,213 | 3.77 | |
| `t16nopad` | 16 | no padding | failed: 16 nets across a memory, stopped at 1,329 | 3.66 | |
| `t16lean` | 16 | padding only at legalisation, 90 % of Metal3 offered, hold repair aiming 0.05 ns above the check | **routed clean** in 14 passes, no overflow; the flow then failed its one timing check | 3.27 | 59.8 / 37.7 |
| `t16m3` | 16 | 90 % of Metal3 offered | **passed the flow**: clean in 9 passes, no overflow, every timing check | 3.41 | 68.0 / 42.1 |

- **Sixteen threads can be laid out, and `t16m3` is that layout.** It differs
  from the 12-thread one in two numbers: 90 % of Metal3 offered to the global
  router instead of 80 %, and a placement density of 68. Detailed routing:
  30,185 -> 14,364 -> 13,240 -> 1,486 -> 163 -> 51 -> 17 -> 17 -> 0. No
  overflow, nothing planned across a memory, 546,000 um2 of cells. Typical
  corner +1.90 ns (68.0 MHz), slow corner 42.1 MHz, fast 105.9 MHz, hold met
  at all three. It finished after the next sweep had been pushed, and is now
  the checked-in configuration.
- What the four failed 16-thread runs have in common is 80 % of Metal3: the
  only horizontal layer is what 16 threads run out of, and holding a fifth of
  it back left the global router with overflow, which it spends on nets across
  a memory. Both runs with 90 % routed.
- `t16lean` also ended with zero routing violations, but missed 60 MHz at the
  typical corner by 0.12 ns on one endpoint (59.8 MHz). It spreads the cells
  without their padding and adds it at legalisation; `t16m3` spreads them
  padded, and is 8 MHz faster.
- Asking the timing repair for spare time adds nothing on top of
  timing-driven placement at 12 threads (74.7 against 74.5 MHz).
- The report called `t16lean` "Passed": the flow reports a failed timing
  check on the console only, not in its error log. `flow/report.py` now reads
  it from the numbers.

The sweep pushed before `t16m3` finished (commit `2518247`) tries the
`t16lean` recipe with a truer wire capacitance for the repair steps, spare
time, and synthesis for speed. Its first result is at 12 threads: 35 % more
assumed capacitance gives 76.2 MHz against 74.5. The sweep after it applies
the same ideas to the checked-in 16-thread layout.

## Runs 12 to 19, 26 December 18:14 UTC: the first clean layout

Eight layouts with the memories side by side and one free site beside every
cell (commit `3f136fe` on the `layout` branch).

| run | threads | result | passes to zero | nets planned across a memory | wire m | clock MHz typ / slow / fast |
|---|---|---|---|---|---|---|
| `gds` | 12 | **passed** | 6 | none | 3.16 | 65.4 / 40.1 / 99.5 |
| `td` (timing-driven placement) | 12 | **passed**, in one hour | 6 | none | 2.93 | 74.5 / 46.9 / 112.4 |
| `fast` (timing repair asked for 1.5 ns spare) | 12 | **passed** | 8 | none | 3.17 | 74.9 / 45.9 / 113.6 |
| `stack` (control: old floorplan, padded) | 12 | failed, stopped by the watchdog | - | 64 | 3.08 | |
| `nopad` (control: new floorplan, no padding) | 12 | failed, stopped by the watchdog | - | 15 | 3.15 | |
| `t16hold` | 16 | failed, stopped by the watchdog | - | 51 | 4.23 | |
| `t16`, `t14` | 16, 14 | still running when this was written | | | | |

The `gds` job in detail:

- Detailed routing: 22,872 -> 9,805 -> 8,951 -> 435 -> 5 -> 0 violations. The
  global router ended with an overflow of 20 (it was 374 with the stacked
  memories) and no net more than 15 um inside a memory.
- The flow reported no errors: routing, LVS, antenna and hold at all three
  corners, setup at the typical corner.
- **Precheck passed** (KLayout DRC with the IHP rule deck on the final GDS,
  pin and layer checks).
- **Gate-level tests passed**: the 17 protocol tests on the flow's own
  netlist, in CI, with the unmodified IHP cell models.
- The only red job is `viewer`, which publishes a 3D view to GitHub Pages:
  Pages is not switched on for the repository (Settings, Pages, Source:
  GitHub Actions).

What the controls say: with the old floorplan (`stack`) 64 nets were planned
across a memory even with padded cells, and with the new floorplan but no
padding (`nopad`) 15 were, with a global-routing overflow of 2,118 against 20.
So both changes were needed, and the padding does more than free pins: it
makes the placer spread the cells that crowd the memories' pin rows.

Timing-driven placement is better in every number at 12 threads and is now
the checked-in setting. It also changes where the buffers come from: the
placer inserts them where the timing needs them, and the later repair step
adds 67 instead of 4,671.

Sixteen threads did not route this time. With padded cells its wire grows
from 3.85 m to 4.23 m, the global router is at 69 % of what it is offered
with an overflow of 5,646, and 51 nets are planned across a memory. Metal3,
the only horizontal layer, is what runs out: the 12-thread layout uses 52 %
of all Metal3 tracks, and 16 threads would need about 70 %. The next sweep
tries the ways to less wire at 16 threads: timing-driven placement, padding
only at legalisation, more of Metal3 offered, and fewer hold cells.

## Runs 4 to 11, 25 and 26 December: routed, except for a few nets across the memories

The `gds` job (12 threads) and the seven layouts of the sweep (14 and 16
threads) all finished, in 1.8 to 5.4 hours. All failed the same way.

| run | threads | cells um2 | wire m | left after 24 passes | of which over a memory | nets those sit on | spots in plain logic | clock MHz typ / slow / fast |
|---|---|---|---|---|---|---|---|---|
| `gds` | 12 | 505k | 2.86 | 166 | 164 | 4 | 1 | 67.7 / 41.7 / 102.3 |
| `t14` | 14 | 530k | 3.33 | 507 | 503 | 11 | 1 | 66.9 / 41.3 / 103.0 |
| `t16` | 16 | 558k | 3.85 | 300 | 294 | 7 | 4 | 63.2 / 39.8 / 96.8 |
| `t16fan` | 16 | identical to `t16` in every number (see below) | | | | | | |
| `t16hold` | 16 | 526k | 3.82 | 176 | 174 | 3 | 2 | 63.3 / 39.9 / 96.7 |
| `t16lean` | 16 | identical to `t16hold` | | | | | | |
| `t16pad` | 16 | 558k | 4.03 | 328 | 328 | 24 | 0 | 63.7 / 40.3 / 96.8 |
| `t16m3` | 16 | 558k | 4.11 | 657 | 648 | 24 | 4 | 59.3 / 37.3 / 90.4 |

The 12-thread run in detail (the user sent its whole run directory, so the
routed layout and the global router's plan could be read directly):

- **166 violations, 164 of them on four nets**, all Metal4 shorts and spacing
  errors against the power straps of a memory. The other two are one spot in
  the logic where a pin sits beside a clock wire.
- **LVS fails for the same reason and no other.** Every cell matches. The
  layout has five nets fewer than the netlist: those four signals, VPWR and
  VGND are one net, joined by the shorts.
- The 189 "illegal overlaps" Magic reports are the same wires again.
- The global router's plan (`after_grt.guide`) sends 9 nets more than 15 um
  into a memory, on Metal2 and Metal3. Nothing can be built there: the macro
  blocks Metal3, the keep-out blocks Metal2, and Metal4 over a memory is its
  own power straps, 2.81 um wide every 5.62 um. The detailed router found
  another way for five of the nine and gave up on four.
- The ancestor matrix and the thread timers, where run 3 was stuck, are clean.
  They are clean in the 16-thread runs as well.

Why the global router plans wires where none can go:

1. The memories were stacked at the left with their pin rows facing each other
   across a channel 145 um high. The channel's only way out is its right-hand
   end, and Metal3 is the only horizontal layer: 345 tracks.
2. The placer filled the channel with 2,026 cells (it is free area next to 348
   memory pins). In the routed layout 236 wires leave it through the mouth, and
   the global router is told to use at most 80 % of Metal3, 276 tracks.
3. The global router ended "with congestion" after 61 extra rounds (overflow
   263 on Metal3, 108 on Metal2), which the Tiny Tapeout settings allow
   (`GRT_ALLOW_CONGESTION`). What it cannot fit legally it draws anyway, and
   it drew these nets across a memory, where its capacity is zero: one of
   them goes from the channel into the lower memory, over 90 um down, out through
   the memory's right-hand side and back up past the mouth.

That the mouth is the cause is an inference from these three facts, not
something a run has shown; the `stack` variant in the sweep is the control.

Ken Pettit's PRISM entry, which this floorplan was taken from, has the same
two memories in the same places and carries a custom step for exactly this
("the detailed router then stalls at the channel's mouth", in its
`odb_density_screens.py`): it thins the cells in the channel and at its mouth.
Moirai now removes the channel instead.

What this says about the earlier conclusions:

- **Sixteen threads does route.** After run 3 these notes said the design "sits
  on the edge of what routes" at 16 threads. With Metal2 kept for pin access
  (the change made after run 3) the 16-thread layouts finish the logic as well
  as the 12-thread one does; what failed in all eight is the same handful of
  nets across the memories. `t16m3` shows the limit: with Metal3 cut to 70 %
  it took 5.4 hours and lost 4 MHz.
- **The fanout setting did nothing.** The notes for run 3 claimed nets would be
  buffered above 16 loads instead of 10. The cell library limits every output
  to 8 loads (`default_max_fanout : 8`) and the tool takes the smaller number:
  16 (`t16`) and 20 (`t16fan`) produced the same 5,408 buffers on the same
  1,366 nets, and identical layouts. The setting is removed.
- **The speed claim was wrong.** Before layout the slow corner was estimated at
  +6 ns of slack at 60 MHz. Measured on the routed layout with extracted wires
  it is -7.4 ns: 41.7 MHz at 1.08 V and 125 C, 67.7 MHz at 1.2 V and 25 C,
  102 MHz at 1.32 V and -40 C (12 threads). The flow's own estimate just before
  detailed routing had the typical corner at +5.4 ns; extraction made it +1.8.
  On the nets of the slowest paths the extracted capacitance is 1.3 times the
  estimate at the median and up to 2 times on the long ones, so the repair
  steps sized cells and buffers for wires lighter than the real ones.
- The slowest paths all start at the instruction register and end in the
  thread timers (192 of the worst 2,000), the register file (507), the thread
  states and the program counters: the execute stage. That is where a faster
  clock has to come from, by flow settings first (`fast`, `td` in the sweep)
  and by RTL if those are not enough.
- Hold is met at every corner in every run (+0.04 to +0.09 ns at the fast
  corner, on top of the 0.1 ns of clock uncertainty the check already takes).

What changed because of it:

| change | where | why |
|---|---|---|
| **the memories lie side by side along the bottom edge, pin rows up** | `MACROS`, `ROUTING_OBSTRUCTIONS` in `src/config.json` | no channel and no mouth: both pin rows face 516 um of open logic. The second memory is 539.52 um to the right of the first (12 power-stripe pitches and 1,124 routing tracks), so its power columns and pins meet the grids exactly as the first one's do |
| **one free site on each side of every cell** | `GPL_CELL_PADDING`, `DPL_CELL_PADDING` 2, density 62 | every run without it left 1 to 4 spots in plain logic where a pin could not be reached; `t16pad`, the one run with it, left none and converged about twice as fast in the early passes |
| the fanout setting is gone | `src/config.json` | it had no effect |
| the report says pass or fail first, lists the nets planned across a memory, splits what is left into "over a memory" and "plain logic", and gives the fastest clock per corner | `flow/report.py` | the old headline was "Finished: a GDS was written" on runs that had failed |
| the artifact keeps the routed layout and the global router's plan, compressed (about 6 MB) | `flow/report.py --out` | this analysis needed the 400 MB archive; the next one will not |
| new sweep set | `flow/variants.json` | see "The sweep" |

The layout stays at 12 threads for this round. Sixteen is no longer ruled out
by routing; it is slower by 4.5 MHz, and the first aim is still one build
through DRC, LVS, the precheck and the gate-level tests, none of which has run
on a clean layout yet.

(Written before the runs above.) Neither the new floorplan nor the padding at
12 threads has been through a layout run. Two things in particular are untested: the power-stripe step
(`odb_stripes.py`) with two memories that do not share their columns, and the
typical-corner margin (1.8 ns before) with padded cells.

## Run 3, 25 December 10:40 UTC: stuck in two blocks

Settings as after run 2, with Metal2 kept off the memories. It was stopped by
the six-hour limit after eleven router passes, each 20 to 42 minutes long,
with 7,850 violations left:

    68,761  52,335  48,960  18,840  14,269  12,548  11,707  11,190  9,973  9,440  7,850

Run 2, on almost the same netlist and settings, had 4,872 after the fourth
pass and 621 after the sixth.

This time the `flow-report` artifact came back, so the violations have places
and names (`flow/report.py` on the artifact reproduces all of this):

| where | violations | signals named most often |
|---|---|---|
| x 650 to 920, y 30 to 200 um | 3,093 | `sys.core.anc[][]`, the ancestor matrix |
| x 750 to 980, y 300 to 500 um | 3,675 | `sys.core.tm[][]`, the per-thread timers |
| elsewhere in the logic | 1,082 | both of the above |
| at or between the memories, under the pins | 0 (over 1,200 in the early passes, 23 after the fifth, none after that) | |

69 % are on Metal2. Half of all the nets involved are ones the flow made
itself: outputs of fanout and hold buffers.

What this says:

1. **The trouble is two blocks.** The ancestor matrix records, for every pair
   of threads, whether one descends from the other: 16 x 16 flops read by row,
   by column and all at once. The timers are 16 x 16 flops, each compared with
   the clock every cycle and written from three buses. Both are crossbars:
   every row has to meet every column, so they need far more wire per cell than
   the rest of the design, and the tools place them as densely as everything
   else.
2. **Run 2 was luck.** With the same settings the placer spread its congested
   cells by 5.7 % of their area in run 2 and by 2.5 % in run 3. At 16 threads
   the design sits on the edge of what routes here, and a small difference in
   placement decides it.
3. **The planner fills the wrong layer.** Metal2 is where every cell pin is
   reached. The global router filled it to 58 % and left Metal4, the other
   vertical layer, at 14 %.
4. **The memories are no longer a problem area.** With Metal2 kept off them,
   every violation near a memory was gone after six passes. That is
   consistent with the guess made after run 2 and still not proof of it.

What changed because of it:

| change | where | why |
|---|---|---|
| the layout is of the **12-thread build**, for now | `VERILOG_DEFINES` in `src/config.json` | points 1 and 2. At 12 the matrix is 44 % smaller, the timers 25 %, the whole design 10 %. The RTL default and every simulation stay at 16 |
| Metal2 offered at 55 %, Metal3 at 80 % | `GRT_LAYER_ADJUSTMENTS` | point 3: moves through-traffic to Metal4. The placer judges congestion with the same numbers, so it also spreads the dense blocks more |
| a net is buffered above 16 loads, not 10 | `MAX_FANOUT_CONSTRAINT` | half of the nets in the violations were buffer outputs; at 10, every signal that goes to all 12 threads is split in two |
| timing is repaired again after global routing | `RUN_POST_GRT_RESIZER_TIMING` | hold is enforced at all corners and had 0.075 ns left at the typical corner at that point |
| a watchdog stops a layout that is not converging | `flow/watchdog.sh`, both workflows | run 3 was recognisably lost after its fourth pass, three hours before the limit |
| the sweep starts by itself on a push | `.github/workflows/sweep.yaml` | three single attempts took three days. It now tries, in parallel, 16 and 14 threads with these settings and four ways of thinning the two blocks |
| CI lockstep runs at 16 and at 12 threads | `.github/workflows/lockstep.yaml` | check what is laid out |

Twelve threads is a retreat to get one build through the whole pipeline
(routing, DRC, LVS, precheck, gate-level tests), where there may be more to
find. If a 16- or 14-thread variant routes in the sweep, removing one line of
`src/config.json` brings it back.

None of these changes has been through a layout run.

## Run 2, 25 December 01:40 UTC: out of time, 9 violations from done

With the settings chosen after the first run (below), the gds job routed the
chip down to nine violations and then repeated that number for thirty passes,
until GitHub's six-hour limit stopped it.

| | first run | this run |
|---|---|---|
| hold buffers | 4,582 | 2,469 |
| cells after buffering, um2 | 589,286 | 555,399 |
| of the area outside the memories | 57 % | 54 % |
| global-routing overflow | 13,690 | 26 |
| Metal3 tracks in use | 56 % | 56 % |
| wire | 4.20 m | 3.33 m |
| setup slack, typical corner, after global routing | not reported | +5.4 ns |
| hold slack, typical corner | | +0.17 ns |

The detailed router's violation count, pass by pass:

    57,711  40,622  38,522  4,872  1,532  621  376  250  216  134  90  45  28  28
    10  10  10  10  10  9  9  9  ... (9 until the end, pass 49)

The nine were all on Metal2: seven spacing violations and two shorts. The log
does not say where; the `flow-report` artifact of that run does (the router's
own report files are in it), and from now on the job's summary and log list
every remaining violation with its coordinates and nets.

Three things were learned.

1. **The design routes.** Half an hour per pass at the start, ten left after
   two and a half hours and nine after three. What is left is local, not
   congestion.
2. **Metal2 is open across the memories.** The SRAM abstract blocks Metal1 and
   Metal3 over the whole macro but, apart from the pin row, leaves Metal2 free
   over the array: at mid-height 0.1 % of its width is blocked. So both routers
   may send a signal straight across a memory on Metal2, most naturally between
   the pin pocket above the upper memory and the gap below it. Such a wire
   cannot change track on the way, because Metal3 is blocked there, and it has
   to leave through the macro's own pin row: 188 pins 0.26 um square, some
   0.51 um apart on a 0.48 um track grid, with their stubs running 8.7 um into
   the macro. Nine stubborn Metal2 violations is what that would look like.
   This is the most likely place, not a confirmed one. (Run 3 kept Metal2 off
   the memories and ended with no violation near them.)
3. **The flow repairs timing at all three corners, and fails a build for a
   setup miss at any of them.** Both are settings of LibreLane 3.1 for this
   PDK; the previous version checked the typical corner only. The first matters
   for reading the numbers: the repair step's "worst slack" is the slow
   corner's, and the hold buffers are set by the fast corner. With an ideal
   clock, 120 endpoints are short of the 0.2 ns hold target at the typical
   corner (the memories' inputs) but 1,615 at the fast corner, where a flop
   and a mux take a third less time. With real clock skew that became 2,341.
   So the earlier prediction of "about 120" was for the wrong corner.

What changed because of it, all in `src/config.json`:

| setting | is | why |
|---|---|---|
| `ROUTING_OBSTRUCTIONS` | Metal2 over both memories, to 2.6 um short of the pin edge | point 2. Metal4 stays open for crossing |
| `DRT_OPT_ITERS` | 24 (was 64) | a run stuck on a few violations now finishes the flow and writes its reports instead of timing out |
| `SETUP_VIOLATION_CORNERS` | typical only, for now | point 3; see below |
| `HOLD_VIOLATION_CORNERS` | all | a hold failure cannot be cured after tape-out |

**On the corner setting.** After the clock tree, the repair step had the worst
corner (slow: 1.08 V, 125 C) at +0.12 ns of setup slack at 60 MHz, by its own
estimate; the typical corner had +5.4 ns after global routing. So the slow
corner may well meet 60 MHz, but with a tenth of a nanosecond in hand before
routing, and a miss of any size would fail a four-hour build. Until a routed
run gives the real figure, setup is enforced at the typical corner, where the
demo board runs the chip, and reported at all three; hold is enforced at all
three. If the slow corner does meet, the setting goes back to all corners. The
write-up must give the measured slack per corner either way.

The report also had a blind spot, now fixed: OpenROAD's own log for the routing
step stays empty while it runs, so the summary of this run had no routing
section. It now reads the flow's console log and the router's report files.

## Run 1, 23 December: cancelled

The gds job passed lint, synthesis, floorplan, placement, clock tree, timing
repair and global routing, then entered detailed routing and was cancelled 50
seconds into the router's first pass. It had not failed. That pass prints
nothing until it ends, which on a design this size takes tens of minutes; the
warnings above it (`DRT-0349`, `PSM-0038`) are printed by every IHP SRAM build.

It would very probably not have routed, though. What the log shows:

| | cells | area, um2 | of the area outside the memories |
|---|---|---|---|
| after synthesis (`AREA 0`) | 28,479 | 453,330 | 44 % |
| + buffers for slew, load, fanout | 33,856 | 492,646 | 48 % |
| + clock tree | 34,648 | 514,148 | 50 % |
| + **4,582 hold buffers** | 39,250 | 589,286 | **57 %** |

Global routing, with the default 30 % of tracks held back:

| layer | direction | used, of what was offered | used, of all tracks | overflow |
|---|---|---|---|---|
| Metal2 | vertical | 80 % | 53 % | 1,016 |
| Metal3 | horizontal | **86 %** | 56 % | **12,120** |
| Metal4 | vertical | 42 % | 28 % | 554 |

Three things follow.

1. **Metal3 is the limit.** Signals may use Metal2 to Metal4, and Metal3 is the
   only horizontal layer among them on a die 2.4 times wider than it is tall.
2. **The hold buffers were avoidable.** With 0.25 ns of clock uncertainty and a
   0.1 ns margin, the hold check asks for 0.35 ns on every path. A flop feeding
   a mux feeding a flop takes 0.25 to 0.35 ns at the typical corner, so 4,062 of
   4,215 flops were given a delay cell: 75,000 um2, an eighth of all cells.
   Timed here with OpenSTA on the same netlist (ideal clock, typical corner,
   same 5 % derate), the number of endpoints below each threshold is:

   | required | 0.10 | 0.15 | 0.20 | 0.25 | 0.30 | 0.35 |
   |---|---|---|---|---|---|---|
   | endpoints short | 120 | 120 | 120 | 439 | 1,728 | 3,350 |

   The 120 are the memories' own inputs, which need about 0.5 ns. So 0.1 ns of
   uncertainty with the hold margins left at 0.1 / 0.05 keeps 0.2 ns in hand and
   was expected to remove nearly all of the delay cells. It removed half: the
   table is for the typical corner, and the repair also runs at the fast one
   (see the run of 25 December).
3. **Setup was met with nothing to spare, at the slow corner.** After the
   clock tree 286 endpoints failed by up to 3.3 ns and repair brought the worst
   to +0.02 ns. Those figures are for the worst of the three corners the repair
   step loads, which is the slow one; this page first read them as the typical
   corner's. The logic is not deep (the same netlist with light loads has
   5.2 ns of gate delay on its longest path); the time goes into loads and
   wire.

Also seen: all 43 pins enter on the top edge between x = 30 and 191 um, above
the upper memory, so that corner has to stay free of macros.

## What changed after the first run

`src/config.json`:

| setting | was | is | why |
|---|---|---|---|
| `CLOCK_UNCERTAINTY_CONSTRAINT` | 0.25 | 0.1 | point 2 |
| `GRT_ADJUSTMENT` | 0.3 | 0.1 | overflow the detailed router cannot undo; see below |
| `GRT_OVERFLOW_ITERS` | 50 | 100 | let the global router try longer |
| `PL_TARGET_DENSITY_PCT` | 60 | 56 | with fewer buffers the cells fill half the free area; spread them over it |
| `DRT_SAVE_DRC_REPORT_ITERS` | off | 1 | violation list after every pass |
| `RUN_IRDROP_REPORT` | on | off | a report step that can stop the flow on the SRAM grid warning |

Two of these values come from another public entry on the same process and
tile, Brian Teh's `proc_emu`, whose config file documents some forty layout
runs: lowering the clock uncertainty cut their hold buffers from 2,297 to 243,
and they found that global-routing overflow turns into permanent violations
where guides cross a memory, which lower `GRT_ADJUSTMENT` avoids. Their design
routed with about 506,000 um2 of cells and 59 % of all Metal3 tracks in use.
After the change above this design should sit near 518,000 um2 and a little
under that Metal3 figure, with longer wires per cell. That is inside what has
been shown to route here, not comfortably inside.

RTL:

- **Reset synchroniser** in `src/project.v`. Reset still takes hold at once but
  is released on a clock edge, so all 4,215 flops leave reset in the same cycle.
  Before, the pad drove them directly.
- **Thread count and FIFO depth are build options** (`MOIRAI_NT`, 9 to 16, and
  `MOIRAI_FIFO_AW`), so a layout run can trade them for area without editing
  the source. The thread-pick tree now deals thread ids to its leaves so that
  "lowest id first" holds for any count. Defaults are unchanged: 16 and 16.

Mapped area by build option (this machine, area recipe, before buffers):

| build | um2 | change |
|---|---|---|
| 16 threads, 16-slot schedule | 450,272 | |
| 12 threads | 405,152 | -10.0 % |
| 8-slot schedule (not offered as an option: it halves the latency budget) | 420,501 | -6.6 % |

A thread costs about 11,300 um2: 64 flops, its timer and pin-wait logic, a leaf
of the pick tree and a row and column of the family matrix.

## The sweep

`.github/workflows/sweep.yaml` lays the chip out once per entry of
`flow/variants.json`, in parallel, with the same commands the gds action runs.
It starts on every push that touches `src/` or `flow/`, with the default set
below, and by hand from Actions -> sweep -> Run workflow (names, `default` or
`all`). Every job writes a summary whether it finishes, fails, is stopped by
the watchdog or runs out of time, and keeps the run's logs as an artifact named
`sweep-<variant>`.

The default set, from 28 December. Each is the checked-in 14-thread layout
with one thing changed:

| variant | what it changes |
|---|---|
| `m75`, `m97` | 7 / 5 ns or 9 / 7 ns asked of timing repair instead of 8 / 6 |
| `hold10`, `hold20` | hold repair aiming 0.1 or 0.2 ns above the check after the clock tree instead of 0.15 |
| `d56`, `d60` | placement density 56 and 60 instead of 58 |
| `rc25`, `rc45` | the assumed wire capacitance at 1.25 and 1.45 times the PDK's instead of 1.35 |
| `t13`, `t12` | 13 and 12 threads |

By hand only: everything else in `flow/variants.json`, where each entry says
what it was for.

To read a result: the summary's first line says passed or failed. "Planned
across a memory" should say none; any net listed there will most likely end as
a short. A violation count that falls by a large factor in the first four
passes is a run that will finish. `flow/report.py --hopeless` holds the
thresholds the watchdog uses: more than 12,000 after pass 3, 5,000 after pass
5 or 1,000 after pass 10 stops the run. None of the eight runs of 26 December
came near them (the worst had 5,394 after pass 3).

By hand, on any LibreLane run directory or on an unpacked `flow-report`
artifact:

    python3 flow/report.py runs/wokwi

## Checks after the changes of 26 December

Run here. No layout has been run with these settings.

- No RTL changed, so the lockstep and planted-bug results below stand.
- **The protocol suite on the flow's own netlist.** The 12-thread layout of 26
  December failed in its wiring, but its netlist (`final/nl`, after the flow's
  buffering, clock tree and hold repair) is what the Tiny Tapeout gate-level
  job would test. With IHP's cell and SRAM models, zero delay: 17 of 17 pass.
  The cell models were adapted as in the earlier gate runs (timing blocks
  removed, for the Icarus version here), so CI may still differ.
- `flow/report.py` on all eight run directories of 26 December and on run 3's
  artifact: every number in the section at the top comes from it or from the
  routed layout and the global router's plan in the 12-thread run directory.
  The watchdog's verdicts are unchanged: it would stop run 3 and none of the
  eight.
- `flow/variant.py` on a copy of the config: `stack` puts the second memory
  and the keep-outs back where they were; the others change only what their
  notes say.
- Not run, and not runnable here: placement and routing with the new
  floorplan, the power-stripe step with it, DRC on a GDS, the precheck.

## Checks after the changes of 25 December (evening)

Run here, on RTL and on locally synthesised netlists, not on a layout:

- No RTL changed in this round, so the checks of the morning stand: lockstep on
  150,000 random programs at 16 threads and 25,000 at 12, 17 of 17 planted
  family bugs caught, the protocol suite 17 of 17 on RTL and on gates at 16
  threads.
- New, for the build now being laid out: the protocol suite at 12 threads, 17
  of 17 on RTL and 17 of 17 on a netlist synthesised here
  (`DEFS=-DMOIRAI_NT=12 sh syn/synth.sh`); 3,913 flops, 447,755 um2 mapped for
  speed, +6.2 ns at the slow corner before layout.
- Lockstep at 14 threads: 10,000 programs, all equal.
- `flow/report.py` on the real artifact of run 3: the router's report files are
  read as assumed, and every number in the run 3 section above comes from it.
- `flow/watchdog.sh` with a stand-in for the flow: it stops a copy of run 3
  and leaves a copy of run 2 alone. It has not run on GitHub.
