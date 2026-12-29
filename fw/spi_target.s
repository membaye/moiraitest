// SPI target, mode 0.  CS going high at any moment simply ends the transfer.
//
// The controller reads MISO at a rising edge of the clock and does not look again until the next.
// So the next bit goes out when a rising edge has been seen, not at the falling edge after it: the
// way from the pin to the program and back (latency + 4 cycles) then has a whole bit time, not half.
// The thread that saw CS fall does the shifting itself, and a child watches for CS to rise and
// then takes its place: so the first bit is as quick as the others.
.pin SCK  0
.pin MOSI 1
.pin MISO 2
.pin CS   3
.equ OWN  0                      // started at `own`, the frame takes this latency for itself (0: the host's):
own:    lat  OWN                 // a short one here, whatever some other program on the chip needs
target: pin  MISO=z      @neg CS
        pop  r0, 0, try
        out  MISO, r0, msb               // bit 7 is on the line from the moment CS falls
        spin watch
byte:   setn 6           @pos SCK
        in   MOSI, r1, msb
        out  MISO, r0, msb   @pos SCK   loop1    // bits 6 to 1, each when the one before has been read
        in   MOSI, r1, msb
        out  MISO, r0, msb               // bit 0
        pop  r0, 0, try      @pos SCK    // the next byte is fetched while that bit is on the line,
        in   MOSI, r1, msb
        out  MISO, r0, msb               // so that its bit 7 is no later than any other
        push r1, 0
        jmp  byte
watch:  nop              @pos CS
        usurp target
