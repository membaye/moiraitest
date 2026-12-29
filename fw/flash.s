// An SPI flash memory, read only: the first kilobyte of a 25-series part, kept in the data memory
// (two bytes to a half, the first of them in the upper one).  Mode 0.
//   03h READ, three address bytes, then data for as long as the controller clocks
//   9Fh RDID: C2 20 15 (a Macronix MX25L1605D)
//   05h RDSR: 00, never busy
// Anything else is met with silence.  CS going high ends whatever was going on.
//
// As in spi_target.s, a bit goes out when the rising edge that reads the one before it has been
// seen.  What a real part does in logic between two edges has to be ready here before the edge:
//   - the command is told by its first seven bits, so at its eighth the answer is already loaded;
//   - the half with the first byte is fetched after the last address bit but one.  The last bit
//     only chooses between its two bytes;
//   - the next half is fetched while the last bit of this one is on the line.
.pin SCK  0
.pin MOSI 1
.pin MISO 2
.pin CS   3
flash:  pin  MISO=z          @neg CS
        spin watch
        setn 6               @pos SCK
        in   MOSI, r1, msb   @pos SCK   loop0     // six bits of the command, each at its edge,
        in   MOSI, r1, msb                        // and the seventh
        and  r1, 0x7f
        teq  r1, 0x01                             // 0000 001x
        jt   read
        teq  r1, 0x4f                             // 1001 111x
        jt   rdid
        teq  r1, 0x02                             // 0000 010x
        jt   rdsr
quiet:  nop                  @pos CS
        jmp  flash
watch:  nop                  @pos CS
        usurp flash

read:   setn 23              @pos SCK
        in   MOSI, r1, msb   @pos SCK   loop0     // the command's last bit, then A23 to A2
        in   MOSI, r1, msb                        // A1: r1 is now the address of a half
        and  r1, 0x1ff                            // (the kilobyte again and again)
        seek r1
        tget r0                                   // the byte asked for and its neighbour
        mov  r3, r0
        shl  r3, 8                                // ready for an odd address, too
        setn 15              @pos SCK
        in   MOSI, r2, msb                        // A0
        jt   odd
data:   out  MISO, r0, msb   @pos SCK   loop0     // bits 15 to 1 of a half
        out  MISO, r0, msb                        // bit 0,
        tget r0                                   // and while that is on the line, the next half
        setn 15              @pos SCK
        jmp  data
odd:    setn 7
        out  MISO, r3, msb   @pos SCK   loop0
        out  MISO, r3, msb
        tget r0
        setn 15              @pos SCK
        jmp  data

rdid:   ldi  r0, 0xc220
        setn 15              @pos SCK
        out  MISO, r0, msb   @pos SCK   loop0
        out  MISO, r0, msb
        ldi  r0, 0x1500
        setn 7               @pos SCK
        out  MISO, r0, msb   @pos SCK   loop0
        out  MISO, r0, msb
        jmp  quiet

rdsr:   nop                  @pos SCK
        pin  MISO=0
        jmp  quiet
