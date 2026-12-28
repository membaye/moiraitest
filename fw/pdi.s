// PDI, the two-wire programming and debug interface of AVR XMEGA microcontrollers, as the
// programmer.  A clock that never stops, and on the data line frames like a UART's but in
// step with the clock: a start bit, eight bits least significant first, an even parity bit
// and two stop bits.  Data changes on the falling clock and is taken on the rising one.
// ch0 = the bytes to send (instructions and their operands).  While there is nothing to
// send the clock keeps running with the data line high, which is what keeps the interface
// of the target enabled.
.pin CLK 8
.pin DAT 9
.equ HALF 30                 // 1 MHz at 60 MHz
.equ PRE 2                   // PRE + REST = HALF: the low half of an idle clock period is cut in
.equ REST 28                 // two, and between the parts the next byte, if any, is made ready
pdi:    pin  CLK=1, DAT=1                #40
idle:   pin  CLK=0                       #PRE
        ldi  r2, 0
        pop  r0, 0, try      // anything to send?
        jnt  none
        and  r0, 0xff
        ldi  r1, 0xff
        par  r0, r1          // T: an odd number of ones
        shl  r0, 1           // the start bit below the byte,
        ldi  r1, 0x0c00      // two stop bits above it,
        jnt  even
        ldi  r1, 0x0e00      // and the parity bit that makes the number of ones even
even:   or   r0, r1
        ldi  r2, 12
none:   nop                              #REST
        pin  CLK=1                       #HALF
        jz   r2, idle
bit:    pin  CLK=0
        out  DAT, r0                     #HALF
        pin  CLK=1                       #HALF
        djnz r2, bit
        jmp  idle
