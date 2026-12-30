// Bring-up, time: a square wave on pin 8 (uo[0]), HALF cycles high and HALF low.
// With HALF = 30000 it is 1 kHz when the clock is 60 MHz, to the cycle.
.equ HALF 30000
wave:   ldi  r7, HALF
w:      pin  8=1         #r7
        pin  8=0         #r7
        jmp  w
