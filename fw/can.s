// CAN 2.0A, 500 kbit/s: two programs, any number of nodes.
//
// A node is a thread in a frame of its own.  `pinx` moves its pin, the host
// channels follow the frame, so two transmitters and a receiver on one chip are
// three nodes on three pins, and they arbitrate against each other like any
// other three.  Each node's pin is open-drain on the bus (host register 2), or
// goes to a transceiver's TXD with RXD on the pin it reads.
//
// Transmitter (tx_a in frame 0, tx_b in frame 1).  The host sends the identifier
// left-aligned in two bytes (id << 5), the length, the data.  It gets back
// 0 = sent and acknowledged, 1 = sent, nobody acknowledged.  A frame that
// loses arbitration (or is disturbed) is sent again when the bus is next free.
// The frame waits in data memory, words 0 to 15: the host keeps the trace out
// of those (trace split 16).
//
// Receiver (rx_c in frame 2).  For every frame: the identifier as a word, the
// length and the data as bytes, then sig 1 and an acknowledge on the bus if
// the CRC was right, sig 2 and silence if not.
//
// Time: a node sees its own write LATC cycles after the write's logical time:
// the latency setting to the pad, and four more back through the two flip-flops
// every input passes and the history (fw/loop.s measures it).  With the latency
// at 16, LATC is 20.  The transmitter looks at the bus three quarters of a bit
// after writing, which is 58 % into the bit as the bus has it.  The receiver takes all its timing from the edge that
// starts the frame, and samples at 75 %.  It does not resynchronise within a
// frame: the two clocks may differ by 0.15 %.
.pin TX 0
.pin RX 0
.equ BIT 120
.equ ACKD 10                    // BIT/4 - LATC: from the receiver's sample to its write for the ACK slot

tx_a:   pinx 0
        ldi  r5, 0              // where this node keeps its frame in data memory
        jmp  tx
tx_b:   pinx 1
        ldi  r5, 16
tx:     ldi  r7, BIT
        ldi  r1, 0x8b32         // x^15 + x^14 + x^10 + x^8 + x^7 + x^4 + x^3 + 1
        polyh r1
        ldi  r1, 0
        polyl r1
        pin  TX=1
next:   pop  r0, 0              // the frame goes to memory first: it may have to be sent more than once
        shl  r0, 8
        pop  r1, 0
        and  r1, 0xff
        or   r0, r1
        seek r5
        tput r0
        pop  r2, 0
        and  r2, 15
        tput r2
        jz   r2, try
load:   pop  r0, 0
        tput r0          #2
        djnz r2, load
try:    nop              @hi RX
        spin watch              // the bus must stay free for eleven bits; a watcher restarts the count if it does not
        setn 11
        nop              #r7    loop0
        cut
        crc0
        line 0
        seek r5
        ldi  r0, 0
        ldi  r3, 1              // start of frame
        call r4, send
        tget r0
        ldi  r3, 11             // identifier: this is where two nodes find out who goes on
        call r4, send
        tget r2
        mov  r0, r2
        shl  r0, 9
        ldi  r3, 7              // RTR, IDE, r0, then four bits of length
        call r4, send
        jz   r2, tcrc
data:   tget r0
        ldi  r3, 8
        call r4, send
        djnz r2, data
tcrc:   ldi  r3, 15
tc:     nop              #r7/4
        outc TX, run     #r7/2
        nop              #r7/4
        jrun 5, tcs
tcn:    djnz r3, tc
        nop              #r7/4
        pin  TX=1        #r7    // CRC delimiter
        nop              #r7/2  // ACK slot: we are silent, someone else pulls the bus down
        nop              #r7/4
        ldi  r1, 0
        jlo  RX, acked
        ldi  r1, 1
acked:  push r1, 0       #r7/4
        setn 8                  // ACK delimiter, end of frame
        nop              #r7    loop0
        jmp  next
tcs:    nop              #r7/4
        outs TX, run     #r7/2
        nop              #r7/4
        jmp  tcn

// Send the top r3 bits of r0, with stuffing.  A 0 is dominant and cannot be
// overruled.  After a 1 the bus is looked at: if it is 0, someone else is
// sending a 0 in this very bit, and has won.
// Between bits the thread rests three quarters into the bit it has just sent.
// Counting, fetching the next byte and returning all happen there, so the
// write at the bit's edge is never late.
send:   nop              #r7/4
        jneg r0, one
        out  TX, r0, msb run crc   #r7/2
        nop              #r7/4
        jmp  sent
one:    out  TX, r0, msb run crc   #r7/2
        nop              #r7/4
        jlo  RX, lost
sent:   jrun 5, stuff
snx:    djnz r3, send
        jr   r4
stuff:  nop              #r7/4
        outs TX, run     #r7/2  // five alike: the opposite, once
        nop              #r7/4
        jmp  snx
lost:   pin  TX=1
        sig  4
        jmp  try
watch:  nop              @lo RX
        usurp try

rx_c:   pinx 2
        ldi  r7, BIT
        ldi  r1, 0x8b32
        polyh r1
        ldi  r1, 0
        polyl r1
        pin  TX=1
hunt:   nop              @hi RX
        spin rwatch             // a frame starts only after seven bits of silence
        setn 7
        nop              #r7    loop0
        cut
        nop              @neg RX
        crc0
        line 0
        nop              #r7/2
        nop              #r7/4
        in   RX, r0, msb run crc       // the start bit itself
        ldi  r3, 11
        call r4, get
        shl  r0, 5              // eleven bits: drop the start bit above them
        shr  r0, 5
        pushw r0, 0
        ldi  r3, 7
        call r4, get
        and  r0, 15
        push r0, 0
        mov  r2, r0
        jz   r2, rcrc
rdata:  ldi  r3, 8
        call r4, get
        push r0, 0
        djnz r2, rdata
rcrc:   sett 0                  // from here T collects any CRC bit that is not what we worked out
        ldi  r3, 15
rc:     nop              #r7
        jrun 5, rcs
rc1:    inc  RX, run
        djnz r3, rc
        nop              #r7
        jrun 5, rds             // the last CRC bit can be the fifth alike, too
rdl:    jt   bad                // now in the CRC delimiter
        nop              #ACKD
        pin  TX=0        #r7    // the ACK slot, on time on the bus
        pin  TX=1
        sig  1
        jmp  hunt
bad:    sig  2
        jmp  hunt
rcs:    jt   bad
        in   RX, r1, hold run
        sett 0
        nop              #r7
        jmp  rc1
rds:    jt   bad
        in   RX, r1, hold run
        sett 0
        nop              #r7
        jmp  rdl
// Read r3 bits into r0, leaving out stuff bits.
get:    nop              #r7
        jrun 5, gst
get1:   in   RX, r0, msb run crc
        djnz r3, get
        jr   r4
gst:    in   RX, r1, hold run
        nop              #r7
        jmp  get1
rwatch: nop              @lo RX
        usurp hunt
