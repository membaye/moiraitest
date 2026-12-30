#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""The tests in ten parts of about equal length, for the gate-level runs with delays (the gl_sdf job of the
gds workflow), which are some eight times slower than a run at zero delay and would not fit one job.

    python3 parts.py <k>      prints COCOTB_TESTCASE=... and, for a part of the sigrok test, ZOO=...
    python3 parts.py          checks that every test in test.py and every entry of tools/zoo.py is in exactly one part

The seconds are what each test took at zero delay on the netlist (CI, 30 December)."""
import os, re, sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '../tools'))

PARTS = [
    ['uart_fast'],                                                                                    # 915 s
    ['bring_up', 'an_edge_every_clock', 'host_port', 'host_port_says_what_it_dropped'],              # 993
    ['usb_keyboard', 'loop_delay', 'ps2_host'],                                                      # 966
    ['usb_full_speed_device', 'ethernet_10base_t'],                                                  # 1083
    ['four_more_from_systemverilog', 'autobaud_by_race', 'record_on_chip_replay_in_model', 'three_at_once'],   # 989
    ['can_three_nodes', 'spi_flash_emulator', 'systemverilog_programs', 'trace_with_a_program_as_trigger',
     'quad_spi_flash', 'i2c_from_systemverilog'],                                                    # 1001
    ['onewire_from_systemverilog', 'swd_host', 'eeprom_emulator', 'self_test_on_internal_wires', 'usb_low_speed',
     'spi_target', 'i2c_controller', 'spi_all_modes', 'jtag_controller', 'spi_at_10_mhz', 'i2c_target',
     'host_read_while_the_trace_is_busy', 'uart_from_systemverilog', 'uart_full_duplex'],            # 1085
    ['decoded_by_sigrok'], ['decoded_by_sigrok'], ['decoded_by_sigrok'],                             # 2288 in three
]
SIGROK = [k for k, p in enumerate(PARTS) if p == ['decoded_by_sigrok']]


def zoo_parts():
    """The sigrok test's entries in as many heaps as it has parts, longest first into the lightest heap."""
    import zoo
    heaps = [[0, []] for _ in SIGROK]
    for e in sorted(zoo.ZOO, key=lambda e: -e['cycles']):
        h = min(heaps, key=lambda h: h[0]); h[0] += e['cycles'] + 2000; h[1].append(e['name'])
    return [h[1] for h in heaps]


if __name__ == '__main__':
    if len(sys.argv) > 1:
        k = int(sys.argv[1]); print('COCOTB_TESTCASE=' + ','.join(PARTS[k]))
        if k in SIGROK: print('ZOO=' + ','.join(zoo_parts()[SIGROK.index(k)]))
    else:
        import zoo
        here = os.path.dirname(os.path.abspath(__file__))
        tests = re.findall(r'@cocotb\.test\([^)]*\)\s*\nasync def (\w+)', open(os.path.join(here, 'test.py')).read())
        mine = [t for k, p in enumerate(PARTS) for t in p if not (k in SIGROK[1:])]
        assert sorted(mine) == sorted(tests), (sorted(set(tests) - set(mine)), sorted(set(mine) - set(tests)))
        z = [n for p in zoo_parts() for n in p]; assert sorted(z) == sorted(e['name'] for e in zoo.ZOO)
        print('%d tests in %d parts; the sigrok test\'s %d entries in %d' % (len(tests), len(PARTS), len(z), len(SIGROK)))
