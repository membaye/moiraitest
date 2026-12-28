// Maple bus, the wire between a Dreamcast and its controllers: two lines that take turns at
// being clock and data, 2 Mbit/s.  For the first bit of a pair line B carries the bit and
// line A falls to clock it; for the second, A carries the bit and B falls.  A frame is a
// start pattern (A low, four pulses on B), the bytes most significant bit first, a checksum
// (the XOR of the bytes) and an end pattern (B low, two pulses on A).
// ch0 = how many bytes, then the bytes: the count of data words, the sender's and the
// receiver's addresses, the command, the data.  The checksum is made here.
.pin A 8
.pin B 9
.equ STEP 15                 // a quarter of a bit pair: 250 ns at 60 MHz
.equ PRE 2                   // PRE + REST = STEP: one step is cut in two, and between
.equ REST 13                 // the halves the next byte is made ready
maple:  pin  A=1, B=1                    #40
frame:  pop  r5, 0
        and  r5, 0xff
        add  r5, 1           // and the checksum
        pop  r2, 0           // the first byte
        mov  r4, r2
        and  r4, 0xff                    #20   // r4: the XOR of the bytes so far
        pin  A=0                         #STEP
        setn 4
        pin  B=0                         #STEP
        pin  B=1                         #STEP loop1
        pin  A=1                         #STEP
byte:   mov  r0, r2
        ldi  r3, 3
        out  B, r0, msb      // B takes the bit (it was the clock, and low), A goes high to be the clock
        pin  A=1                         #STEP
        pin  A=0                         #PRE
        sub  r5, 1           // what comes after this byte?
        jz   r5, ready       // nothing: this is the checksum
        teq  r5, 1
        mov  r2, r4
        shl  r2, 8
        jt   ready           // the checksum
        pop  r2, 0           // or another byte
        mov  r1, r2
        and  r1, 0xff
        xor  r4, r1
ready:  nop                              #REST
        out  A, r0, msb      // and the other way round: A the bit, B the clock
        pin  B=1                         #STEP
        pin  B=0                         #STEP
pair:   out  B, r0, msb
        pin  A=1                         #STEP
        pin  A=0                         #STEP
        out  A, r0, msb
        pin  B=1                         #STEP
        pin  B=0                         #STEP
        djnz r3, pair
        jnz  r5, byte
        pin  A=1                         #STEP
        pin  A=0                         #STEP
        pin  A=1                         #STEP
        pin  A=0                         #STEP
        pin  A=1                         #STEP
        pin  B=1                         #60
        jmp  frame
