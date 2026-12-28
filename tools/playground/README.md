# The playground

`python3 tools/playground/build.py` writes `docs/playground/index.html`, one page that needs nothing but a
browser and, when opened, Python from a CDN (Pyodide).

| File | What it is |
|---|---|
| `engine.py` | Program and setup in, every pin of every cycle out. Runs the RTL closed around the wiring you describe, then the reference model on exactly what the RTL saw, and compares them the way `tools/lockstep.py` does: pins in every cycle, every instruction's thread, place and logical time, every record for the host. Its docstring is the reference for the setup lines. |
| `rtl.cpp`, `build_rtl.sh` | The Verilator model of `sim/sys_top.v` (the kernel and its two memories, the block the lockstep test runs) behind a few functions, compiled to WebAssembly with Emscripten. The host FIFOs and the two input flip-flops of `src/project.v` are modelled in `rtl.cpp`. |
| `rtl_node.js` | The same WebAssembly behind a line protocol, so that `engine.py` can drive it from ordinary Python when the page is built and tested. |
| `examples.py` | The examples and their setups. `build.py` runs each on the RTL and refuses to build a page in which the RTL and the model disagree or the late flag goes up. |
| `page.html` | The page, with places for the tools, the examples, their results and the RTL. |

What the page does not contain is the host port: programs are written straight into the program memory and
host bytes straight into the FIFOs. Everything from the FIFOs to the pads is the chip's own Verilog.

One thing the page taught us. A program reads back its own pin write `LAT + 4` cycles after the write's
logical time on the whole chip, not `LAT + 2`: the output register and the history account for two, and
the two flip-flops every input passes for two more. The engine models the pads that way, and the RTL in
the page agrees with a measurement on the full chip in cocotb.
