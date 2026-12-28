# SPDX-License-Identifier: Apache-2.0
"""Protocols whose judge is somebody else's decoder.

Each entry is a program, what the host sends it, and what sigrok's protocol decoders (tools/sigrok.py) must
report from the pins.  test/test.py runs them on the chip (decoded_by_sigrok); tools/svtest.py runs the ones
written in SystemVerilog through the three-way comparison as well.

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

def stepper(out):
    # five steps one way, three back; the decoder reports a step when the next one comes, so the last is not there
    pos = [int(x.split()[0]) for x in out if x.endswith(' steps')]
    return None if pos == [1, 2, 3, 4, 5, 4, 3] else f'sigrok reports positions {pos}'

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
]

if __name__ == '__main__':
    import os, sys
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import mosv, moasm
    print('| Protocol | Program | Words | Run at | sigrok decoders |'); print('|---|---|---|---|---|')
    for e in ZOO:
        src = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'sv', e['prog'][3:] + '.sv')
        asm, m = mosv.compile_sv(open(src).read(), e.get('params')); n = len(moasm.Asm(asm).words)
        sc = 'real speed' if e['scale'] == 1 else 'any speed' if not e['scale'] else f"1/{e['scale']:,} of real time"
        print(f"| {e['title']} | `sv/{e['prog'][3:]}.sv` | {n} | {sc} | `{e['stack'].split(':')[0]}`" + ''.join(f', `{x.split(":")[0]}`' for x in e['stack'].split(',')[1:]) + ' |')
