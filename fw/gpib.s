// GPIB (IEEE-488), the instrument bus, as controller and talker.  Eight data lines and three
// of the five management lines are driven: DAV (data valid), EOI (last byte) and ATN (this
// byte is a command, not data).  Every line is low for true.  Each byte goes through the bus's
// three-wire handshake with whoever listens: wait until NRFD is high (all ready), pull DAV low,
// wait until NDAC is high (all have taken it), let DAV go, wait until NDAC is low again.
// The speed is the listeners': the two waits are waits for a pin, as long as they take.
// ch0 = two bytes for each byte on the bus: flags (bit 0 a command, bit 1 the last byte), and it.
.pin D 0                     // DIO1 to DIO8 on pins 0 to 7
.pin DAV 8
.pin EOI 9
.pin ATN 10
.pin NRFD 8                  // read: in8
.pin NDAC 9                  // read: in9
.equ SETTLE 30               // data on the lines this long before DAV: 500 ns at 60 MHz
gpib:   pin  DAV=1, EOI=1
        pin  ATN=1                       #40
next:   pop  r1, 0
        pop  r0, 0
        xor  r0, 0xff        // low is 1
        out  ATN, r1, inv    // bit 0 of the flags
        out  EOI, r1, inv    // bit 1
        outw D, r0, 8 hold               #SETTLE
        nop                              @hi NRFD
        pin  DAV=0                       #4
        nop                              @hi NDAC
        pin  DAV=1                       #4
        nop                              @lo NDAC
        pin  EOI=1
        jmp  next
