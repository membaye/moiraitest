# SPDX-License-Identifier: Apache-2.0
"""Protocols whose judge is somebody else's decoder.

Each entry is a program, what the host sends it, and what sigrok's protocol decoders (tools/sigrok.py) must
report from the pins.  test/test.py runs them on the chip (decoded_by_sigrok); tools/svtest.py runs the ones
written in SystemVerilog through the three-way comparison as well.  A program is 'sv:NAME' (sv/NAME.sv, compiled)
or 'fw:NAME' (fw/NAME.s, assembly, started at the label 'start').  'feed': (n, gap) gives the host bytes n at a
time, gap cycles apart, for a program that takes more than a FIFO holds.  'pads': [(cycles later, pin, level or
None to let go)], what the test does to the pads after the host bytes, for a program that answers somebody.  'od': pads to make open drain (a mask).
'device': a function of the test's Chip that returns what the other end of the wires does in each clock cycle.

Slow protocols are run faster than life, or a frame would be millions of clock cycles: the program's time
unit is a parameter, the test makes it small, and sigrok is told a sample rate that makes the same waveform
the real speed again.  'scale' says by how much.  On a board the parameter keeps its default.

    python3 tools/zoo.py        the table for docs/PROTOCOLS.md
"""
long = lambda out: [x for x in out if len(x) > 2]

def same(want, pick=lambda out: out):
    def judge(out):
        got = pick(out)
        return None if got == want else f'sigrok reports {got}, expected {want}'
    return judge

def servo(out):
    duty = [float(x[:-1]) for x in out if x.endswith('%')]; period = {x for x in out if x.endswith('ms')}
    ok = len(duty) >= 3 and abs(duty[0] - 7.5) < 0.05 and abs(duty[-1] - 6.25) < 0.05 and period == {'20.0 ms'}
    return None if ok else f'sigrok reports {out[:8]}'

def spdif(want, block):
    """Samples, preambles and parity bits as sigrok reads them.  Its decoder uses the first subframe to find the cell
    clock, so its report starts at the second."""
    def judge(out):
        audio = [int(x.split()[1], 16) for x in out if x.startswith('Audio')]
        pre = [x.split()[1] for x in out if x.startswith('Preamble')]; par = [int(x[3:]) for x in out if x.startswith('P: ')]
        n = len(want) - 1; wp = ['B' if k % (2 * block) == 0 else 'W' if k & 1 else 'M' for k in range(1, len(want))]
        if audio[:n] != [x << 8 for x in want[1:]]: return f'sigrok reports samples {[hex(x) for x in audio]}'
        if pre[:n] != wp: return f'sigrok reports preambles {pre}, expected {wp}'
        if par[:n] != [bin(x).count('1') & 1 for x in want[1:]]: return f'sigrok reports parity bits {par}'
    return judge

def pd_msg(head, *objs):
    """A Power Delivery message as fw/usbpd.s takes it: the count of 16-bit words, then the words."""
    import struct
    b = struct.pack('<H' + 'I' * len(objs), head, *objs); return [len(b) // 2] + list(b)

def flexray_frame(fid, payload, cycle=0, sync=0, startup=0):
    """Header and payload of a FlexRay frame as fw/flexray.s takes them: the count of bytes, then the bytes.  The
    header's 11-bit CRC (x^11 + x^9 + x^8 + x^7 + x^2 + 1, from 0x1A, over the sync and startup bits, the frame
    number and the length) is worked out here, as a node's configuration tool would."""
    h = [sync, startup] + [fid >> i & 1 for i in range(10, -1, -1)] + [len(payload) // 2 >> i & 1 for i in range(6, -1, -1)]
    c = 0x1A
    for b in h: c = (c << 1 & 0x7ff) ^ (0x385 if (c >> 10 ^ b) & 1 else 0)
    bits = [0, 0, 1] + h + [c >> i & 1 for i in range(10, -1, -1)] + [cycle >> i & 1 for i in range(5, -1, -1)]
    f = [int(''.join(map(str, bits[i:i + 8])), 2) for i in range(0, 40, 8)] + list(payload)
    return [len(f)] + f

def gpib_listener(c):
    """Whoever listens on the GPIB, for the test (c is the test's Chip): six cycles after DAV falls it is no longer
    ready (NRFD low), nine cycles later it has the byte (NDAC high); after DAV rises, the same the other way."""
    st = dict(dav=1, n=99)
    c.set_ui(0, 1); c.set_ui(1, 0)
    def hook():
        dav = c.uo & 1
        if dav != st['dav']: st['dav'] = dav; st['n'] = 0
        st['n'] += 1
        if st['n'] == 6: c.set_ui(1 if dav else 0, 0)
        if st['n'] == 15: c.set_ui(0 if dav else 1, 1)
    return hook

def stepper(out):
    # five steps one way, three back; the decoder reports a step when the next one comes, so the last is not there
    pos = [int(x.split()[0]) for x in out if x.endswith(' steps')]
    return None if pos == [1, 2, 3, 4, 5, 4, 3] else f'sigrok reports positions {pos}'

TDM = [0x1234, 0xabcd, 0x8001, 0x7ffe, 0x0001, 0xffff, 0x5555, 0x00aa, 0x1111, 0x2222, 0x3333, 0x4444]
QI = [[0x01, 0x80], [0x71, 0x12, 0x00, 0x42, 0x12, 0x34, 0x56, 0x78], [0x03, 0xfe], [0x02, 0x01]]   # header, message
SPDIF = [0x1234, 0xabcd, 0x8001, 0x7ffe, 0x0001, 0xffff, 0x5555, 0x0000, 0x1111, 0x2222, 0x00ff, 0xff00]   # left, right, left, ...

ZOO = [
    dict(name='uart', title='UART, 115200 baud, 8N1', prog='sv:uart', params=dict(BIT=521), host=list(b'Moirai'), cycles=33000, pins=[8],
         stack='uart:rx=0:baudrate=115200', show='uart=rx-data', rate=60e6, scale=1, judge=same(['4D', '6F', '69', '72', '61', '69'])),
    dict(name='midi', title='MIDI (a UART at 31,250 baud): note on, note off', prog='sv:uart', params=dict(BIT=192), host=[0x90, 60, 100, 0x80, 60, 0], cycles=12500, pins=[8],
         stack='uart:rx=0:baudrate=31250,midi', show='midi', rate=192 * 31250, scale=10,
         judge=same(["Channel 1: note on (note = 60 'C4', velocity = 100)", "Channel 1: note off (note = 60 'C4', velocity = 0)"])),
    dict(name='ws2812', title='WS2812 LED string, 800 kHz', prog='sv:ws2812', host=[0x10, 0x20, 0x30, 0xff, 0x00, 0x80, 1, 2, 3], cycles=8000, pins=[8],
         stack='rgb_led_ws281x:din=0', show='rgb_led_ws281x=rgb', rate=60e6, scale=1, judge=same(['#201030', '#00ff80', '#020103'])),
    dict(name='dmx512', title='DMX512 stage lighting, 250 kbit/s', prog='sv:dmx', params=dict(STOP=488), host=[5, 0, 10, 20, 255, 0x55], cycles=22000, pins=[8],
         stack='dmx512:dmx=0', show='dmx512=data:error', rate=60e6, scale=1, judge=same(['0 / 0x0', '10 / 0xa', '20 / 0x14', '255 / 0xff', '85 / 0x55']),
         note="eight cycles of pause between slots: sigrok's decoder loses its place without any, though the standard allows none"),
    dict(name='lin', title='LIN 2 master, 19,200 bit/s: enhanced and classic checksum', prog='sv:lin', params=dict(BIT=313),
         host=[0x23, 3, 0x11, 0x22, 0xf0, 0x3c, 2, 0xff, 0xff, 0x10, 1, 0x80], cycles=76000, pins=[8],
         stack='uart:rx=0:baudrate=19200,lin', show='lin', rate=313 * 19200, scale=10,
         judge=same(['Break condition', 'Sync', 'ID: 23 Parity: 2 (ok)', 'Data: 0x11', 'Data: 0x22', 'Data: 0xF0', 'Checksum: 0x38',
                     'Break condition', 'Sync', 'ID: 3C Parity: 0 (ok)', 'Data: 0xFF', 'Data: 0xFF', 'Checksum: 0x00',
                     'Break condition', 'Sync', 'ID: 10 Parity: 1 (ok)', 'Data: 0x80', 'Checksum: 0x2F'])),
    dict(name='i2s', title='I2S audio, 16-bit stereo', prog='sv:i2s', host=[0x12, 0x34, 0xab, 0xcd, 0x80, 0x01, 0x7f, 0xfe, 0, 0, 0, 0], cycles=5000, pins=[8, 9, 10],
         stack='i2s:sck=0:ws=1:sd=2', show='i2s', rate=60e6, scale=1,
         judge=same(['Left channel: 00001234', 'Right channel: 0000abcd', 'Left channel: 00008001', 'Right channel: 00007ffe'], lambda o: o[:4])),
    dict(name='ir_nec', title='NEC infrared remote control', prog='sv:ir_nec', params=dict(T=40), host=[0x04, 0x08], cycles=8500, pins=[8],
         stack='ir_nec:ir=0:polarity=active-high', show='ir_nec', rate=40 / 562.5e-6, scale=844,
         judge=same(['AGC pulse', 'Long pause', 'Leader code', 'Address: 0x04', 'Address#: 0xFB', 'Command: 0x08', 'Command#: 0xF7'], lambda o: long(o)[:7])),
    dict(name='ir_rc5', title='Philips RC-5 infrared remote control', prog='sv:ir_rc5', params=dict(H=40), host=[0x25, 0x35], cycles=5000, pins=[8],
         stack='ir_rc5:ir=0:polarity=active-high', show='ir_rc5', rate=40 / 889e-6, scale=1334,
         judge=same(['Startbit1: 1', 'Startbit2: 1', 'Togglebit: 1', 'Address: 5 (Video cassette recorder 1)', 'Command: 53 (Play)'], long)),
    dict(name='wiegand', title='Wiegand 26, card readers', prog='sv:wiegand', params=dict(PULSE=10, GAP=200), host=[0x7b, 0x30, 0x39], cycles=14000, pins=[8, 9],
         stack='wiegand:d0=0:d1=1:active=low:bitwidth_ms=4', show='wiegand', rate=200e3, scale=300,
         judge=same(['26 bits 00111101100110000001110011'], long)),
    dict(name='dali', title='DALI lighting control: a broadcast command, a level for one lamp', prog='sv:dali', params=dict(H=50), host=[0xff, 0x05, 0x02, 0xfe], cycles=5000, pins=[8],
         stack='dali:dali=0:polarity=active-low', show='dali', rate=50 / 416.67e-6, scale=500,
         judge=same(['Raw data: FF', 'Raw data: 05', 'BROADCAST', 'Command: 5 (Recall Maximum Level)', 'Raw data: 02', 'Raw data: FE', 'Short address: 1', 'Arc Power Level: 254'],
                    lambda o: [x for x in long(o) if x.startswith(('Raw', 'BROAD', 'Command:', 'Short', 'Arc Power Level:'))])),
    dict(name='mdio', title='MDIO, Ethernet PHY management (clause 22), 2.5 MHz', prog='sv:mdio', host=[0x05, 0x1b, 0xbe, 0xef], cycles=2500, pins=[8, 9],
         stack='mdio:mdc=0:mdio=1', show='mdio=decode', rate=60e6, scale=1, judge=same(['WRITE: BEEF PHYAD: 05 REGAD: 27'])),
    dict(name='servo', title='Model servo: a pulse of 1 to 2 ms every 20 ms', prog='sv:servo', params=dict(MS=1024), host=[64], wait=45000, cycles=46000, pins=[8],
         stack='pwm:data=0', show='pwm', rate=1024e3, scale=59, judge=servo),
    dict(name='stepper', title='Stepper driver: step and direction', prog='sv:stepper', host=[1, 5, 20, 0, 3, 40], cycles=8000, pins=[8, 9],
         stack='stepper_motor:step=0:dir=1', show='stepper_motor', rate=60e6, scale=1, judge=stepper),
    dict(name='morse', title='Morse code', prog='sv:morse', params=dict(UNIT=50), host=[2, 0xc0, 3, 0xe0, 2, 0x00, 3, 0x40, 2, 0x40, 2, 0x00], cycles=6500, pins=[8],
         stack='morse:data=0:timeunit=0.1', show='morse', rate=500, scale=0, judge=same(['m', 'o', 'i', 'r', 'a', 'i'], lambda o: [x for x in o if len(x) == 1 and x.isalpha()])),
    dict(name='cec', title='HDMI CEC: a broadcast, and a message nobody acknowledges', prog='sv:cec', params=dict(U=10), host=[2, 0x4f, 0x36, 1, 0x40], cycles=13000, pins=[0],
         stack='cec:cec=0', show='cec', rate=100e3, scale=600,
         judge=same(['HDR: Playback_1, Broadcast | OPC: STANDBY | R: ACK', 'HDR: Playback_1, TV | OPC: PING | R: NACK'], lambda o: [x for x in o if x.startswith('HDR')])),
    dict(name='microwire', title='Microwire: a 93Cxx EEPROM is enabled and written', prog='sv:microwire', host=[0, 0xc0, 0, 0, 1, 0x12, 0x34, 0x56], cycles=4500, pins=[8, 9, 10, 11],
         stack='microwire:cs=0:sk=1:si=2:so=3,eeprom93xx:addresssize=8:wordsize=16', show='eeprom93xx', rate=60e6, scale=1,
         judge=same(['Write enable', 'Write word', 'Address: 0x0012', 'Data: 0x3456'])),
    dict(name='quadrature', title='Rotary encoder, emulated: nine quarter steps one way, five back', prog='sv:quadrature', host=[1, 9, 10, 0, 5, 10], cycles=7000, pins=[8, 9],
         stack='graycode:d0=0:d1=1', show='graycode=count', rate=60e6, scale=1,
         judge=same(['0', '-1', '-2', '-3', '-4', '-5', '-6', '-7', '-8', '-9', '-8', '-7', '-6', '-5'])),
    dict(name='em4100', title='EM4100 proximity tag, emulated (125 kHz, 64 bits, Manchester)', prog='sv:em4100', params=dict(H=32),
         host=[0xff, 0x81, 0x80, 0x00, 0xca, 0x64, 0xa9, 0x82], cycles=10500, pins=[8],
         stack='em4100:data=0:polarity=active-high:datarate=64:coilfreq=125000', show='em4100', rate=125000, scale=480,
         judge=same(['Tag: 0600123456'], lambda o: [x for x in o if x.startswith('Tag') or 'ERROR' in x][:1])),
    dict(name='dcf77', title='DCF77 time signal: 14:37 on Monday 28 December 2026', prog='sv:dcf77', params=dict(T=10),
         host=[0, 0, 244, 150, 130, 70, 154, 0], cycles=19000, pins=[8],
         stack='dcf77:data=0', show='dcf77', rate=100, scale=600000,
         judge=same(['Minutes: 37', 'Minute parity: OK', 'Hours: 14', 'Hour parity: OK', 'Day: 28', 'Day of week: 1 (Monday)', 'Month: 12 (December)', 'Year: 26', 'Date parity: OK'],
                    lambda o: [x for x in o if x.split(':')[0] in ('Minutes', 'Minute parity', 'Hours', 'Hour parity', 'Day', 'Day of week', 'Month', 'Year', 'Date parity')][:9])),
    dict(name='ws2801', title='WS2801 LED string (clock and data), through the SPI program', prog='sv:spi', params=dict(HALF=12), host=[6, 0x10, 0x20, 0x30, 0xff, 0x00, 0x80], cycles=5000, pins=[0, 1, 3],
         stack='spi:clk=0:mosi=1:cs=2,rgb_led_spi', show='rgb_led_spi', rate=60e6, scale=1, judge=same(['#102030', '#ff0080'])),
    dict(name='max7219', title='MAX7219 display driver, through the SPI program: four register writes', prog='sv:spi', params=dict(HALF=12),
         host=[2, 0x0c, 0x01, 2, 0x0a, 0x08, 2, 0x01, 0x05, 2, 0x0f, 0x01], cycles=7000, pins=[0, 1, 3],
         stack='spi:clk=0:mosi=1:cs=2,max7219', show='max7219', rate=60e6, scale=1, judge=same(['Shutdown: off', 'Intensity: 8', 'Digit 1: 05', 'Display test: on'])),
    dict(name='tdm', title='TDM audio: four channels of sixteen bits on one data line, 3 MHz bit clock', prog='sv:tdm',
         host=[b for x in TDM for b in (x >> 8, x & 255)], feed=(8, 600), cycles=1500, pins=[8, 9, 10],
         stack='tdm_audio:clock=0:frame=1:data=2:channels=4', show='tdm_audio', rate=60e6, scale=1,
         judge=same([f'Channel {k % 4 + 1}: {x:04x}' for k, x in enumerate(TDM[:11])], lambda o: o[:11])),
    dict(name='ir_rc6', title='Philips RC-6 infrared remote control (mode 0)', prog='sv:ir_rc6', params=dict(T=40), host=[1, 0x04, 0x35], cycles=3500, pins=[8],
         stack='ir_rc6:ir=0:polarity=active-high', show='ir_rc6', rate=90000, scale=667,
         judge=same(['Synchronisation', 'Startbit', 'Field: 0', 'Toggle: 1', 'Address: 04', 'Data: 35'], long)),
    dict(name='dht22', title='AM2302 (DHT22) humidity and temperature sensor, emulated: 65.2 %, 35.1 degrees', prog='sv:dht22', params=dict(US=1), host=[0x02, 0x8c, 0x01, 0x5f],
         pads=[(300, 0, 0), (900, 0, None)], cycles=6000, pins=[0], stack='am230x:sda=0', show='am230x', rate=1e6, scale=60,
         judge=same(['Start', 'Response', 'Byte: 0x02', 'Byte: 0x8c', 'Humidity: 65.2 %', 'Byte: 0x01', 'Byte: 0x5f', 'Temperature: 35.1 °C', 'Byte: 0xee', 'Checksum: OK', 'End'],
                    lambda o: [x for x in o if not x.startswith('Bit')]),
         note='the test plays the reader: it holds the line low for 900 cycles and lets go'),
    dict(name='dsi', title='DSI lighting interface: three dimming levels', prog='sv:dsi', params=dict(H=50), host=[0x80, 0xff, 0x33], cycles=5500, pins=[8],
         stack='dsi:dsi=0', show='dsi', rate=50 / 833.35e-6 * 1.001, scale=1000,
         judge=same(['Data: 80', 'Level: 50%', 'Data: FF', 'Level: 100%', 'Data: 33', 'Level: 20%'], lambda o: [x for x in o if x.startswith(('Data', 'Level'))])),
    dict(name='qi', title='Qi wireless charging, what the phone tells the pad (biphase, 2 kbit/s): four packets, parity and checksum made on the chip', prog='fw:qi', start='qi',
         params=dict(H=60), host=[b for p in QI for b in [len(p)] + p], feed=(9, 2500), cycles=37000, pins=[8], stack='qi:qi=0', show='qi', rate=240000, scale=250,
         judge=same(['01', '80', '81', 'Signal Strength: 128', 'Checksum OK', '71', '12', '00', '42', '12', '34', '56', '78', '29',
                     'Identification: Version = 1.2, Manufacturer = 0042, Device = 12345678', 'Checksum OK', '03', 'fe', 'fd', 'Control Error: -2', 'Checksum OK',
                     '02', '01', '03', 'End Power Transfer: Charge Complete', 'Checksum OK'],
                    lambda o: [x for x in o if x not in ('0', '1', 'Start bit', 'Stop bit', 'Parity bit')]),
         note="a wrong parity bit would be reported as 'Parity error' in place of a byte's 'Parity bit', and the comparison would not let it pass"),
    dict(name='rc_switch', title='PT2262 remote-control code (433 MHz socket switches): twelve three-state pins, sent four times', prog='sv:rc_switch', params=dict(U=10),
         host=[0x34, 0x33, 0xfc], cycles=5500, pins=[8], stack='rc_encode:data=0:remote=maplin_l95ar', show='rc_encode', rate=10 / 350e-6, scale=2100,
         judge=same(['0', '1', 'f', '0', '0', '1', '0', '1', '1', '1', '1', '0', 'Addr 1:on 2:off 3:off 4:on 5:on 6:off', 'Button A ON/OFF', 'Sync'] * 4,
                    lambda o: [x for x in o if not x.startswith('A') or x.startswith('Addr')])),
    dict(name='maple', title='Maple bus (Dreamcast controllers), 2 Mbit/s on two lines that swap the roles of clock and data: two frames, checksum made on the chip',
         prog='fw:maple', start='maple', host=[4, 0x00, 0x00, 0x20, 0x01, 8, 0x01, 0x20, 0x00, 0x05, 0xde, 0xad, 0xbe, 0xef], cycles=4500, pins=[8, 9],
         stack='maple_bus:sdcka=0:sdckb=1', show='maple_bus', rate=60e6, scale=1,
         judge=same(['Start pattern', 'Size: 00', 'SrcAP: 00', 'DstAP: 20', 'Cmd: 01', 'Cksum: 21', 'End pattern',
                     'Start pattern', 'Size: 01', 'SrcAP: 20', 'DstAP: 00', 'Cmd: 05', 'Data: DE', 'Data: AD', 'Data: BE', 'Data: EF', 'Cksum: 06', 'End pattern'],
                    lambda o: [x for x in o if not x.startswith('Bit')]),
         note="a wrong checksum would add 'Cksum error', a miscounted frame 'Size error'"),
    dict(name='pdi', title='PDI, the programming interface of AVR XMEGA chips, as the programmer: reset, guard time, the NVM key, a write', prog='fw:pdi', start='pdi',
         host=[0xc1, 0x59, 0xc2, 0x02, 0xe0, 0x12, 0x89, 0xab, 0x45, 0xcd, 0xd8, 0x88, 0xff, 0x4c, 0xca, 0x01, 0x00, 0x01, 0x43], feed=(13, 9000), cycles=6000, pins=[8, 9],
         stack='avr_pdi:reset=0:data=1', show='avr_pdi=opcode:data-prog:data-dev:pdi-break:cmd-data:parity-err:stop-err:break', rate=60e6, scale=1,
         judge=same(['Insn: STCS reset, i1', 'Data: 0x59', 'STCS reset 0x59', 'Insn: STCS ctrl, i1', 'Data: 0x02', 'STCS ctrl 0x02', 'Insn: KEY i8',
                     'Data: 0xff88d8cd45ab8912', 'KEY 0xff88d8cd45ab8912', 'Insn: STS a4, i1', 'Data: 0x010001ca', 'Data: 0x43', 'STS 0x010001ca 0x43']),
         note='the clock runs on between bytes, as the interface requires'),
    dict(name='gpib', title='GPIB (IEEE-488) as controller and talker, with the three-wire handshake: address a listener, send it "*IDN?"', prog='fw:gpib', start='gpib',
         host=[1, 0x3f, 1, 0x40, 1, 0x24] + [x for ch in b'*IDN?' for x in (0, ch)] + [2, 10], feed=(6, 300), cycles=1500, pins=[0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10],
         device=gpib_listener, stack='ieee488:dio1=0:dio2=1:dio3=2:dio4=3:dio5=4:dio6=5:dio7=6:dio8=7:dav=8:eoi=9:atn=10', show='ieee488', rate=60e6, scale=1,
         judge=same(['/3f', 'Unlisten', '/40', 'Talk 0', '/24', 'Listen 4', '2a', '*', '49', 'I', '44', 'D', '4e', 'N', '3f', '?', '0a', '[LF]', 'EOI', '*IDN?[LF]']),
         note='the test plays the listener: it answers each DAV edge on NRFD and NDAC'),
    dict(name='sdcard', title='SD card command line, both ends on the chip: a host thread sends four commands, a card thread checks each CRC-7 and answers', prog='fw:sdcard', start='host', od=1,
         host=[0, 0x40, 0, 0, 0, 0, 1, 0x48, 0, 0, 0x01, 0xaa, 1, 0x77, 0, 0, 0, 0, 1, 0x69, 0x40, 0x10, 0, 0], feed=(6, 9000), cycles=4000, pins=[0, 1],
         stack='sdcard_sd:cmd=0:clk=1', show='sdcard_sd', rate=60e6, scale=1,
         judge=same(['Command: GO_IDLE_STATE (0)', 'Argument: 0x00000000', 'CRC: 0x4a', 'CMD0 (GO_IDLE_STATE): Reset all SD cards',
                     'Command: SEND_IF_COND (8)', 'Argument: 0x000001aa', 'CRC: 0x43', 'CMD8 (SEND_IF_COND): Send interface condition to card',
                     'Command: SEND_IF_COND (8)', 'Argument: 0x000001aa', 'CRC: 0x9', 'Reply: R7', 'Voltage accepted: 2.7-3.6V',
                     'Command: APP_CMD (55)', 'Argument: 0x00000000', 'CRC: 0x32', 'CMD55 (APP_CMD): Next command is an application-specific command',
                     'Command: Non-existant (55)', 'Argument: 0x00000120', 'CRC: 0x41', 'Reply: R1',
                     'Command: SD_SEND_OP_COND (41)', 'Argument: 0x40100000', 'CRC: 0x66', 'ACMD41 (SD_SEND_OP_COND): Send HCS info and activate the card init process', 'Reply: R3'],
                    lambda o: [x for x in o if x.startswith(('Command:', 'Argument:', 'CRC:', 'Reply:', 'CMD', 'ACMD', 'Voltage accepted'))]),
         note="the decoder prints each CRC-7 without checking it: 0x4a, 0x43 and 0x32 for the three commands, 0x09 and 0x41 for the two answers are the bytes 95, 87, 65, 13 and 83 known from every SD card bring-up; and the card thread answers only a command whose CRC it has checked itself"),
    dict(name='modbus', title='Modbus RTU, 115,200 baud: two requests, each with the CRC the chip computes', prog='fw:modbus', start='modbus',
         host=[6, 0x01, 0x03, 0x00, 0x6b, 0x00, 0x03, 6, 0x11, 0x06, 0x00, 0x01, 0x00, 0x03], cycles=140000, pins=[8],
         stack='uart:rx=0:baudrate=115200,modbus:cschannel=RX:scchannel=TX', show='modbus', rate=60e6, scale=1,
         judge=same(['Slave ID: 1', 'Function 3: Read Holding Registers', 'Start at address 0x6B / 30108', 'Read 3 units of data', 'CRC correct',
                     'Slave ID: 17', 'Function 6: Write Single Register', 'Address 0x1 / 30001', 'Register Value 0x3 / 3', 'CRC correct'])),
    dict(name='spdif', title='S/PDIF digital audio (IEC 60958), biphase-mark at 6 Mbit/s of cells: 46,875 Hz stereo', prog='fw:spdif', start='spdif', params=dict(BLOCK=4),
         host=[b for x in SPDIF for b in (x & 255, x >> 8)], feed=(8, 1500), cycles=4000, pins=[8], trim=True,
         stack='spdif:data=0', show='spdif=samples:preamble:parity', rate=60e6, scale=1, judge=spdif(SPDIF, 4),
         note='a block is four frames in the test and 192 on a board, so that the test sees the preamble that starts a block come round'),
    dict(name='usbpd', title='USB Power Delivery on the CC wire (biphase-mark, 4b5b, CRC-32): a source offers 5 V and 9 V, a sink asks for 9 V, and is acknowledged',
         prog='fw:usbpd', start='pd', host=pd_msg(0x2161, 0x0801912c, 0x0002d12c) + pd_msg(0x1042, 0x2004b12c) + pd_msg(0x0041), feed=(14, 2000), cycles=178000, pins=[8],
         stack='usb_power_delivery:cc1=0', show='usb_power_delivery', rate=60e6, scale=1,
         judge=same(['Preamble', 'SYNC-1', 'SYNC-1', 'SYNC-1', 'SYNC-2', 'SOP', 'H:2161', '(r2) SRC[0]: SOURCE CAP', '[0]0801912c', '[1] [Fixed] 5V 3A (15W) [unconstrained]',
                     '[1]0002d12c', '[2] [Fixed] 9V 3A (27W)', 'CRC:00f62e2e', 'EOP', 'EOP',
                     'Preamble', 'SYNC-1', 'SYNC-1', 'SYNC-1', 'SYNC-2', 'SOP', 'H:1042', '(r2) SNK[0]: REQUEST', '[0]2004b12c', '[1] (PDO #2: Fixed 9V) 3A (operating) / 3A (max)',
                     'CRC:e2c8fc2b', 'EOP', 'EOP',
                     'Preamble', 'SYNC-1', 'SYNC-1', 'SYNC-1', 'SYNC-2', 'SOP', 'H:0041', '(r2) SNK[0]: GOOD CRC', 'CRC:a8bb6cbb', 'EOP', 'EOP'],
                    lambda o: [x for x in o if not x.startswith('0x')]),
         note="the decoder checks each CRC-32 itself and would add a warning, which the comparison would not let pass"),
    dict(name='flexray', title='FlexRay, 10 Mbit/s (six clock cycles to the bit): two frames, each with the 24-bit CRC the chip computes',
         prog='fw:flexray', start='flexray', host=flexray_frame(0x123, [0xde, 0xad, 0xbe, 0xef], cycle=5, sync=1, startup=1) + flexray_frame(7, list(range(1, 9)), cycle=6),
         feed=(10, 1600), cycles=3000, pins=[8], stack='flexray:channel=0', show='flexray', rate=60e6, scale=1,
         judge=same(['Transmission start sequence', 'Reserved bit: 0', 'Payload preamble indicator: 0', 'Null frame indicator: data frame', 'Sync frame indicator: 1',
                     'Startup frame indicator: 1', 'Frame ID: 291', 'Payload length: 2', 'Header CRC: 0x60C (OK)', 'Cycle: 5', 'Data byte 0: 0xde', 'Data byte 1: 0xad',
                     'Data byte 2: 0xbe', 'Data byte 3: 0xef', 'Frame CRC: 0x800245 (OK)', 'Frame end sequence', 'Channel idle delimiter',
                     'Transmission start sequence', 'Reserved bit: 0', 'Payload preamble indicator: 0', 'Null frame indicator: data frame', 'Sync frame indicator: 0',
                     'Startup frame indicator: 0', 'Frame ID: 7', 'Payload length: 4', 'Header CRC: 0x730 (OK)', 'Cycle: 6'] + [f'Data byte {i}: 0x{i + 1:02x}' for i in range(8)]
                    + ['Frame CRC: 0x711919 (OK)', 'Frame end sequence', 'Channel idle delimiter'], lambda o: [x for x in o if len(x) > 6])),
    dict(name='parallel', title='Parallel port: eight data lines and a strobe, 5 MHz', prog='fw:parallel', start='par', host=list(b'Moirai\n'), cycles=400, pins=[8, 0, 1, 2, 3, 4, 5, 6, 7],
         stack='parallel:clk=0:d0=1:d1=2:d2=3:d3=4:d4=5:d5=6:d6=7:d7=8', show='parallel=items', rate=60e6, scale=1, judge=same(['4d', '6f', '69', '72', '61', '69']),
         note='the decoder reports a byte when the next one is strobed, so a seventh is sent'),
]

def source(e):
    """(the program's assembly, its start label or None)"""
    import os, mosv
    here = os.path.dirname(os.path.abspath(__file__)); kind, name = e['prog'].split(':')
    if kind == 'fw': return open(os.path.join(here, '..', 'fw', name + '.s')).read(), e['start']
    return mosv.compile_sv(open(os.path.join(here, '..', 'sv', name + '.sv')).read(), e.get('params'))[0], None

if __name__ == '__main__':
    import os, sys
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import mosv, moasm
    print('| Protocol | Program | Words | Run at | sigrok decoders |'); print('|---|---|---|---|---|')
    for e in ZOO:
        asm, start = source(e); n = len(moasm.Asm(asm, defs=e.get('params') if start else None).words)
        kind, name = e['prog'].split(':'); path = f'fw/{name}.s' if kind == 'fw' else f'sv/{name}.sv'
        sc = 'real speed' if e['scale'] == 1 else 'any speed' if not e['scale'] else f"1/{e['scale']:,} of real time"
        print(f"| {e['title']} | `{path}` | {n} | {sc} | `{e['stack'].split(':')[0]}`" + ''.join(f', `{x.split(":")[0]}`' for x in e['stack'].split(',')[1:]) + ' |')
