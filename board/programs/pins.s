// Bring-up, every pin both ways.  The host sends two bytes on channel 0:
// one for pins 8-13 (the outputs) and one for pads 0-7.  The chip drives both,
// reads back what the pads carry and what its inputs 8-15 see, and reports the two.
// Then it lets go of the pads, waits for one more byte (the board drives the pads
// meanwhile), reads them again and reports that.
.equ SETTLE 40                  // more than the latency plus four
pins:   pop  r0, 0
        outw 8, r0, 8
        pop  r0, 0
        outw 0, r0, 8    #SETTLE
        inw  0, r1, 8 msb
        push r1, 0
        inw  8, r1, 8 msb
        push r1, 0
        relw 0, 8
        pop  r0, 0
        inw  0, r1, 8 msb
        push r1, 0
        jmp  pins        #2
