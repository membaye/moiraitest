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
    dict(id='usbpd', title='USB Power Delivery: two threads that never speak', lang='asm', file='fw/usbpd.s', edits=[],
         about='A USB-C source offers 5 V and 9 V on the CC wire. One thread pumps bits in biphase-mark code; the other looks up the next five-bit symbol in a table and leaves it in a register a few cells before the pump comes for it. They agree because both count the same clock. The CRC-32 at the end is the chip\'s own.',
         setup='''latency 16
cycles 50000
start pd
# The message: how many 16-bit words, then the header and two power offers (5 V 3 A, 9 V 3 A), low byte first.
host 0 at 300: 5 97 33 44 145 1 8 44 209 2 0
show CC=out8
# First on screen: the end of the preamble (0 1 0 1 ...), the start-of-packet symbols, the header.
view 12000 22000
'''),
    dict(id='flexray', title='FlexRay at 10 Mbit/s: six cycles to the bit', lang='asm', file='fw/flexray.s', edits=[],
         about='A frame of the car chassis bus at full speed: start sequences, a byte start sequence before every byte, and a 24-bit CRC from the chip\'s CRC unit, which is first walked to FlexRay\'s start value by 24 bits sent down an internal wire.',
         setup='''latency 12
cycles 1300
start flexray
# How many bytes, then five of header (frame 0x123, two words, its own CRC) and four of payload.
host 0 at 100: 9 57 35 5 131 5 222 173 190 239
show TX=out8
'''),
    dict(id='dht22', title='A humidity sensor, emulated: the chip answers a reader', lang='sv', file='sv/dht22.sv',
         edits=[('localparam int US = 60;', 'localparam int US = 1; ')],
         about='The chip plays an AM2302 (DHT22) on one open-drain wire. It waits for the reader to pull the line low and let go, then answers with 40 bits, a long or a short high for each: 65.2 % humidity, 35.1 degrees, and their checksum, which it adds up itself. (One microsecond is one clock cycle here, so that the answer fits the screen; on a board it is 60.)',
         setup='''latency 12
cycles 6500
# The two readings in tenths, high byte first: 652 and 351.
host 0 at 20: 0x02 0x8c 0x01 0x5f
# The reader outside: the line low from cycle 200 to 1100.
pin 0: 0=1 200=0 1100=1
show SDA=0
'''),
    dict(id='sdcard', title='An SD card and its host, both on the chip', lang='asm', file='fw/sdcard.s', edits=[],
         about='Two threads in two frames, each with its own registers and CRC unit, share two pads. The host thread clocks out commands; the card thread checks every command\'s CRC-7 as the bits arrive and answers on the same line two clocks later. Here the host asks the card for its interface condition, and gets its argument back.',
         setup='''latency 16
cycles 20000
od 0
start host
# Six bytes a command: 1 if an answer is expected, 0x40 + the command number, four of argument.
# GO_IDLE_STATE (no answer), then SEND_IF_COND with 0x1AA.
host 0 at 200: 0 0x40 0 0 0 0
host 0 at 9500: 1 0x48 0 0 0x01 0xaa
show CMD=0 CLK=1
# First on screen: the end of the second command and the card's answer.
view 13000 18500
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
