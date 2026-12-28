# SPDX-License-Identifier: Apache-2.0
"""Other people's eyes: sigrok's protocol decoders (libsigrokdecode) read what the chip did at its pins.

The tests of this project compare the chip with models written here, from the same reading of each protocol's
rules as the programs.  sigrok's decoders were written by others, for logic analysers, and know nothing of
this chip.  Where one exists for a protocol, the test hands it the levels of the pins, one sample per clock
cycle, and compares what it reports with what was sent.

Needs sigrok-cli (apt install sigrok-cli).  Without it, decode() returns None and the tests say so and go
on; with SIGROK=required in the environment (as in .github/workflows/test.yaml) its absence is an error.
"""
import os, shutil, subprocess, tempfile

def available(): return shutil.which('sigrok-cli') is not None

def decode(channels, stack, show, rate=60_000_000):
    """channels: lists of levels, one entry per clock cycle; channel k is sigrok's channel k.
    stack: the decoder stack as sigrok-cli -P takes it; show: which annotations (-A).
    Returns the annotation texts in order, or None if sigrok-cli is not installed."""
    if not available():
        if os.environ.get('SIGROK') == 'required': raise RuntimeError('sigrok-cli is not installed')
        return None
    n = min(len(c) for c in channels)
    width = (len(channels) + 7) // 8                     # sigrok's raw format: whole bytes per sample, low byte first
    data = b''.join(sum((ch[i] & 1) << k for k, ch in enumerate(channels)).to_bytes(width, 'little') for i in range(n))
    with tempfile.NamedTemporaryFile(suffix='.bin', delete=False) as f: f.write(data); name = f.name
    try:
        r = subprocess.run(['sigrok-cli', '-i', name, '-I', f'binary:numchannels={len(channels)}:samplerate={rate}',
                            '-P', stack, '-A', show], capture_output=True, text=True, timeout=600)
    finally: os.unlink(name)
    if r.returncode: raise RuntimeError(f'sigrok-cli: {r.stderr.strip()[-400:]}')
    return [l.split(': ', 1)[1] if ': ' in l else l for l in r.stdout.splitlines() if l.strip()]

def hexs(data): return ' '.join(f'{x:02X}' for x in data)

def usb_requests(dp, dm):
    """Control transfers as sigrok's usb_signalling, usb_packet and usb_request decoders see them on the two
    lines of a full-speed port: 'SETUP in: [ setup bytes ][ data bytes ] : ACK' and the like."""
    return decode([dp, dm], 'usb_signalling:dp=0:dm=1:signalling=full-speed,usb_packet:signalling=full-speed,usb_request', 'usb_request')
