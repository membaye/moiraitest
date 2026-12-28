// Qi wireless charging: what a phone on a charging pad tells the pad, by loading the field in
// a biphase code at 2 kbit/s.  A packet is a preamble of ones, then bytes, each with a start
// bit, eight bits least significant first, an odd parity bit and a stop bit: a header that
// says what follows, the message, and a checksum, the XOR of them all.
// ch0 = how many bytes (header and message), then the bytes.  Parity and checksum are made here.
// Every bit starts with a change of the line and a 1 has another in the middle, which is the
// NRZI switch's job: a cell that starts with a change is its 0.
.pin Q 8
.equ H 15000                 // half a bit, 250 us at 60 MHz
qi:     ldi  r7, H
        ldi  r2, H
        shr  r2, 1           // half a cell
        ldi  r6, 0
        line 0
        pin  Q=0                         #40
pkt:    pop  r5, 0
        and  r5, 0xff
        add  r5, 1           // and the checksum
        ldi  r4, 0
        call r3, next
        nop                              #20
        setn 32
        out  Q, r6, nrzi hold            #r7 loop0   // sixteen ones
byte:   setn 10
        out  Q, r6, nrzi hold            #r7
        out  Q, r0, nrzi inv             #r7 loop1   // start bit, eight bits, parity
        out  Q, r6, nrzi hold            #r2         // the stop bit, a 1.  Half a cell into it
        sub  r5, 1
        jz   r5, last
        call r3, next                                // the next byte is made ready
last:   nop                              #r2
        out  Q, r6, nrzi hold            #r7
        jnz  r5, byte
        out  Q, r6, nrzi hold                        // the edge that ends the last bit
        setn 20
        nop                              #r7 loop0
        jmp  pkt
next:   teq  r5, 1           // r0 = the byte after this one, a start bit below it, its parity above
        mov  r0, r4
        jt   sum             // the last one is the checksum
        pop  r0, 0
        and  r0, 0xff
        xor  r4, r0
sum:    ldi  r1, 0xff
        par  r0, r1          // T: an odd number of ones
        shl  r0, 1
        jt   odd
        ldi  r1, 0x200
        or   r0, r1          // even: the parity bit makes it odd
odd:    jr   r3
