// SPI controller at 10 MHz, mode 0.  Host sends: length, then that many bytes; what came back follows.
//
// fw/spi.s reads MISO at the end of each bit, so a bit has to last longer than the way round: an edge
// reaches the pin LAT cycles after its time and the answer is back in the history 4 cycles after that.
// This one does not wait for the answer.  It reads at the end of every bit all the same, and what it
// reads then is the answer to the bit LATE places back:
//
//     LATE = (LAT + 4 + HALF) / (2 * HALF)        with nothing left over, so that the read falls
//                                                  in the middle of the bit it reads
//
// With LAT = 11 and HALF = 3 that is 2.  So a byte goes to the host two bits into the next one, and
// after the last byte two more reads are made with the clock at rest; the same when the host has not
// sent the next byte yet, since the delay is in time and not in bits.  Four instructions to a bit of
// six cycles: the two cycles to spare pay for the work between bytes.
.pin SCK  0
.pin MOSI 1
.pin MISO 2
.pin CS   3
.equ HALF 3                     // 10 MHz at 60 MHz
.equ BIT  6                     // two halves
.equ LATE 2                     // see above; the host sets LAT to match
.equ REST 6                     // 8 - LATE
spif:   pin  CS=1, SCK=0 #BIT     // the lines at rest for a moment, even if the host has sent everything already
next:   pop  r2, 0
        and  r2, 0xff
        pin  CS=0        #HALF
first:  pop  r0, 0                // waits for the host if it has to: nothing is on its way back
        setn LATE                 // the first bits of this byte: no answer to pass on yet
        out  MOSI, r0, msb
        pin  SCK=0       #HALF
        pin  SCK=1       #HALF
        in   MISO, r1, msb     loop3
        jmp  rest
more:   jempty 0, wait            // the host is behind: the clock is going to stop
        pop  r0, 0
        setn LATE                 // the first bits of a byte bring the last bits of the answer before
        out  MOSI, r0, msb
        pin  SCK=0       #HALF
        pin  SCK=1       #HALF
        in   MISO, r1, msb     loop3
        push r1, 0
rest:   setn REST
        out  MOSI, r0, msb
        pin  SCK=0       #HALF
        pin  SCK=1       #HALF
        in   MISO, r1, msb     loop3
        djnz r2, more
        pin  SCK=0       #BIT     // the clock stops; the last answer is still on its way
        setn LATE
        in   MISO, r1, msb  #BIT  loop0
        push r1, 0
        pin  CS=1        #HALF
        jmp  next
wait:   pin  SCK=0       #BIT     // the same two reads with the clock at rest, then wait for the byte
        setn LATE
        in   MISO, r1, msb  #BIT  loop0
        push r1, 0
        jmp  first
