// Quad SPI flash, fast read with four data lines (command 6Bh), at 10 MHz: 40 Mbit/s of data.
// Host sends: count, then three address bytes.  Reply: that many bytes.
//
// A clock period is six cycles and the way out to the pin and back is fifteen (latency 11, and four
// in), so what is read at a falling edge is what the flash put out three falling edges earlier.
// Three clocks go by before the first read, and three more than the data needs are sent in all;
// a flash does not mind being clocked on.  The delays are numbers, not a register: a thread that
// waits by a number and is already behind runs straight on.
.pin IO  0                      // IO0..IO3 are pins 0..3
.pin SCK 4
.pin CS  5
.equ HALF 3
qspi:   pin  CS=1, SCK=0
        relw IO, 4
next:   pop  r5, 0
        and  r5, 0xff
        pin  CS=0        #HALF
        ldi  r0, 0x6B00
        call r6, send
        ldi  r4, 3
adr:    pop  r0, 0
        call r6, send
        djnz r4, adr
        relw IO, 4       #6
        setn 8                    // eight dummy clocks
        pin  SCK=0       #HALF
        pin  SCK=1       #HALF loop1
        setn 3                    // and three whose data is still on its way when the next edge falls
        pin  SCK=0       #HALF    // (the flash puts out four bits on each falling edge)
        pin  SCK=1       #HALF loop1
byte:   inw  IO, r1, 4 msb        // the upper half of a byte,
        pin  SCK=0       #HALF
        pin  SCK=1       #HALF
        inw  IO, r1, 4 msb        // the lower
        push r1, 0
        pin  SCK=0       #HALF
        pin  SCK=1
        djnz r5, byte    #HALF
        pin  SCK=0       #HALF
        pin  CS=1        #HALF
        jmp  next
send:   setn 8                    // one byte from the top of r0, on IO0
        nop              #6       // (the clock rests for a period while the next byte is fetched)
        out  IO, r0, msb
        pin  SCK=0       #HALF
        pin  SCK=1       #HALF
        nop                   loop3
        jr   r6
