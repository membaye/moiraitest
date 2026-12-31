"""The cases of formal/late/late.py: a program, what stands around it, and what is expected.

  load    programs of fw/ and where they go: 'name[@address][,NAME=value...]+...'
  go      the threads the host starts, in order, each whenever it likes: 'name.label[:frame],...'
  env     formal/late/env/<env>.v, with par for its numbers and enum for the pins it has rules for
          (every other pin is free: any level in any cycle)
  lat     the latency (host register 1)
  far     a timer further off than this many cycles is only known to be far
  anyd    registers (0 to 31: frame * 8 + number) whose content is unknown and of which only this is assumed:
          every delay taken from one, as the instruction scales it, is longer than far plus the lag of that
          instruction.  The search reports the least such delay (delay_from, checked if given): the proof
          then holds for every bit time from there up, not for the one in the program text.
  hist    how many cycles of a ruled pin's history are remembered (the search says so if that is too few)
  loose   loop counters are unknown: a counted loop may end at any turn
  rec_k   the trace memory takes a thread's record within this many cycles (default 2; the cases say 8,
          but for the exact UART, which is the largest as it is)
  gap     the host's starts are at least this many cycles apart (default 64)
  expect  'proved' or 'late'.  The cases that expect 'late' are there to show that the search finds lateness
          where there is some, and how little it takes: each is its neighbour with one number changed.
  sim     cycles of each random run compared with Icarus Verilog; stay makes a pin keep its level longer.
          The runs together must execute every instruction the search did, less sim_miss of them.
SPDX-License-Identifier: Apache-2.0
"""
CASES = [
    dict(name='spi_target', what='fw/spi_target.s; SCK 4 cycles or more to the bit (15 MHz at 60 MHz), any duty cycle; CS 12 cycles of setup, hold and width; MOSI free',
         load='spi_target', go='spi_target.target', env='spi_target', par=0x0c0104, enum=[0, 3], covers=6, lat=6, hist=9, rec_k=8, sim=30000, stay={3: 400, 0: 8}),
    dict(name='spi_target_3', what='the same with SCK at 3 cycles to the bit', expect='late',
         load='spi_target', go='spi_target.target', env='spi_target', par=0x0c0103, enum=[0, 3], lat=6, hist=9, rec_k=8),
    dict(name='spi_target_cs', what='the same at 4 cycles with CS timing of 6 cycles', expect='late',
         load='spi_target', go='spi_target.target', env='spi_target', par=0x060104, enum=[0, 3], lat=6, hist=9, rec_k=8),
    dict(name='spi_target_lat5', what='the same at 4 cycles with latency 5', expect='late',
         load='spi_target', go='spi_target.target', env='spi_target', par=0x0c0104, enum=[0, 3], lat=5, hist=9, rec_k=8),
    dict(name='uart', what='fw/uart.s, both directions, at 52 cycles to the bit; RX free, the host free',
         load='uart,BIT=52', go='uart.uart', env='free', lat=15, far=51, sim=30000, worst=18),
    dict(name='uart_any', what='the same for every bit time of 18 cycles or more (3.3 Mbaud at 60 MHz): the bit time and the loop counters are unknown',
         load='uart,BIT=52', go='uart.uart', env='free', lat=15, far=1, loose=True, anyd=[7], delay_from=18, rec_k=8, sim=30000),
    dict(name='uart_lat14', what='the same with latency 14', expect='late',
         load='uart,BIT=52', go='uart.uart', env='free', lat=14, far=1, loose=True, anyd=[7], rec_k=8),
    dict(name='spi', what='fw/spi.s, the controller, for every half bit of 12 cycles or more; MISO free, the host free',
         load='spi', go='spi.spi', env='free', lat=11, far=1, anyd=[7], delay_from=12, rec_k=8, sim=30000),
    dict(name='spi_lat10', what='the same with latency 10', expect='late',
         load='spi', go='spi.spi', env='free', lat=10, far=1, anyd=[7], rec_k=8),
    dict(name='uart_spi', what='fw/uart.s and fw/spi.s together, the second started 24 cycles or more after the first, at latency 16, the largest there is', expect='late',
         load='uart,BIT=52+spi@64,HALF=16', go='uart.uart:0,spi.spi:1', env='free', lat=16, far=1, loose=True, anyd=[7, 15], gap=24, show=12),
]
