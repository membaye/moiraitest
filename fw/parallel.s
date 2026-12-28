// A parallel port: eight data lines and a strobe.  Each byte from the host is put on pins
// 0 to 7 by one instruction (outw), and the strobe rises when the lines have settled.
// ch0 = the bytes.
.pin D0 0
.pin STB 8
.equ HALF 6                  // half a strobe period: 5 MHz at 60 MHz
par:    pin  STB=0                       #20
next:   pop  r0, 0
        outw D0, r0, 8 hold              #HALF
        pin  STB=1                       #HALF
        pin  STB=0
        jmp  next
