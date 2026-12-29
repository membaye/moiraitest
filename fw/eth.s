// 10BASE-T.  Transmit: ch0 = length high, length low, frame.  Preamble and FCS are added.
// Or, with the frame in the data memory already (from address 0, two bytes to a half word, the way
// a received one lies there): ch2 = length high, length low.  Then nothing has to arrive while the
// frame is on the wire, and a frame that came in can go out again without leaving the chip.
// Receive: the frame with its FCS in the data memory, its length as a word on ch1,
// then sig 1 (FCS good) or sig 2 (bad).
.pin TXP 8                      // uo[0], with uo[1] as its complement
.pin TXN 9
.pin RX  8                      // ui[0], from a comparator
eth:    spin rx, 1
        spin txm, 2
tx:     ldi  r1, 0x04C1
        polyh r1
        ldi  r1, 0x1DB7
        polyl r1
        pin  TXP=0, TXN=0             #20
next:   pop  r5, 0
        pop  r4, 0
        and  r4, 0xff
        ldi  r3, 0xff00
        and  r5, r3
        or   r5, r4
        ldi  r3, 3
pre:    ldi  r0, 0x5555
        setn 16
        out  TXP, r0, inv hold pair   #3
        out  TXP, r0, pair            #3  loop1
        djnz r3, pre
        ldi  r0, 0xD555
        setn 16
        out  TXP, r0, inv hold pair   #3
        out  TXP, r0, pair            #3  loop1
        crc1
byte:   pop  r0, 0
        setn 8
        out  TXP, r0, inv hold pair   #3
        out  TXP, r0, pair crc        #3  loop1
        djnz r5, byte
        setn 32
        outc TXP, hold pair           #3
        outc TXP, inv pair            #3  loop1
        pin  TXP=1, TXN=0             #18   // end of frame
        pin  TXP=0, TXN=0             #96   // and the inter-frame gap
        nop                           #96
        nop                           #96
        nop                           #96
        nop                           #96
        nop                           #96
        jmp  next

// Transmit from the data memory.  A thread of its own in frame 2: its own CRC, its own place in the memory.
txm:    ldi  r1, 0x04C1
        polyh r1
        ldi  r1, 0x1DB7
        polyl r1
mnext:  ldi  r0, 0
        seek r0                       #8    // (a pause: what follows a length must not start behind)
        pop  r5, 0                         // (channel 2, as seen from frame 2)
        pop  r4, 0
        and  r4, 0xff
        ldi  r3, 0xff00
        and  r5, r3
        or   r5, r4
        ldi  r3, 3
mpre:   ldi  r0, 0x5555
        setn 16
        out  TXP, r0, inv hold pair   #3
        out  TXP, r0, pair            #3  loop1
        djnz r3, mpre
        ldi  r0, 0xD555
        setn 16
        out  TXP, r0, inv hold pair   #3
        out  TXP, r0, pair            #3  loop1
        crc1
mword:  tget r0                            // two bytes: the lower one goes first
        setn 8
        out  TXP, r0, inv hold pair   #3
        out  TXP, r0, pair crc        #3  loop1
        sub  r5, 1
        jz   r5, mfcs                      // an odd length ends here
        setn 8
        out  TXP, r0, inv hold pair   #3
        out  TXP, r0, pair crc        #3  loop1
        djnz r5, mword
mfcs:   setn 32
        outc TXP, hold pair           #3
        outc TXP, inv pair            #3  loop1
        pin  TXP=1, TXN=0             #18
        pin  TXP=0, TXN=0             #96
        nop                           #96
        nop                           #96
        nop                           #96
        nop                           #96
        nop                           #96
        jmp  mnext

// Receive.  Every bit has an edge in its middle, and the level after it is the bit.
// The frame goes into the data memory from address 0, two bytes to a half word,
// so a full-size frame fits and the host can fetch it at its own pace.
rx:     ldi  r1, 0x04C1
        polyh r1
        ldi  r1, 0x1DB7
        polyl r1
        ldi  r2, 0xD555
        ldi  r3, 0xC704               // CRC residue of a good frame
        ldi  r4, 0xDD7B
        nop                           #20
hunt:   nop                           @any RX
        in   RX, r0                   #4
        teq  r0, r2
        jnt  hunt
        crc1
        ldi  r7, 0                    // byte count
        seek r7
rbyte:  spin quiet
        setn 8
        nop                           @any RX
        in   RX, r0, crc              #4  loop1
        cut
        crchi r5                      // the end-of-frame pulse adds stray bits,
        crclo r6                      // so judge the CRC as of the last whole byte
        add  r7, 1
        mov  r1, r0                   // and keep an odd last byte out of their way
        spin quiet
        setn 8
        nop                           @any RX
        in   RX, r0, crc              #4  loop1
        cut
        crchi r5
        crclo r6
        add  r7, 1
        tput r0
        jmp  rbyte
quiet:  nop                           #72   // no byte in 12 bit times: frame over
        usurp over
over:   tbit r7, 0
        jnt  whole
        shr  r1, 8
        tput r1
whole:  pushw r7, 0                   // the length, on channel 1
        teq  r5, r3
        jnt  bad
        teq  r6, r4
        jnt  bad
        sig  1
        jmp  hunt
bad:    sig  2
        jmp  hunt
