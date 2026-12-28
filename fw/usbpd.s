// USB Power Delivery, the conversation on the CC wire of a USB-C cable that settles who supplies what:
// biphase-mark code at 300 kbit/s, every four bits of the message sent as a five-bit symbol.  A message
// is a preamble of 64 alternating bits, a start of packet (Sync-1 three times, Sync-2), the header,
// the data objects, a CRC-32 and an end-of-packet symbol.
// ch0 = how many 16-bit words (the header is one, a data object two), then the words, low byte first.
//
// Two threads share the registers.  `pump` sends bits: the preamble and the start of packet by itself,
// and then, every ten cells, the symbol it finds in r1.  `pd` put it there a few cells earlier: a look
// in the symbol table for the next four bits of the message or of its CRC.  Neither waits for the other;
// they agree because both count the same clock.
// The CRC is the chip's: the message is run past the CRC unit on an internal wire as it comes from
// the host, before the first bit goes out.
.pin CC 8
.pin W 16                    // one end of an internal wire
.equ UI 100                  // a cell, half a bit: 300 kbit/s at 60 MHz
.equ MSG 16                  // where the message is kept in the data memory; the symbol table is below it
pd:     ldi  r7, UI
        ldi  r5, 1000        // a symbol: ten cells
        ldi  r6, 0
        ldi  r1, 0x04c1      // x^32 + x^26 + x^23 + ... + 1
        polyh r1
        ldi  r1, 0x1db7
        polyl r1
        line 0
        pin  CC=0
        seek r6              // the table: in the low byte the symbol for four bits, in the high byte
        ldi  r1, 0x1e1e
        tput r1                          #2
        ldi  r1, 0x1209
        tput r1                          #2
        ldi  r1, 0x0a14
        tput r1                          #2
        ldi  r1, 0x1a15
        tput r1                          #2
        ldi  r1, 0x140a
        tput r1                          #2
        ldi  r1, 0x160b
        tput r1                          #2
        ldi  r1, 0x0e0e
        tput r1                          #2
        ldi  r1, 0x1c0f
        tput r1                          #2
        ldi  r1, 0x0912
        tput r1                          #2
        ldi  r1, 0x1313
        tput r1                          #2
        ldi  r1, 0x0b16
        tput r1                          #2
        ldi  r1, 0x1b17
        tput r1                          #2
        ldi  r1, 0x151a
        tput r1                          #2
        ldi  r1, 0x171b
        tput r1                          #2
        ldi  r1, 0x0f1c
        tput r1                          #2
        ldi  r1, 0x1d1d
        tput r1                          #2
        nop                              #20
msg:    pop  r2, 0           // the next message: into the memory, and past the CRC unit
        and  r2, 0xff
        mov  r3, r2
        ldi  r1, MSG
        seek r1
        crc1                             #16
take:   pop  r0, 0
        and  r0, 0xff
        pop  r1, 0
        shl  r1, 8
        or   r0, r1
        tput r0                          #10
        setn 16
        out  W, r0, crc                  #2 loop0
        djnz r3, take
        shl  r2, 2           // four symbols to the word
        nop                              #20
        spin pump            // from this instant both count: the first symbol is due 84 bits from now
        setn 16
        nop                              #r5 loop0
        nop                              #r7
        nop                              #r7
        nop                              #r7
        nop                              #50   // in the middle of a cell, where the pump is asleep
        ldi  r3, MSG
data:   mov  r1, r2          // (four and a half cells before each symbol is wanted)
        and  r1, 3
        jnz  r1, same
        seek r3              // every fourth time: the next word of the message
        tget r4
        add  r3, 1
same:   mov  r1, r4
        and  r1, 15
        seek r1
        tget r1
        shr  r4, 4                       #r5
        djnz r2, data
        ldi  r1, 0xffff
        crchi r4             // the CRC is sent complemented, the top bit of the unit first
        xor  r4, r1
        call r3, top4
        ldi  r1, 0xffff
        crclo r4
        xor  r4, r1
        call r3, top4
        ldi  r1, 0x0d        // end of packet
        nop                              #r5
        nop                              #r7
        nop                              #r7
        nop                              #r7
        nop                              #r7
        nop                              #r7
        cut                              #50   // the pump has just made the edge that ends the last bit
        pin  CC=0            // if that edge left the line high: low again a cell later
        line 0
        setn 12
        nop                              #r7 loop0
        jmp  msg
top4:   ldi  r2, 4           // four symbols from the top of r4
t4:     mov  r1, r4
        shr  r1, 12
        seek r1
        tget r1
        shr  r1, 8           // the symbol for these four bits read the other way round
        shl  r4, 4                       #r5
        djnz r2, t4
        jr   r3

pump:   ldi  r3, 4           // (r3 is the pump's until the preamble is out; pd loads it after that)
pre:    ldi  r0, 0xaaaa      // the preamble: 0 1 0 1 ..., sixty-four bits
        setn 16
        out  CC, r6, nrzi hold           #r7   // every bit starts with a change,
        out  CC, r0, nrzi inv            #r7 loop1   // and a 1 has another in the middle
        djnz r3, pre
        ldi  r0, 0xe318      // Sync-1 (11000) three times, and the first bit of Sync-2 (10001)
        setn 16
        out  CC, r6, nrzi hold           #r7
        out  CC, r0, nrzi inv            #r7 loop1
        ldi  r0, 8
        setn 4
        out  CC, r6, nrzi hold           #r7
        out  CC, r0, nrzi inv            #r7 loop1
sym:    mov  r0, r1          // the symbol that is waiting
        setn 5
        out  CC, r6, nrzi hold           #r7
        out  CC, r0, nrzi inv            #r7 loop1
        jmp  sym
