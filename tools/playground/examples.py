# SPDX-License-Identifier: Apache-2.0
"""The playground's examples: (title, one line about it, language, source file, changes to the source, setup)."""

EXAMPLES = [
    dict(id='uart', title='UART, both ways at once', lang='asm', file='fw/uart.s', edits=[],
         about='Two threads share one chip: one sends the host\'s bytes, one listens. Here the output is wired back to the input, so what is sent comes home.',
         setup='''# One bit is 40 clock cycles here so that two bytes fit on the screen (521 is 115200 baud).
latency 8
cycles 1600
def BIT 40
start uart
host 0 at 100: "Hi"
link out8 in8
show TX=out8 RX=in8
'''),
    dict(id='ws2812', title='LED string, written in SystemVerilog', lang='sv', file='sv/ws2812.sv', edits=[],
         about='A testbench-style description compiled for the chip. Every bit is a pulse: long for 1, short for 0, exact to the cycle.',
         setup='''latency 12
cycles 1500
host 0: 0xA5 0x0F
'''),
    dict(id='race', title='Which baud rate is this? Four threads race', lang='asm', file='fw/autobaud.s',
         edits=[('.equ H0 6250', '.equ H0 480'), ('.equ H1 3125', '.equ H1 240'), ('.equ H2 1042', '.equ H2 80'), ('.equ H3 521', '.equ H3 40')],
         about='Four receivers listen to one line, each believing in a different speed. A framing error ends a belief; the first to read four clean bytes removes its rivals and carries on as the receiver.',
         setup='''# Speeds are scaled down to fit the screen: the four beliefs are 480, 240, 80 and 40 cycles a bit
# (channels 0 to 3).  The sender outside uses 80.  Change bit=80 to 40, 240 or 480 and run again:
# the bytes then arrive on another channel.
latency 8
cycles 9000
start judge
pin in8: 0=1
uart in8 bit=80 at=300: "The thread is spun."
show RX=in8
'''),
    dict(id='can', title='CAN: two nodes start in the same instant', lang='asm', file='fw/can.s', edits=[],
         about='The same transmit program runs twice, in two frames, on two pins tied to one open-drain wire. After a frame from outside, both start in the same cycle; the lower identifier wins bit by bit, the loser falls silent and sends again. A third thread receives everything and acknowledges.',
         setup='''latency 16
cycles 36000
od 0 1 2
tie 0 1 2
start tx_a frame 0
start tx_b frame 1 at 60
start rx_c frame 2 at 120
# A node outside the chip sends a frame first.  While it is on the wire, each of our two hosts hands
# its node a frame, a byte every 200 cycles: identifier << 5 in two bytes, the length, the data.
# Node A is given 0x65A, node B 0x659.  Both wait for the wire to fall quiet, and start together.
cansend 0 bit=120 at=1700: 0x7A5 1 2 3
host 0 at 2500 every 200: 0xCB 0x40 2 0x11 0x22
host 1 at 2600 every 200: 0xCB 0x20 2 0x33 0x44
can 0 bit=120
show BUS=0 A=d0 B=d1 C=d2
# First on screen: both nodes send their identifiers; at the tenth bit A sends 1, sees 0, and stops.
view 10650 12500
'''),
]


def load(root):
    import os
    out = []
    for e in EXAMPLES:
        src = open(os.path.join(root, e['file'])).read()
        for a, b in e['edits']:
            assert src.count(a) == 1, (e['id'], a)
            src = src.replace(a, b)
        out.append(dict(id=e['id'], title=e['title'], about=e['about'], lang=e['lang'], file=e['file'], src=src, setup=e['setup']))
    return out
