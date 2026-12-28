// S/PDIF (IEC 60958), digital audio on one wire: biphase-mark code, two cells to the bit, a
// cell ten clock cycles (CELL).  A subframe is a preamble that breaks the code on
// purpose (B at the start of a block of 192 frames, M for the other left subframes, W for
// the right ones), four auxiliary bits, twenty audio bits least significant first, the
// validity, user and channel-status bits, and a parity bit.
// ch0 = 16-bit samples, low byte first, left then right; they go into the top sixteen audio bits.
// The host has to keep up, four bytes to the frame: the stream waits where a sample is missing.
// Biphase-mark through the NRZI switch: a cell that begins with a change is NRZI's 0.  So
// every bit is two `out`: a 0, then the bit inverted.
.pin SP 8
.equ CELL 10                 // 6 Mbit/s of cells: a sample rate of 46,875 Hz at 60 MHz
.equ BLOCK 192               // frames to a block
spdif:  ldi  r7, CELL
        ldi  r6, 0                       // a register of zeros: the change that starts every bit
        ldi  r5, 0                       // frame number in the block
        ldi  r4, 0xffff
        ldi  r3, 0                       // 0 = a left subframe
        ldi  r1, 0xc6                    // B as NRZI cells, first cell in bit 0: 0 1 1 0 0 0 1 1
        line 0
        pin  SP=0                        #40
        pop  r0, 0                       // the stream starts when the first sample has come
        and  r0, 0xff
        pop  r2, 0
        shl  r2, 8
        or   r0, r2
        par  r0, r4                                  #8
        setn 8
        out  SP, r1, nrzi                #r7 loop0
        jmp  aux
sub:    setn 8
        out  SP, r1, nrzi                #r7 loop0   // the preamble
        pop  r0, 0                                   // (while it is on the wire: the sample)
        and  r0, 0xff                                // a pop fills both halves of the register
        pop  r2, 0
        shl  r2, 8
        or   r0, r2
        par  r0, r4                      // T = its parity; everything else in the subframe is 0
aux:    ldi  r2, 0xaaaa                  // a 0 in cells: change, then no change
        setn 16
        out  SP, r2, nrzi                #r7 loop0   // aux and the four low audio bits: eight zeros
        jb0  r3, wasr                                // (and here: which preamble comes next)
        ldi  r3, 1
        ldi  r1, 0x96                    // W for a right subframe: 0 1 1 0 1 0 0 1
        jmp  smp
wasr:   ldi  r3, 0
        ldi  r1, 0x36                    // M for a left one: 0 1 1 0 1 1 0 0
        add  r5, 1
smp:    setn 16
        out  SP, r6, nrzi hold           #r7         // sixteen bits of sample: a change,
        out  SP, r0, nrzi inv            #r7 loop1   // and another in mid-bit for a 1
        ldi  r2, 0xaaaa
        setn 6
        out  SP, r2, nrzi                #r7 loop0   // validity, user, channel status: zeros
        jb0  r3, par                                 // (the left subframe after the last frame of a
        sub  r5, BLOCK                               //  block starts the next block, with B)
        jnz  r5, nob
        ldi  r1, 0xc6
        jmp  par
nob:    add  r5, BLOCK
par:    out  SP, r6, nrzi hold           #r7         // the parity bit
        jt   odd
        out  SP, r4, nrzi hold           #r7         // even so far: a 0
        jmp  sub
odd:    out  SP, r6, nrzi hold           #r7         // a 1
        jmp  sub
