#!/bin/sh
# Does the chip fit an FPGA, and how fast is it there?
#
# An ECP5-85F (Yosys, nextpnr), the two memories as plain arrays (MOIRAI_BEHAV_RAM), no pin
# constraints: nextpnr places the pins where it likes.  This is a fit and a speed, not a board:
# a board needs a pin file and, for a clock other than 60 MHz, programs assembled with their
# times scaled (every time in a program is a number of clock cycles).
set -e
mkdir -p fpga_build
yosys -q -l fpga_build/yosys.log -D MOIRAI_BEHAV_RAM -p "read_verilog src/project.v src/moirai_sys.v src/moirai_core.v \
  src/moirai_tape.v src/moirai_ram.v src/moirai_host.v src/moirai_fifo.v; synth_ecp5 -top tt_um_moirai -json fpga_build/moirai.json"
nextpnr-ecp5 --85k --package CABGA381 --json fpga_build/moirai.json --freq ${FREQ:-24} --timing-allow-fail \
  --textcfg fpga_build/moirai.config -q -l fpga_build/nextpnr.log
echo "ECP5-85F: $(grep -E '^ +[0-9]+ +LUT4$' fpga_build/yosys.log | tail -1 | awk '{print $1}') LUT4, $(grep -E '^ +[0-9]+ +TRELLIS_FF$' fpga_build/yosys.log | tail -1 | awk '{print $1}') flip-flops"
grep "Max frequency" fpga_build/nextpnr.log | tail -1
