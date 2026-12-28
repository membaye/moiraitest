// Modbus RTU, the serial bus of industrial controllers: a frame is the bytes the host gives
// (station address, function, data), then their CRC16, low byte first, and then silence for
// at least three and a half characters.  Characters are a UART's: a start bit, eight bits,
// least significant first, and, with no parity, two stop bits.
// ch0 = how many bytes, then the bytes.  The CRC is the chip's own: every data bit that goes
// out is also fed to the CRC unit, and `outc` then sends what it holds.
.pin TX 8
.equ BIT 521                 // 115200 baud at 60 MHz
modbus: ldi  r7, BIT
        ldi  r1, 0x8005      // x^16 + x^15 + x^2 + 1; bits enter in the order they are sent
        polyh r1
        ldi  r1, 0
        polyl r1
        pin  TX=1                        #40
frame:  pop  r5, 0
        and  r5, 0xff
        crc1
byte:   pop  r0, 0
        pin  TX=0                        #r7
        setn 8
        out  TX, r0, crc                 #r7 loop0
        pin  TX=1                        #r7
        nop                              #r7
        djnz r5, byte
        ldi  r3, 2
crcb:   pin  TX=0                        #r7
        setn 8
        outc TX                          #r7 loop0
        pin  TX=1                        #r7
        nop                              #r7
        djnz r3, crcb
        setn 20
        nop                              #r7 loop0   // the silence that ends a frame: 40 bit times
        setn 20
        nop                              #r7 loop0
        jmp  frame
