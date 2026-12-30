# SPDX-License-Identifier: Apache-2.0
# Made by tools/mkimage.py from the sources named below.  Do not edit: change the source and run it again.
IMAGES = {
    # board/programs/echo.s: 4 words, alone needs latency >= 3
    'echo': ({'echo': 0}, (
        0x80000000, 0x40004201, 0x80020000, 0x30080000,
    )),
    # board/programs/pins.s: 13 words, alone needs latency >= 8
    'pins': ({'pins': 0}, (
        0x80000000, 0xe0004008, 0x80000000, 0xe0a00008, 0xe00000e8, 0x80021000, 0xe00040e8, 0x80021000,
        0xe000001a, 0x80000000, 0xe00000e8, 0x80021000, 0x30080000,
    )),
    # board/programs/wave.s: 4 words, alone needs latency >= 5
    'wave': ({'wave': 0, 'w': 1}, (
        0x57007530, 0x021c3028, 0x021c3008, 0x30000001,
    )),
    # board/programs/chase.s: 11 words, alone needs latency >= 7
    'chase': ({'chase': 0, 'turn': 2, 'same': 7, 'wait': 8}, (
        0x5700ea60, 0x50000001, 0xe0004018, 0x40018201, 0x4002c206, 0x30020007, 0x50000001, 0x56000041,
        0xf21c0000, 0x30010c08, 0x30000002,
    )),
    # fw/flash.s: 50 words, alone needs latency >= 8
    'flash': ({'flash': 0, 'quiet': 12, 'watch': 14, 'read': 16, 'data': 27, 'odd': 32, 'rdid': 38, 'rdsr': 47}, (
        0x060c3042, 0x6000000e, 0x94000006, 0x240108c0, 0x200008c0, 0x4000c67f, 0x40024601, 0x3001c010,
        0x4002464f, 0x3001c026, 0x40024602, 0x3001c02f, 0xf40c0000, 0x30000000, 0xf40c0000, 0x70010200,
        0x94000017, 0x240108c0, 0x200008c0, 0x4000c7ff, 0xf0008400, 0xf000c000, 0x40000c00, 0x40018e08,
        0x9400000f, 0x20000940, 0x3001c020, 0x14011040, 0x10001040, 0xf000c000, 0x9400000f, 0x3000001b,
        0x90000007, 0x140111c0, 0x100011c0, 0xf000c000, 0x9400000f, 0x3000001b, 0x5000c220, 0x9400000f,
        0x14011040, 0x10001040, 0x50001500, 0x94000007, 0x14011040, 0x10001040, 0x3000000c, 0xf4000000,
        0x00003002, 0x3000000c,
    )),
    # fw/eeprom.s: 51 words, alone needs latency >= 12
    'eeprom': ({'ee': 0, 'idle': 2, 'start': 4, 'watch': 5, 'body': 11, 'write': 25, 'read': 34, 'done': 45, 'byte': 46}, (
        0x00003041, 0x54000000, 0xf6040000, 0x30018002, 0x6000000b, 0xf8040000, 0x30018005, 0x70000000,
        0x00003041, 0x30018204, 0x30000002, 0xfc000000, 0x30034c2e, 0x40000400, 0x4001c601, 0x40024650,
        0x3002002d, 0x04003001, 0x4602c200, 0x3001c022, 0x00003041, 0x30034c2e, 0x40001000, 0x04003001,
        0xf6000000, 0x00003041, 0x30034c2e, 0xf0009000, 0xf0010000, 0x40005201, 0x4000d2ff, 0x04003001,
        0xf6000000, 0x30000019, 0xf0009000, 0xf000c000, 0x40018208, 0x40005201, 0x4000d2ff, 0x90000008,
        0x14000840, 0x06023060, 0x04003041, 0x260008c0, 0x30020022, 0xfe000000, 0x90000008, 0xf4000000,
        0x26020840, 0x4000c2ff, 0x30038c00,
    )),
}
