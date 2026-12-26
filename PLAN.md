# Plan: 22 December to 18 January (11:59 pm AoE)

| Dates | Goal | Done when |
|---|---|---|
| 22-26 Dec | **First layout.** Push, fix what the flow finds | GDS and precheck are green |
| 27 Dec - 2 Jan | **Verilog in, protocol out.** Compile a subset of SystemVerilog testbench code (`fork`, `join_any`, `disable fork`, `@(posedge)`, `#`) to Moirai | The same `.sv` file gives the same waveform in Icarus and on the chip |
| 27 Dec - 5 Jan | **Hardware.** FPGA run at 60 MHz against real parts | UART, SPI flash and an I2C sensor work |
| 27 Dec - 7 Jan | The last two named protocols, as firmware only: CAN with arbitration, SWD | Each passes an independent model with no RTL change |
| **8 Jan** | **RTL freeze**, tagged | Layout green on the tag |
| 9-13 Jan | Proofs: FIFO, trace pointers, "a killed thread never drives a pin again" | Run in CI |
| 9-13 Jan | Host tools: trace viewer, replay with single-stepping | A recorded session can be stepped through from the command line |
| 14-16 Jan | Write-up, waveforms, short video | Someone else can follow it cold |
| 17 Jan | Submit, a day early | |

Done on 26 December, sixth round: eight layouts came back, all complete and all failed alike. The logic routes at 12, 14 and 16 threads; a few nets per run were planned across a memory, where no wire can be built, because the channel between the two stacked memories has too few tracks at its mouth. The memories now lie side by side, cells are placed with a free site on each side, and the report says pass or fail first. First measured speeds: 67.7 MHz typical and 41.7 MHz slow at 12 threads, so the slow corner does not make 60 MHz. Two of my earlier claims were wrong and are corrected in docs/LAYOUT.md: the fanout setting never had an effect, and the pre-layout slow-corner estimate was 13 ns too kind.

Done on 25 December, fifth round: the third layout run came back with its report artifact, which shows where routing fails: 86 % of 7,850 violations are in the thread family matrix and the thread timers. With the same settings the second run had got to 9, so 16 threads is on the edge here. The layout is now the 12-thread build with the planner steered off Metal2; a watchdog stops hopeless runs early; the sweep starts on every push and tries 16 and 14 threads in seven ways (docs/LAYOUT.md).

Done on 25 December, fourth round: two results came back. The layout routed down to 9 violations, all on Metal2, and sat there until the six-hour limit; the cause is probably wires crossing the memories on Metal2, which is now blocked (docs/LAYOUT.md). And CI's lockstep found a real kernel bug: an instruction that forks and ends at once woke a joining parent too early. Fixing it showed that most random programs had been compared for only a few instructions, so the generator was rebuilt and a set of aimed, planted bugs added (docs/VERIFICATION.md).

Done on 23 December, third round: read the first full layout log (docs/LAYOUT.md). The run was cancelled in detailed routing, not failed, but it carried 4,582 avoidable hold buffers and 13,690 global-routing overflows. Flow settings changed, reset synchronised, thread count and FIFO depth made build options, and a `sweep` workflow added that lays the chip out twelve ways in parallel and reports on each.

Done on 22 December, second round: trace and data memory, replay, wide I/O, full-size Ethernet receive, EEPROM emulator, quad SPI, JTAG, PS/2; receive FIFOs moved into SRAM; the two faults the first layout run and the lockstep job reported.

## Risks

1. **Routing.** The logic routes at every thread count tried. What failed on 26 December was the floorplan: nets planned across a memory. The new floorplan is untested. If it passes at 12 threads, take the largest count that passes in the sweep and still makes 60 MHz at the typical corner with margin (16 had 63.2 MHz, 12 had 67.7). If nets are still planned across a memory, the next step is PRISM's remedy (thin the cells near the memories' pins with density screens), which needs a custom flow step.
2. **Everything after routing.** No layout has been clean, so DRC on the final GDS (the precheck) and the gate-level tests on the flow's own netlist have never run in CI. Run here on the netlist the flow produced on 26 December, the protocol suite passes 17 of 17 at zero delay (docs/LAYOUT.md); the precheck cannot be run here. LVS has not confirmed the memories' power connection either: in every run so far the shorts joined VPWR and VGND into one net.
3. **Speed.** 60 MHz is met at the typical corner (the conditions on the bench) with 1.8 ns in hand at 12 threads and 0.8 ns at 16, and missed at the slow corner by 7.4 ns. No flow setting closes that. Options: say so and give the measured numbers per corner; gain margin with the `fast` and `td` variants; or pipeline the execute stage in RTL, which changes the lockstep model and costs days. The demo board's clock is programmable, so a lower rate is always available.
4. **The compiler slips.** The assembler already covers every program, so the entry stands without it.

## Test gaps to close

From the planted-bug run (see docs/VERIFICATION.md):

- Wide I/O at widths 8 and 16, most significant bits first
- ~~`cut` and `join` in the same instruction~~ closed on 25 December: family programs and `tools/planted.py`
- Catching up (`step_ok`) while another thread is ready or already fetched
- Two survivors in pipeline control (`wrong`, `joins`) that may be equivalent; analyse or kill them
- Rerun `tools/mutate.py` on the rebuilt generator; the 28 of 40 is from before it
- The yield of the general generator: a third of its programs still end within 30 cycles
- What the chip does once it is late: a late output should still come out, one cycle on

Others:

- Ethernet transmit from data memory, so a slow host can send a frame and FIFO depth stops mattering
- Host port at its fastest clock, with an unrelated phase
- A thread reading the trace ring while it is being written
- Full host FIFOs in the random tests
