// Bring-up, something to look at: pins 8-13 are segments a-f of the demo board's display,
// the six round the outside.  One lit segment goes round, a step every STEPS milliseconds
// (65 ms: fifteen steps a second at 60 MHz).
.equ MS 60000
.equ STEPS 65
chase:  ldi  r7, MS
        ldi  r0, 1
turn:   outw 8, r0, 8 hold
        shl  r0, 1              // the next one, worked out while this one shows
        tbit r0, 6
        jnt  same
        ldi  r0, 1
same:   ldi  r6, STEPS
wait:   nop              #r7
        djnz r6, wait
        jmp  turn
