// An SD card's command line, both ends: the host that sends commands, and a card that answers.
// Two threads in two frames, each with its own registers and its own CRC unit, meet on two pads:
// the host drives the clock and, for 48 bits, the command line; the card watches the clock, checks
// the command's CRC-7 as the bits arrive, and answers on the same line two clocks later.  Bits
// change while the clock is low and are taken on its rising edge, most significant first.
// A command is a start bit (0), a 1 for "from the host", six bits of command number, 32 of argument,
// the CRC-7 of all that and an end bit (1).  A response is the same with a 0 for "from the card".
// ch0 = six bytes for each command: 1 if an answer is expected, 0x40 + the command number, the argument.
// ch0 back = the 48 bits of each answer, as three words.
// The card knows four commands, enough to be woken up: GO_IDLE_STATE (0, no answer), SEND_IF_COND
// (8, answers with the argument), APP_CMD (55, answers with its status) and SD_SEND_OP_COND (41,
// answers with its operating conditions, no CRC).  A command whose CRC is wrong gets no answer.
.pin CMD 0
.pin CLK 1
.equ HALF 40                 // 750 kHz at 60 MHz
.equ REST 39                 // HALF - 1

// ---------------------------------------------------------------- the host (frame 0)
host:   ldi  r1, 0x1200      // x^7 + x^3 + 1
        polyh r1
        ldi  r1, 0
        polyl r1
        pin  CLK=0, CMD=z
        spin card, 1         // the card lives in frame 1
        nop                              #40
next:   pop  r6, 0           // bit 0: an answer is expected
        pop  r0, 0
        shl  r0, 8
        pop  r1, 0
        and  r1, 0xff
        or   r0, r1          // start bit, direction, number, eight bits of argument
        pop  r1, 0
        shl  r1, 8
        pop  r2, 0
        and  r2, 0xff
        or   r1, r2          // sixteen more
        pop  r2, 0           // and the last eight, in the top half
        crc0                             #20
        setn 16
        call r5, bits
        mov  r0, r1
        setn 16
        call r5, bits
        mov  r0, r2
        setn 8
        call r5, bits
        setn 7               // the CRC
        pin  CLK=0
        outc CMD                         #HALF
        pin  CLK=1                       #REST
        nop                              #1 loop3
        pin  CLK=0
        pin  CMD=1                       #HALF     // end bit
        pin  CLK=1                       #HALF
        pin  CLK=0, CMD=z                #HALF
        jb0  r6, listen
        jmp  rest
listen: ldi  r4, 64          // the answer starts within 64 clocks, or not at all
look:   pin  CLK=1
        in   CMD, r0, hold               #HALF     // T = the line at the rising edge
        pin  CLK=0                       #HALF
        jnt  got             // a start bit
        djnz r4, look
        jmp  rest
got:    ldi  r0, 0
        setn 15              // 47 more bits: fifteen, sixteen, sixteen
        call r5, take
        pushw r0, 0
        setn 16
        call r5, take
        pushw r0, 0
        setn 16
        call r5, take
        pushw r0, 0
rest:   setn 8               // eight clocks with nothing on the line
        pin  CLK=1                       #HALF
        pin  CLK=0                       #HALF loop1
        jmp  next
bits:   pin  CLK=0           // the top bits of r0, as many as the loop counter says, into the CRC as well
        out  CMD, r0, msb crc            #HALF
        pin  CLK=1                       #REST
        nop                              #1 loop3
        jr   r5
take:   pin  CLK=1           // bits from the line into r0
        in   CMD, r0, msb                #HALF
        pin  CLK=0                       #REST
        nop                              #1 loop3
        jr   r5

// ---------------------------------------------------------------- the card (frame 1)
card:   ldi  r1, 0x1200
        polyh r1
        ldi  r1, 0
        polyl r1
idle:   nop                              @pos CLK
        in   CMD, r0, hold
        jt   idle            // the line is at rest
        crc0
        ldi  r0, 0
        setn 7               // direction and command number
        nop                              @pos CLK
        in   CMD, r0, msb crc            loop1
        setn 16              // the argument
        nop                              @pos CLK
        in   CMD, r1, msb crc            loop1
        setn 16
        nop                              @pos CLK
        in   CMD, r2, msb crc            loop1
        sett 0
        setn 7               // the CRC, compared bit by bit with what the unit has made of the 39 bits
        nop                              @pos CLK
        inc  CMD                         loop1
        jt   idle            // a wrong CRC: no answer
        and  r0, 63
        jz   r0, idle        // GO_IDLE_STATE has none either
        nop                              @neg CLK    // the end bit goes by, and two clocks more
        nop                              @neg CLK
        nop                              @neg CLK
        crc0
        teq  r0, 41
        jt   opcond
        teq  r0, 8
        jt   answer          // SEND_IF_COND: the argument comes back as it is
        ldi  r1, 0           // anything else: the card's status, ready and expecting an application command
        ldi  r2, 0x0120
answer: shl  r0, 8           // 0, 0 and the command number, in the top half
        setn 8
        out  CMD, r0, msb crc            @neg CLK loop0
        setn 16
        out  CMD, r1, msb crc            @neg CLK loop0
        setn 16
        out  CMD, r2, msb crc            @neg CLK loop0
        setn 7
        outc CMD                         @neg CLK loop0
        jmp  done
opcond: ldi  r0, 0x3f00      // operating conditions: the number field and the CRC field are all ones
        ldi  r1, 0xc0ff      // powered up, high capacity, 2.7 to 3.6 V
        ldi  r2, 0x8000
        ldi  r3, 0xfe00
        setn 8
        out  CMD, r0, msb                @neg CLK loop0
        setn 16
        out  CMD, r1, msb                @neg CLK loop0
        setn 16
        out  CMD, r2, msb                @neg CLK loop0
        setn 7
        out  CMD, r3, msb                @neg CLK loop0
done:   pin  CMD=1                       @neg CLK    // end bit
        pin  CMD=z
        jmp  idle
