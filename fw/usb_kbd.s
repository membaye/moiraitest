// A USB keyboard: fw/usb_fs.s with an interrupt endpoint.  12 Mbit/s, five clock cycles to the bit.
//
// It answers a host by itself: SETUP, IN and OUT on endpoint 0, the standard requests of
// enumeration (GET_DESCRIPTOR, also of the HID report descriptor, SET_ADDRESS, SET_CONFIGURATION,
// SET_IDLE and SET_PROTOCOL), with the descriptors in data memory where the host computer of the
// board put them; IN on endpoint 0x81, where the host asks for key reports; and SET_REPORT, with
// which the host sets the keyboard's lamps: a control transfer whose data comes from the host.
// Start `usb` in frame 2, latency 16.  ch0 = key reports to the chip, eight bytes each (modifiers,
// 0, up to six keys).  ch1 = the lamps, from the chip: a byte each time the host sets them.
//
//   bus   one thread reads every packet and answers it.  Two instructions to the bit:
//         `in ... #r7 sync` samples, feeds NRZI, the run of ones and the CRC, and re-centres the
//         bit clock on every edge of the line; `jrun` drops a stuffed bit.  The PID is not
//         compared with anything: each of its bits is a branch, so after its last bit the
//         thread stands in the code for that kind of packet.  The answer starts 5.2 bit times
//         after the end of packet (a device has 6.5): a handshake, or data straight from memory.
//   rd    a data packet ends when the host says so.  So a child reads it, and the bus thread
//         waits for the end of packet (both lines low: pin SE0) and cuts the child off.
//   kbd   takes a report from the board's computer, puts it in memory and says so (g6); when the
//         host has fetched and acknowledged it, takes the next.  Until then the host is told NAK.
//   ctl   the requests themselves.  Slow on purpose: it lets forty cycles pass after almost
//         every instruction, so that the bus thread always finds a free cycle.  The host is
//         told NAK until the answer is ready, which is what NAK is for.
// A bus reset (both lines low for a long time) starts like a packet: D+ falls.  Four bit times
// later the bus thread expects a PID and finds both lines still low: address 0 again.
//
// Shared (frame 0, g0-g7):  g0 bytes in the armed packet   g1 0 = NAK, 1 = packet armed, 2 = STALL
//   g2 1 = a SETUP has arrived, 2 = bus reset   g3 the token that names us: address, endpoint 0
//   and their CRC5, as the sixteen bits arrive   g4 where the armed packet's data is   g5 its sync and PID
//   g6 1 = a key report is waiting for the host
// Data memory, in halves:  1.. the last SETUP   7.. the last data packet after an OUT   12.. the key report
//   16.. directory: key (wValue), address, length in bytes, ...; ends with a key of 0xffff.
//   256.. that token for each of the 128 addresses.
// tools/usb.py builds the image.
// Not checked: the second, inverted half of a PID, and the data toggle of what the host sends.
.pin DP 0
.pin DM 1
.pin SE0 24                 // high when both lines are low, two cycles running
.equ RXBUF 1                 // a SETUP's eight bytes go here, and what follows an OUT goes to OUTBUF: the bus thread
.equ OUTBUF 7                // remembers which token it saw as the place for its data (r5), so neither can spoil the other
.equ DIR 16
.equ TOKENS 256
.equ TOKEN0 0x1000           // address 0, endpoint 0, CRC5 00010
.equ EP1X 0xb080             // what a token to endpoint 1 differs by from one to endpoint 0, at any address
.equ RPT 12
.equ TURN 14                // 30 - latency: the answer starts 5.2 bit times after the end of packet
.equ GUARD 22               // latency + 6: our own packet has passed before we listen again
.equ BIT 5                  // clock cycles to the bit: 60 MHz / 12 Mbit/s
.equ SLOW 40                // the request thread's pace: longer than anything the bus thread does at one instant

usb:    ldi  g1, 0
        ldi  g2, 0
        ldi  g3, TOKEN0
        ldi  g6, 0
        spin bus, 1
        spin kbd, 3
        jmp  ctl

bus:    nop                              #30
        ldi  r7, BIT
        ldi  r2, 0
        polyl r2
        ldi  r5, 0
        ldi  r6, 0xc380                  // endpoint 1 starts with DATA0
        ldi  r4, 0x800d                  // what a good CRC16 leaves behind
        nop                              #30
        jmp  idle
rest:   nop                              #12         // lets the clock catch up with this thread
idle:   line 1                           // idle is J: D+ high
        nop                              @neg DP
        nop                              #2          // the middle of the first bit
hunt:   in   DP, r0, nrzi run            #BIT        // the sync: every bit an edge, so no need to follow them yet;
        jnt  hunt                                    // it ends with a bit that does not change the line
        in   DP, r0, nrzi run            #r7 sync    // PID bit 0
        jnt  p0
        in   DP, r0, nrzi run            #r7 sync    // bit 1
        jt   pdata
        in   DP, r0, nrzi run            #r7 sync    // xx01: a token
        jt   p101
        in   DP, r0, nrzi run            #r7 sync
        jt   tin
        ldi  r3, OUTBUF                              // 0001: OUT
tso:    setn 4
        in   DP, r0, nrzi run            #r7 sync loop0    // the PID once more, inverted
        setn 16
        jrun 6h, tks
tki:    in   DP, r0, nrzi run            #r7 sync loop1    // address, endpoint, CRC5
        jlo  SE0, bad                    // and then the end of packet, or it was no token
        teq  r0, g3                      // ours?  One comparison: g3 holds the sixteen bits, CRC and all
        jnt  bad1                        // (branches that are seldom taken point forward: the chip
        mov  r5, r3                      //  then has the next instruction ready)
        jmp  rest                        // the data packet that follows is ours
tks:    in   DP, r1, nrzi run hold       #r7 sync    // a stuffed zero
        jmp  tki
p101:   ldi  r3, RXBUF                               // (said here, where there is a cycle to spare)
        in   DP, r0, nrzi run            #r7 sync
        jnt  skip                                    // 0101: start of frame
        jmp  tso                                     // 1101: SETUP
tin:    setn 4                                       // 1001: IN
        in   DP, r0, nrzi run            #r7 sync loop0
        setn 16
        jrun 6h, tis
tii:    in   DP, r0, nrzi run            #r7 sync loop1
        jlo  SE0, bad
        teq  r0, g3
        jnt  ep1
        jb0  g1, send                    // a packet is armed
        jz   g1, nak
        ldi  r1, 0x1e80                  // STALL
        jmp  hs
ep1:    ldi  r1, EP1X                    // not endpoint 0: endpoint 1, then?
        xor  r0, r1
        teq  r0, g3
        jnt  bad1
        jz   g6, nak                     // no key report waiting
        jmp  send1
tis:    in   DP, r1, nrzi run hold       #r7 sync
        jmp  tii
p0:     in   DP, r0, nrzi run            #r7 sync    // xxx0: only ACK means anything to a device
        jnt  skip
        in   DP, r0, nrzi run            #r7 sync
        jt   skip
        in   DP, r0, nrzi run            #r7 sync
        jt   skip
        nop                              @hi SE0     // 0010: ACK
        teq  r5, 3
        jt   ack0
        teq  r5, 4
        ldi  r5, 0
        jnt  rest
        ldi  r1, 0x8800                  // the host has the key report: the next one goes out
        xor  r6, r1                      // with the other PID,
        ldi  g6, 0                       // and the keyboard thread may bring it
        jmp  rest
ack0:   ldi  r5, 0
        ldi  g1, 0                       // the host has our packet
        jmp  rest
skip:
bad:    ldi  r5, 0
        nop                              @hi SE0
        jmp  rest
bad1:   ldi  r5, 0
        jmp  rest
reset:  ldi  g3, TOKEN0                  // a bus reset: address 0, nothing armed
        ldi  r6, 0xc380
        ldi  g1, 0
        ldi  g2, 2
        ldi  r5, 0
        nop                              @lo SE0
        jmp  rest

pdata:  jhi  SE0, reset                              // xx11: DATA0 or DATA1, if the lines are alive at all
        jz   r5, skip                                // not for us
        spin rd                                      // a child reads the packet ...
        nop                              @hi SE0     // ... until the host ends it.  This thread is the older
        cut                                          // one, so at the end of packet it runs first.
        crchi r1
        teq  r1, r4
        jnt  bad1
        teq  r5, RXBUF
        ldi  r5, 0
        jnt  ack                         // OUT data: the status stage of a read, or the data of a write
        ldi  g1, 0                       // SETUP data: a new request ends whatever was going on
        ldi  g2, 1
ack:    ldi  r1, 0xd280
        jmp  hs
rd:     nop                              #10         // a new thread starts some cycles behind: let two bits of
        ldi  r2, 0x8005                              // the PID go by, and it is on time for the rest
        in   DP, r1, nrzi hold           #r7 sync    // bit 4: where the line stands
        polyh r2
        crc1
        in   DP, r1, nrzi run hold       #r7 sync    // bits 5 to 7 count towards a run of ones
        seek r3                                      // where this kind of packet goes
        in   DP, r1, nrzi run hold       #r7 sync
        in   DP, r1, nrzi run hold       #r7 sync
        setn 16                                      // a SETUP is eight bytes and a CRC: five words, written
        jrun 6h, ds1                                 // out here one after the other, which saves a jump
d1:     in   DP, r0, nrzi run crc        #r7 sync loop1    // each time a word is full
        tput r0
        setn 16
        jrun 6h, ds2
d2:     in   DP, r0, nrzi run crc        #r7 sync loop1
        tput r0
        setn 16
        jrun 6h, ds3
d3:     in   DP, r0, nrzi run crc        #r7 sync loop1
        tput r0
        setn 16
        jrun 6h, ds4
d4:     in   DP, r0, nrzi run crc        #r7 sync loop1
        tput r0
dw:     setn 16                                      // the CRC, and whatever else the host sends
        jrun 6h, dst
dbi:    in   DP, r0, nrzi run crc        #r7 sync loop1
        tput r0
        jmp  dw
ds1:    in   DP, r1, nrzi run hold       #r7 sync    // a stuffed zero
        jmp  d1
ds2:    in   DP, r1, nrzi run hold       #r7 sync
        jmp  d2
ds3:    in   DP, r1, nrzi run hold       #r7 sync
        jmp  d3
ds4:    in   DP, r1, nrzi run hold       #r7 sync
        jmp  d4
dst:    in   DP, r1, nrzi run hold       #r7 sync
        jmp  dbi

nak:    ldi  r1, 0x5a80
hs:     line 1
        nop                              #TURN
        setn 16
        out  DP, r1, nrzi pair run       #r7 loop0   // sync and PID
eopx:   pin  DP=0, DM=0                  #r7
        nop                              #r7
        pin  DP=1, DM=0                  #r7
        pin  DP=z, DM=z                  #GUARD
        jmp  idle

// ---- send the armed packet: g5 sync and PID, g0 bytes from memory at g4, CRC16
send:   mov  r1, g5
        ldi  r5, 3
        line 1
        nop                              #TURN
        setn 8
        out  DP, r1, nrzi pair run       #r7 loop0   // sync
        ldi  r2, 0x8005
        polyh r2
        crc1
        mov  r3, g0
        seek g4
        setn 8
        out  DP, r1, nrzi pair run       #r7 loop0   // PID
        jz   r3, txc
txw:    tget r1
        setn 8
        jrun 6h, ts1
tx1:    out  DP, r1, nrzi pair run crc   #r7 loop1
        djnz r3, txh
        jmp  txc
txh:    setn 8
        jrun 6h, ts2
tx2:    out  DP, r1, nrzi pair run crc   #r7 loop1
        djnz r3, txw
txc:    setn 16
        jrun 6h, ts3
tx3:    outc DP, inv nrzi pair run       #r7 loop1
        jrun 6h, ts4
        jmp  eopx
ts1:    outs DP, nrzi pair run           #r7         // six ones: a zero goes in
        jmp  tx1
ts2:    outs DP, nrzi pair run           #r7
        jmp  tx2
ts3:    outs DP, nrzi pair run           #r7
        jmp  tx3
ts4:    outs DP, nrzi pair run           #r7
        jmp  eopx

// ---- endpoint 1: the key report, eight bytes from memory at RPT, DATA0 and DATA1 in turn
send1:  mov  r1, r6
        ldi  r5, 4
        line 1
        nop                              #TURN
        setn 8
        out  DP, r1, nrzi pair run       #r7 loop0   // sync
        ldi  r2, 0x8005
        polyh r2
        crc1
        ldi  r3, 8
        ldi  r2, RPT
        seek r2
        setn 8
        out  DP, r1, nrzi pair run       #r7 loop0   // PID
        jmp  txw

// ---- the keyboard: reports from the board's computer, one at a time
kbd:    nop                              #SLOW
knext:  ldi  r1, RPT
        seek r1                          #SLOW
        mov  r2, 4                       #SLOW
kw:     pop  r0, 3                       #SLOW   // (channel 0 as seen from frame 3)
        and  r0, 0xff                    #SLOW
        pop  r1, 3                       #SLOW
        shl  r1, 8                       #SLOW
        or   r0, r1                      #SLOW
        tput r0                          #SLOW
        djnz r2, kw                      #SLOW
        ldi  g6, 1
kwait:  jnz  g6, kwait                   #SLOW
        jmp  knext

// ---- the requests.  Never more than two instructions at one instant, and one while there is nothing to do.
ctl:    jz   g2, ctl                     #SLOW
req:    mov  r0, g2
        ldi  g2, 0
        jb0  r0, req1                    #SLOW
        jmp  ctl                                 // a bus reset: drop what was going on
req1:   ldi  r0, RXBUF
        seek r0                          #SLOW
        tget r1                          #SLOW   // bRequest, bmRequestType
        tget r2                          #SLOW   // wValue
        tget r3                          #SLOW   // wIndex
        tget r4                          #SLOW   // wLength
        ldi  r0, 0x0680
        teq  r1, r0                      #SLOW
        jt   getd                        #SLOW
        ldi  r0, 0x0681                          // the same, asked of an interface (a HID report descriptor)
        teq  r1, r0                      #SLOW
        jt   getd                        #SLOW
        ldi  r0, 0x0500
        teq  r1, r0                      #SLOW
        jt   seta                        #SLOW
        ldi  r0, 0x0900
        teq  r1, r0                      #SLOW
        jt   setc                        #SLOW
        ldi  r0, 0x0a21                          // SET_IDLE: yes
        teq  r1, r0                      #SLOW
        jt   seti                        #SLOW
        ldi  r0, 0x0b21                          // SET_PROTOCOL: yes
        teq  r1, r0                      #SLOW
        jt   seti                        #SLOW
        ldi  r0, 0x0921                          // SET_REPORT: the lamps
        teq  r1, r0                      #SLOW
        jt   setr                        #SLOW
stall:  jnz  g2, req
        ldi  g1, 2                               // not supported: STALL until the next SETUP
        jmp  ctl
getd:   ldi  r0, DIR
        seek r0                          #SLOW
gd1:    tget r5                          #SLOW   // key
        tget r6                          #SLOW   // where
        tget r7                          #SLOW   // how long
        teq  r5, r2                      #SLOW
        jt   gd2                         #SLOW
        ldi  r0, 0xffff
        teq  r5, r0                      #SLOW
        jnt  gd1                         #SLOW
        jmp  stall
gd2:    tlt  r4, r7                      #SLOW   // no more than the host asked for
        jnt  gd3                         #SLOW
        mov  r7, r4                      #SLOW
gd3:    ldi  r5, 0x4b80                          // the data stage starts with DATA1
gd4:    ldi  r0, 8                               // this packet: eight bytes, or what is left
        tlt  r7, r0                      #SLOW
        jnt  gd5                         #SLOW
        mov  r0, r7                      #SLOW
gd5:    mov  g0, r0                      #SLOW
        mov  g4, r6                      #SLOW
        mov  g5, r5                      #SLOW
        call g7, arm                     #SLOW
        sub  r7, r0                      #SLOW
        sub  r4, r0                      #SLOW
        add  r6, 4                       #SLOW
        ldi  r1, 0x8800
        xor  r5, r1                      #SLOW   // DATA1, DATA0, DATA1, ...
        ldi  r1, 8
        teq  r0, r1                      #SLOW
        jnt  ctl                         #SLOW   // a short packet was the last
        jnz  r4, gd4                     #SLOW   // a full one: the host waits for more, even if it is empty
        jmp  ctl
seta:   ldi  r0, TOKENS                          // status: an empty DATA1, and only then the new address
        add  r0, r2                      #SLOW
        seek r0                          #SLOW
        tget r6                          #SLOW   // the token that will name us
        call r3, empty                   #SLOW
        mov  g3, r6                      #SLOW
        jmp  ctl
setc:   call r3, empty                   #SLOW
        sig  1                           #SLOW   // configured: tell the board's computer
        jmp  ctl
seti:   call r3, empty                   #SLOW
        jmp  ctl
setr:   call r3, empty                   #SLOW   // the host sends its byte and then asks how that went.  When it has
        ldi  r0, OUTBUF                          // been told, the byte is in memory: the bus thread took it, whenever
        seek r0                          #SLOW   // it came, and this thread never had to hurry
        tget r1                          #SLOW
        push r1, 3                       #SLOW   // to the board's computer (channel 1 as seen from frame 2)
        jmp  ctl
empty:  ldi  g0, 0
        ldi  r5, 0x4b80
        mov  g5, r5                      #SLOW
        call g7, arm                     #SLOW
        jr   r3                          #SLOW
// Arm what g0, g4 and g5 describe and wait until the host has acknowledged it.  A new SETUP or a
// bus reset in the meantime ends the request.
arm:    jnz  g2, req
        add  g1, 1                       #SLOW   // (g1 was 0)
arm1:   jb0  g1, arm1                    #SLOW
        jnz  g2, req                     #SLOW
        jr   g7
