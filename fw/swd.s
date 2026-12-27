// SWD (ARM Serial Wire Debug) host, 1 MHz.
// The host sends 0 for the line reset and the switch from JTAG to SWD, or a
// request byte as it goes over the wire (0xA5 reads the ID register).  After a
// write request come the 32 data bits as four bytes, low byte first.
// Back come the three ACK bits as a byte (1 OK, 2 wait, 4 fault, 7 nobody
// there); after a read that was OK, the data as two words, low first, and a
// byte that is 1 if the parity was right.
//
// The target changes the data line on a rising clock edge.  The line is read
// at the instant the next rising edge is written, which is LAT cycles before
// that edge reaches the pin: the last moment the bit is certain to be there.
.pin SWCLK 0
.pin SWDIO 1
.equ H 30                       // half a clock period
swd:    ldi  r7, H
        pin  SWCLK=0, SWDIO=1
next:   pop  r5, 0
        and  r5, 0xff
        jnz  r5, req
        pin  SWDIO=1                    // more than 50 clocks with the line high: reset
        ldi  r3, 56
        call r4, clk
        ldi  r0, 0xe79e                 // leave JTAG
        ldi  r3, 16
        call r4, put
        pin  SWDIO=1
        ldi  r3, 56
        call r4, clk
idle:   pin  SWDIO=0
        ldi  r3, 8
        call r4, clk
        jmp  next
req:    nop              #r7            // the clock rests low between packets: time to have read the command
        tbit r5, 2
        jt   rd
        pop  r1, 0                      // a write: the data, and its parity, before anything moves
        and  r1, 0xff
        pop  r0, 0
        shl  r0, 8
        or   r1, r0
        pop  r2, 0
        and  r2, 0xff
        pop  r0, 0
        shl  r0, 8
        or   r2, r0
        ldi  r0, 0xffff                 // the parity bit waits in bit 8 of r5, above the request
        par  r1, r0
        jnt  p1
        xor  r5, 256
p1:     par  r2, r0
        jnt  p2
        xor  r5, 256
p2:     nop              #r7            // all that took a while: start on a fresh instant
        call r6, head
        ldi  r3, 1                      // the line changes hands again
        call r4, clk
        mov  r0, r1
        ldi  r3, 16
        call r4, put
        mov  r0, r2
        ldi  r3, 16
        call r4, put
        mov  r0, r5
        shr  r0, 8
        ldi  r3, 1
        call r4, put
        jmp  idle
rd:     call r6, head
        ldi  r3, 16
        call r4, get
        mov  r1, r0
        ldi  r3, 16
        call r4, get
        mov  r2, r0
        ldi  r3, 1
        call r4, get                    // parity, in the top bit
        mov  r6, r0
        ldi  r3, 1                      // the line changes hands
        call r4, clk
        pin  SWDIO=0
        ldi  r3, 2
        call r4, clk
        pushw r1, 0                     // the line is idle: now there is time to count
        pushw r2, 0
        shr  r6, 15
        ldi  r0, 0xffff
        par  r1, r0
        jnt  q1
        xor  r6, 1
q1:     par  r2, r0
        jnt  q2
        xor  r6, 1
q2:     xor  r6, 1                      // 1 = the parity bit was right
        push r6, 0       #r7
        jmp  idle
// The request in r5, the turnaround, the three ACK bits to the host.  Returns
// only if the target said OK.
head:   mov  r0, r5
        ldi  r3, 8
        call r4, put
        pin  SWDIO=z
        ldi  r3, 1
        call r4, clk
        ldi  r3, 3
        call r4, get
        shr  r0, 13
        push r0, 0
        teq  r0, 1
        jnt  fail
        jr   r6
fail:   ldi  r3, 1
        call r4, clk
        jmp  idle
clk:    pin  SWCLK=0     #r7
        pin  SWCLK=1     #r7
        djnz r3, clk
        jr   r4
put:    out  SWDIO, r0
        pin  SWCLK=0     #r7
        pin  SWCLK=1     #r7
        djnz r3, put
        jr   r4
get:    pin  SWCLK=0     #r7
        in   SWDIO, r0
        pin  SWCLK=1     #r7
        djnz r3, get
        jr   r4
