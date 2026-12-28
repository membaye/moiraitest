// FlexRay, the 10 Mbit/s bus of car chassis electronics: six clock cycles to the bit.
// A frame on the wire is a transmission start sequence (some bits low), a frame start bit, then
// bytes most significant bit first, each behind a byte start sequence (1, 0): five of header, the
// payload, three of CRC; and a frame end sequence (0, 1).
// ch0 = how many bytes (header and payload), then the bytes.  The header carries its own 11-bit CRC,
// which a FlexRay node is configured with rather than computes; the 24-bit frame CRC is the chip's.
//
// That CRC starts from 0xFEDCBA on channel A, and the chip's CRC unit starts from all zeros or all
// ones.  So the unit is first fed 24 bits on an internal wire, chosen so that they leave it at
// 0xFEDCBA: 0x1624BB (for channel B's 0xABCDEF they would be 0x67D13F).
.pin TX 8
.pin W 16                    // one end of an internal wire
.equ BIT 6                   // 10 Mbit/s at 60 MHz
.equ LEADH 0x1624
.equ LEADL 0xbb00
flexray: ldi r1, 0x5d6d      // x^24 + x^22 + x^20 + x^19 + x^18 + x^16 + x^14 + x^13 + x^11 + x^10 + x^8 + x^7 + x^6 + x^3 + x + 1
        polyh r1
        ldi  r1, 0xcb00
        polyl r1
        ldi  r6, 0
        pin  TX=1                        #20
frame:  pop  r5, 0           // into the memory first: the host is slower than the bus
        and  r5, 0xff
        mov  r4, r5
        seek r6
take:   pop  r0, 0
        tput r0                          #4
        djnz r4, take
        crc0
        ldi  r0, LEADH
        setn 16
        out  W, r0, msb crc              #2 loop0
        ldi  r0, LEADL
        setn 8
        out  W, r0, msb crc              #2 loop0
        seek r6
        pin  TX=0                        #36   // transmission start sequence: six bits low
        pin  TX=1                        #BIT  // frame start sequence
byte:   tget r0
        pin  TX=1                        #BIT  // byte start sequence
        pin  TX=0                        #BIT
        setn 8
        out  TX, r0, msb crc             #BIT loop0
        djnz r5, byte
        ldi  r5, 3
crc:    pin  TX=1                        #BIT
        pin  TX=0                        #BIT
        setn 8
        outc TX                          #BIT loop0
        djnz r5, crc
        pin  TX=0                        #BIT  // frame end sequence
        pin  TX=1                        #60
        setn 20
        nop                              #60 loop0
        jmp  frame
