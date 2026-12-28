#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""mosv: a subset of SystemVerilog testbench code, compiled to Moirai.

    python3 tools/mosv.py prog.sv            print the assembly
    python3 tools/mosv.py prog.sv -o prog.s  write it
    python3 tools/mosv.py prog.sv -x prog.hex  write the program image
    python3 tools/mosv.py prog.sv -D BIT=26    with another value for a localparam

The source is ordinary procedural SystemVerilog and runs unchanged in a
simulator (tools/svcheck.py runs it in Icarus Verilog and compares pin for
pin).  What the chip offers maps on to it one to one:

    #n  #(expr)                     the thread's time advances
    @(posedge p) @(negedge p) @(p)  the next edge after now
    wait (p)  wait (!p)             a level, now or later
    fork ... join                   spin every branch, wait for all of them
    fork ... join_any  disable fork the first branch to finish takes over
    fork ... join_none              spin and carry on
    disable fork                    kill every descendant
    host_get(ch, v)  host_put(ch, v)  host_put16(ch, v)  host_sig(n)

Ports are pins: give each a number with (* pin = N *).  Variables are 16 bits.
docs/COMPILER.md has the whole subset and what it leaves out.
"""
import re, sys, argparse, os

class SvError(Exception): pass
SIZED = {}          # sized number literals of the source, by object: (the node, its width)

# ---------------------------------------------------------------- tokens
TOK = re.compile(r"""
    (?P<ws>\s+|//[^\n]*|/\*.*?\*/|`(?:timescale|include|default_nettype)[^\n]*)
  | (?P<attr>\(\*.*?\*\))
  | (?P<str>"(?:[^"\\]|\\.)*")
  | (?P<num>\d*\s*'[sS]?[bBhHdDoO]\s*[0-9a-fA-FxXzZ_?]+|'[01zZxX]|\d[\d_]*)
  | (?P<id>[A-Za-z_$][\w$]*)
  | (?P<op><<=|>>=|\+\+|--|==|!=|<=|>=|&&|\|\||<<|>>|\+=|-=|&=|\|=|\^=|::|[-+*/%&|^~!<>=?:;,.(){}\[\]\#@])
""", re.S | re.X)

def lex(text):
    out, i, line = [], 0, 1
    while i < len(text):
        m = TOK.match(text, i)
        if not m: raise SvError(f'line {line}: cannot read {text[i:i+20]!r}')
        k = m.lastgroup; s = m.group()
        if k != 'ws': out.append((k, s, line))
        line += s.count('\n'); i = m.end()
    out.append(('eof', '', line))
    return out

def number(s):
    """Value of a literal; 'z' for a high-impedance one."""
    s = s.replace('_', '').replace(' ', '')
    if "'" not in s: return int(s)
    body = s.split("'")[1].lstrip('sS')
    if body[0] in '01zZxX' and len(body) == 1: return 'z' if body in 'zZ' else int(body) if body in '01' else 0
    base = {'b': 2, 'h': 16, 'd': 10, 'o': 8}[body[0].lower()]; d = body[1:]
    if set(d.lower()) <= set('z?'): return 'z'
    return int(d, base)

# ---------------------------------------------------------------- parser
class Parser:
    def __init__(s, text): s.t = lex(text); s.i = 0
    def peek(s, k=0): return s.t[s.i + k][1]
    def kind(s): return s.t[s.i][0]
    def line(s): return s.t[s.i][2]
    def err(s, msg): raise SvError(f'line {s.line()}: {msg}')
    def next(s): s.i += 1; return s.t[s.i - 1][1]
    def eat(s, x):
        if s.peek() != x: s.err(f'expected {x!r}, found {s.peek()!r}')
        s.i += 1
    def opt(s, x):
        if s.peek() == x: s.i += 1; return True
        return False
    def ident(s):
        if s.kind() != 'id': s.err(f'expected a name, found {s.peek()!r}')
        return s.next()

    def typ(s):
        """Skip a type; True if one was there."""
        got = False
        while s.peek() in ('logic', 'wire', 'reg', 'int', 'integer', 'byte', 'bit', 'unsigned', 'signed', 'tri', 'shortint', 'automatic', 'static'):
            s.next(); got = True
        if s.peek() == '[':
            while s.next() != ']': pass
            got = True
        return got

    def module(s):
        while s.peek() != 'module':
            if s.kind() == 'eof': s.err('no module found')
            s.next()
        s.eat('module'); m = dict(name=s.ident(), ports=[], params={}, vars=[], initials=[], tasks={}, od=set())
        if s.opt('('):
            d = None
            while not s.opt(')'):
                pin = None; od = False
                if s.kind() == 'attr':
                    at = s.next(); a = re.search(r'pin\s*=\s*(\d+)', at); od = bool(re.search(r'\bopen_drain\b', at))
                    if a: pin = int(a[1])
                if s.peek() in ('input', 'output', 'inout'): d = s.next()
                s.typ(); n = s.ident(); m['ports'].append((n, d, pin, s.line())); s.opt(',')
                if od: m['od'].add(n)
        s.eat(';')
        while not s.opt('endmodule'):
            if s.kind() == 'eof': s.err('endmodule missing')
            if s.opt('import'):
                while s.next() != ';': pass
            elif s.peek() in ('localparam', 'parameter'):
                s.next(); s.typ()
                while True:
                    n = s.ident(); s.eat('='); m['params'][n] = s.expr()
                    if not s.opt(','): break
                s.eat(';')
            elif s.peek() == 'initial': s.next(); m['initials'].append(s.stmt())
            elif s.peek() == 'task': s.task(m)
            elif s.typ(): m['vars'] += s.decl_tail()
            else: s.err(f'{s.peek()!r} is not something mosv compiles at module level')
        return m

    def decl_tail(s):
        out = []
        while True:
            ln = s.line(); n = s.ident(); init = s.expr() if s.opt('=') else None; out.append((n, init, ln))
            if not s.opt(','): break
        s.eat(';'); return out

    def task(s, m):
        s.eat('task'); s.typ(); n = s.ident(); args = []
        if s.opt('('):
            while not s.opt(')'):
                d = s.next() if s.peek() in ('input', 'output') else 'input'
                if d != 'input': s.err('task arguments must be inputs; return results in module variables')
                s.typ(); args.append(s.ident()); s.opt(',')
        s.eat(';'); body = []; loc = []
        while not s.opt('endtask'):
            j = s.i
            if s.typ() and s.kind() == 'id' and s.peek(1) in (';', ',', '='): loc += s.decl_tail()
            else: s.i = j; body.append(s.stmt())
        m['tasks'][n] = dict(args=args, locals=loc, body=('block', body, []))

    def stmt(s):
        ln = s.line(); p = s.peek()
        if p == 'begin':
            s.next()
            if s.opt(':'): s.ident()
            body, decl = [], []
            while not s.opt('end'):
                j = s.i
                if s.typ() and s.kind() == 'id' and s.peek(1) in (';', ',', '='): decl += s.decl_tail()
                else: s.i = j; body.append(s.stmt())
            if s.opt(':'): s.ident()
            return ('block', body, decl, ln)
        if p == '#':
            s.next()
            if s.opt('('): d = s.expr(); s.eat(')')
            elif s.kind() == 'num': d = ('num', number(s.next()))
            else: d = ('id', s.ident())
            if s.opt(';'): return ('delay', d, ln)
            return ('block', [('delay', d, ln), s.stmt()], [], ln)
        if p == '@':
            s.next(); s.eat('('); e = 'any'
            if s.peek() in ('posedge', 'negedge'): e = s.next()[:3]
            n = s.ident(); s.eat(')')
            w = ('edge', e, n, ln)
            if s.opt(';'): return w
            return ('block', [w, s.stmt()], [], ln)
        if p == 'wait':
            s.next(); s.eat('('); c = s.expr(); s.eat(')'); s.eat(';'); return ('wait', c, ln)
        if p == 'if':
            s.next(); s.eat('('); c = s.expr(); s.eat(')'); a = s.stmt(); b = s.stmt() if s.opt('else') else None
            return ('if', c, a, b, ln)
        if p == 'while': s.next(); s.eat('('); c = s.expr(); s.eat(')'); return ('while', c, s.stmt(), ln)
        if p == 'forever': s.next(); return ('forever', s.stmt(), ln)
        if p == 'repeat': s.next(); s.eat('('); c = s.expr(); s.eat(')'); return ('repeat', c, s.stmt(), ln)
        if p == 'fork':
            s.next(); br = []
            while s.peek() not in ('join', 'join_any', 'join_none'): br.append(s.stmt())
            return ('fork', br, s.next(), ln)
        if p == 'disable': s.next(); s.eat('fork'); s.eat(';'); return ('cut', ln)
        if p == 'return': s.next(); s.eat(';'); return ('return', ln)
        if p == ';': s.next(); return ('block', [], [], ln)
        if s.kind() == 'id':
            n = s.next()
            if s.peek() == '(' or n.startswith('$'):
                args = []
                if s.opt('('):
                    while not s.opt(')'): args.append(s.expr()); s.opt(',')
                s.eat(';'); return ('call', n, args, ln)
            if s.peek() in ('++', '--'):
                o = s.next()[0]; s.eat(';'); return ('assign', n, ('bin', o, ('id', n), ('num', 1)), ln)
            o = s.next()
            if o == '=' or o == '<=': e = s.expr()
            elif o in ('+=', '-=', '&=', '|=', '^=', '<<=', '>>='): e = ('bin', o[:-1], ('id', n), s.expr())
            else: s.err(f'cannot read the statement at {n} {o}')
            s.eat(';'); return ('assign', n, e, ln)
        s.err(f'{p!r} is not a statement mosv compiles')

    LEVELS = [('||',), ('&&',), ('|',), ('^',), ('&',), ('==', '!='), ('<', '<=', '>', '>='), ('<<', '>>'), ('+', '-'), ('*', '/')]
    def expr(s, lv=0):
        if lv == len(s.LEVELS): return s.unary()
        a = s.expr(lv + 1)
        while s.peek() in s.LEVELS[lv]:
            o = s.next(); a = ('bin', o, a, s.expr(lv + 1))
        return a
    def unary(s):
        if s.peek() in ('!', '~', '-'):
            o = s.next(); return ('un', o, s.unary())
        if s.opt('('): e = s.expr(); s.eat(')'); return e
        if s.opt('{'):
            parts = [s.expr()]
            while s.opt(','): parts.append(s.expr())
            s.eat('}'); return ('cat', parts)
        if s.kind() == 'num':
            tok = s.next(); e = ('num', number(tok)); size = tok.split("'")[0].strip() if "'" in tok else ''
            if size.isdigit(): SIZED[id(e)] = (e, int(size))                  # 16'd5 is 16 bits wide; 5 and 'd5 are 32
            return e
        if s.kind() == 'str': return ('str', s.next())
        if s.kind() == 'id':
            n = s.next()
            if n.startswith('$'):
                if s.opt('('): s.eat(')')
                return ('sys', n)
            if s.peek() == '(':
                s.next(); args = []
                while not s.opt(')'): args.append(s.expr()); s.opt(',')
                return ('fn', n, args)
            if s.opt('['):
                hi = s.expr(); lo = s.expr() if s.opt(':') else hi; s.eat(']'); return ('sel', n, hi, lo)
            return ('id', n)
        s.err(f'cannot read the expression at {s.peek()!r}')

# ---------------------------------------------------------------- code generation
ALUOP = {'+': 'add', '-': 'sub', '&': 'and', '|': 'or', '^': 'xor', '<<': 'shl', '>>': 'shr'}
COMM = ('+', '&', '|', '^')
CAN_ADVANCE = ('pin', 'out', 'in', 'push', 'pushw', 'sig', 'nop', 'spin', 'outw', 'inw')
CAN_LOOP = ('pin', 'out', 'in', 'nop')

class Ins:
    def __init__(s, text, ln=0, note=''): s.text = text; s.adv = ''; s.loop = ''; s.ln = ln; s.note = note
    def op(s): return s.text.split()[0]

class Compiler:
    def __init__(s, m, src='', params=None):
        s.m = m; s.src = src.splitlines(); s.code = []; s.later = []; s.nlab = 0
        s.pins = {}; s.vars = {}; s.used = {}; s.ever = {}; s.session = 0; s.ctx = 0; s.nfork = 0; s.loops = 0
        s.sess = {0: dict(parent=None, fork=0, kind='root', live=set(), ever=set(), brk=False, frame=0)}
        for n, d, pin, ln in m['ports']:
            if pin is None: raise SvError(f'line {ln}: port {n} needs a pin number: (* pin = N *)')
            if not 0 <= pin < 32: raise SvError(f'line {ln}: pin {pin} is outside 0..31')
            if d == 'inout': raise SvError(f'line {ln}: {n}: for a pin that is both driven and read, give the pin two ports, '
                                           f'an output and an input with the same pin number (see docs/COMPILER.md)')
            if d == 'output' and any(q == pin and e == 'output' for q, e in s.pins.values()):
                raise SvError(f'line {ln}: pin {pin} already has an output port')
            if n in m['od'] and d != 'output': raise SvError(f'line {ln}: open_drain goes on the output port of a pin')
            s.pins[n] = (pin, d)
        m['od_mask'] = sum(1 << s.pins[n][0] for n in m['od'])
        if m['od_mask'] >> 8: raise SvError('open_drain is for pins 0 to 7')
        s.params = {}
        for n, e in m['params'].items(): s.params[n] = (params or {}).get(n, s.const(e, need=True)) if n in (params or {}) else s.const(e, need=True)
        for n in (params or {}):
            if n not in m['params']: raise SvError(f'{n} is not a parameter of the module')
        for n, init, ln in m['vars']: s.declare(n, ln, glob=True)
        s.pool = {}; s.ret = []; s.active = []; s.in_task = 0; s.pending_any = None; s.bodies = {}
        s.inits = [(n, i, l) for n, i, l in m['vars'] if i is not None]

    # ---- names and registers
    # Eight register numbers.  Variables of the module and of initial blocks are frame 0's (g7 downward), so every
    # thread sees them whatever frame it runs in.  Task arguments, long delays, loop counters and values being worked
    # out are the running frame's (r0 upward).
    #
    # Two threads may use the same number for a counter or a value only if they cannot disturb each other:
    #   - a thread waiting at a join, and its branches, as long as the branches keep off what was in use at the fork;
    #   - branches of different forks of one thread, when the earlier fork has ended (not join_none);
    #   - threads in different frames.
    # Branches of one fork, and anything beside a join_none, get different numbers.
    def err(s, ln, msg): raise SvError(f'line {ln}: {msg}')
    def label(s, hint='L'): s.nlab += 1; return f'{hint}{s.nlab}'
    def subtree(s, y):
        out = set(s.sess[y]['ever'])
        for z, sz in s.sess.items():
            if sz['parent'] == y and not sz['brk']: out |= s.subtree(z)
        return out
    def forbidden(s):
        out = set(); x = s.session
        while True:
            sx = s.sess[x]; a = sx['parent']
            if a is None or sx['brk']: return out
            out |= s.sess[a]['ever'] if sx['kind'] == 'join_none' else sx['live']
            for y, sy in s.sess.items():
                if sy['parent'] == a and y != x and not sy['brk'] and (sy['fork'] == sx['fork'] or 'join_none' in (sy['kind'], sx['kind'])):
                    out |= s.subtree(y)
            x = a
    def take(s, what, ln, glob=False, keep=False):
        no = set().union(*[v['ever'] for v in s.sess.values()]) if keep else s.forbidden()
        for i in (range(7, -1, -1) if glob else range(8)):
            if i in s.used or i in no: continue
            s.used[i] = what
            if not keep: s.sess[s.session]['ever'].add(i)
            r = ('g' if glob else 'r') + str(i); s.ever.setdefault(i, set()).add(f'{r} {what}'); return r
        s.err(ln, 'out of registers: there are eight for variables, task arguments, long delays, loop counters and values in progress'
                  f' (in use here: {", ".join(sorted(set(map(str, s.used.values()))))}' + (f'; {len(no - set(s.used))} more are kept for threads running beside this one' if no - set(s.used) else '') + ')')
    def free(s, r): s.used.pop(int(r[1]), None)
    def declare(s, n, ln, glob):
        if n in s.vars or n in s.pins or n in s.params: s.err(ln, f'{n} is declared twice')
        s.vars[n] = s.take(n, ln, glob, keep=True)
    def const(s, e, need=False):
        """Value of a constant expression, or None."""
        k = e[0]
        if k == 'num': return e[1]
        if k == 'id' and e[1] in s.params: return s.params[e[1]]
        if k == 'un':
            a = s.const(e[2])
            if isinstance(a, int): return {'-': -a, '~': ~a & 0xffff, '!': int(not a)}[e[1]]
        if k == 'bin':
            a, b = s.const(e[2]), s.const(e[3])
            if isinstance(a, int) and isinstance(b, int):
                try: return {'+': a + b, '-': a - b, '*': a * b, '/': a // b if b else 0, '&': a & b, '|': a | b, '^': a ^ b,
                             '<<': a << b, '>>': a >> b, '==': int(a == b), '!=': int(a != b), '<': int(a < b), '<=': int(a <= b),
                             '>': int(a > b), '>=': int(a >= b), '&&': int(bool(a and b)), '||': int(bool(a or b))}[e[1]]
                except (KeyError, ValueError, OverflowError): pass
        if need: raise SvError(f'a parameter must be a constant')
        return None
    def pin(s, n, ln, want=None):
        if n not in s.pins: s.err(ln, f'{n} is not a port')
        return n
    def rpin(s, n, ln):
        """A pin that is read.  Reading an output port would give the pin as it was LAT cycles ago, not the variable."""
        if s.pins[n][1] == 'output':
            s.err(ln, f'{n} is an output port and cannot be read; to read the pin, add an input port with the same pin number')
        return n
    def var(s, n, ln):
        if n not in s.vars: s.err(ln, f'{n} is not a variable' + (' (a port cannot be used as a number here)' if n in s.pins else ''))
        return s.vars[n]

    # ---- how wide Verilog works an expression out
    # The chip has 16 bits.  Verilog works an expression out as wide as its widest part, and a plain number is 32 bits
    # wide: in  v = (v + 1) >> 1  the carry out of bit 15 comes back in, and  v + 1 == 0  is never true.  Where bits
    # above 15 could reach the result, the compiler refuses and says how to write it so both agree.
    def width(s, e):
        k = e[0]
        if k == 'num': return SIZED[id(e)][1] if id(e) in SIZED and SIZED[id(e)][0] is e else 32
        if k == 'id': return 1 if e[1] in s.pins else 16 if e[1] in s.vars else 32
        if k == 'sys': return 64
        if k == 'sel':
            hi, lo = s.const(e[2]), s.const(e[3]); return hi - lo + 1 if isinstance(hi, int) and isinstance(lo, int) else 16
        if k == 'cat': return sum(s.width(x) for x in e[1])
        if k == 'un': return 1 if e[1] == '!' else s.width(e[2])
        if k == 'bin':
            if e[1] in ('==', '!=', '<', '<=', '>', '>=', '&&', '||'): return 1
            if e[1] in ('<<', '>>'): return s.width(e[2])
            return max(s.width(e[2]), s.width(e[3]))
        return 1
    def bound(s, e):
        """The largest value e can have when worked out without a width limit; None if it can go below zero."""
        c = s.const(e)
        if isinstance(c, int): return c if c >= 0 else None
        k = e[0]
        if k == 'id': return 1 if e[1] in s.pins else 0xffff
        if k == 'sel' or k == 'cat': return (1 << min(s.width(e), 64)) - 1
        if k == 'un': return 1 if e[1] == '!' else None
        if k == 'bin':
            o = e[1]
            if o in ('==', '!=', '<', '<=', '>', '>=', '&&', '||'): return 1
            a, b = s.bound(e[2]), s.bound(e[3])
            if o == '&': return min(x for x in (a, b) if x is not None) if (a is not None or b is not None) else None
            if a is None or b is None and o not in ('<<', '>>'): return None
            if o == '+': return a + b
            if o == '*': return a * b
            if o == '/': return a
            if o in ('|', '^'): return (1 << max(a.bit_length(), b.bit_length())) - 1
            n = s.const(e[3])
            if o == '<<': return a << (n if isinstance(n, int) and 0 <= n < 64 else 15)
            if o == '>>': return a >> n if isinstance(n, int) and n >= 0 else a
        return None if k == 'sys' or k == 'bin' else 1
    def spills(s, e):
        b = s.bound(e); return b is None or b > 0xffff
    def fits(s, e, ln, ctx=None, truth=False, span=False):
        """Refuse e if Verilog's wider arithmetic could give another answer than 16 bits do.  ctx: the width Verilog
        uses here (None: e's own).  truth: e is tested for being nonzero.  span: e is a delay or a count; there only
        going below zero is refused (a sum that passes 65535 wraps on the chip: COMPILER.md says so)."""
        if not isinstance(e, tuple) or isinstance(s.const(e), int) or s.const(e) == 'z': return
        def no(what):
            s.err(ln, f'{what}: Verilog works this out in more than 16 bits (a plain number is 32 bits wide, $time 64) and the chip in 16. '
                      "Give the numbers a size (16'd1), or put the part in a variable first")
        w = max(ctx or 0, s.width(e)); k = e[0]
        if truth and w > 16 and s.spills(e): no('a test of a value that can pass 65535 or go below zero')
        if span and w > 16 and s.bound(e) is None: no('a delay or count that can go below zero')
        if k == 'un':
            if e[1] == '!': return s.fits(e[2], ln, truth=True)
            return s.fits(e[2], ln, w)
        if k == 'cat':
            for x in e[1]: s.fits(x, ln)
            return
        if k != 'bin': return
        o, a, b = e[1], e[2], e[3]
        if o in ('&&', '||'): s.fits(a, ln, truth=True); return s.fits(b, ln, truth=True)
        if o in ('==', '!=', '<', '<=', '>', '>='):
            cw = max(s.width(a), s.width(b))
            if cw > 16 and (s.spills(a) or s.spills(b)): no('a comparison with a value that can pass 65535 or go below zero')
            s.fits(a, ln, cw); return s.fits(b, ln, cw)
        if o in ('>>', '/'):
            if w > 16 and s.spills(a): no(f'{o} of a value that can pass 65535 or go below zero')
            s.fits(a, ln, w); return s.fits(b, ln, truth=o == '>>')
        if o == '<<': s.fits(a, ln, w); return s.fits(b, ln, truth=True)
        s.fits(a, ln, w); s.fits(b, ln, w)

    # ---- emitting
    def emit(s, text, ln=0): s.code.append(Ins(text, ln)); s.code[-1].sess = s.session; return s.code[-1]
    def lab(s, name): s.code.append(name)
    def last(s): return s.code[-1] if s.code and isinstance(s.code[-1], Ins) else None
    def advance(s, adv, ln, regs=()):
        """Give the previous instruction this advance if it can carry one, else emit a nop."""
        p = s.last()
        ok = p and not p.adv and not p.loop and p.op() in CAN_ADVANCE
        if p and not p.adv and not p.loop and p.op() in set(ALUOP.values()) | {'mov', 'since'}:
            ok = not re.fullmatch(r'[rg]\d', p.text.split(',')[-1].strip())       # a register source shares its port with a register delay
        if ok and regs and re.search(rf'\b{regs[0]}\b', p.text): ok = False      # the delay is read before the instruction changes the register
        if ok and regs and regs[0][0] == 'r' and p.op() == 'frame': ok = False
        if ok: p.adv = adv
        else: s.emit('nop', ln).adv = adv

    # ---- delays
    def collect(s, st, out):
        """Every constant delay over 127 in a statement tree (tasks included)."""
        if not isinstance(st, tuple): return
        if st[0] == 'delay':
            c = s.const(st[1])
            if isinstance(c, int) and c > 127: out.append(c)
        elif st[0] == 'call' and st[1] in s.m['tasks']: s.collect(s.m['tasks'][st[1]]['body'], out)
        for x in st:
            if isinstance(x, tuple): s.collect(x, out)
            elif isinstance(x, list):
                for y in x: s.collect(y, out)
    FORMS = (('', lambda k: k), ('/2', lambda k: k // 2), ('/4', lambda k: k // 4), ('*1.5', lambda k: k + k // 2 & 0xffff))
    def build_pool(s):
        """Up to two registers hold the long delays used most; one register serves k, k/2, k/4 and 1.5 k.
        Any other long delay is loaded where it is used."""
        want = []
        for st in s.m['initials']: s.collect(st, want)
        todo = list(want)
        held = len(s.used) + sum(len(tk['args']) + len(tk['locals']) for tk in s.m['tasks'].values())
        room = max(0, min(2, 8 - held - 2))                     # leave two registers for counters and values
        while todo and len(s.pool) < room:
            cover = lambda k: sum(1 for d in todo if d in {f(k) for _, f in s.FORMS})
            best = max(sorted(set(todo)), key=lambda k: (cover(k), k))
            if cover(best) < 2 and s.pool: break
            s.pool[best] = s.take(f'the delay {best}', 0, keep=True)
            todo = [d for d in todo if d not in {f(best) for _, f in s.FORMS}]
    def load_pool(s):
        s.sess[s.session]['loads'] = True
        for k, r in s.pool.items(): s.emit(f'ldi {r}, {k}').pool = r
    def delay(s, e, ln):
        c = s.const(e)
        if c is not None:
            if c == 'z' or c < 0: s.err(ln, 'a delay must be a number of clock cycles')
            if c == 0: return
            if c <= 127: return s.advance(f'#{c}', ln)
            for k, r in s.pool.items():
                for suffix, f in s.FORMS:
                    if f(k) == c: return s.advance(f'#{r}{suffix}', ln, (r,))
            while c > 0xffff: s.delay(('num', 0xffff), ln); c -= 0xffff
            try: r = s.take('a delay', ln)
            except SvError:
                if c > 127 * 16: raise
                while c > 0: s.advance(f'#{min(c, 127)}', ln); c -= min(c, 127)   # no register to spare: wait in steps of 127
                return
            p = s.last()                                                         # load it here; before the instruction that will carry it
            if p and not p.adv and not p.loop and p.op() in CAN_ADVANCE and not re.search(rf'\b{r}\b', p.text):
                s.code.insert(len(s.code) - 1, Ins(f'ldi {r}, {c}', ln)); p.adv = f'#{r}'
            else: s.emit(f'ldi {r}, {c}', ln); s.emit('nop', ln).adv = f'#{r}'
            return s.free(r)
        # a variable, or one of the forms the chip does directly: v, v/2, v/4, v*3/2, v+v/2
        form = ''
        if e[0] == 'bin' and e[1] == '/' and s.const(e[3]) in (2, 4): form = f'/{s.const(e[3])}'; e = e[2]
        elif e[0] == 'bin' and e[1] == '+' and e[3][0] == 'bin' and e[3][1] == '/' and s.const(e[3][3]) == 2 and e[3][2] == e[2]: form = '*1.5'; e = e[2]
        elif e[0] == 'bin' and e[1] == '/' and s.const(e[3]) == 2 and e[2][0] == 'bin' and e[2][1] == '*' and s.const(e[2][3]) == 3: form = '*1.5'; e = e[2][2]
        if e[0] == 'id' and e[1] in s.vars:
            r = s.vars[e[1]]; return s.advance(f'#{r}{form}', ln, (r,))
        t = s.take('a delay', ln); s.value(e, t, ln); s.advance(f'#{t}', ln, (t,)); s.free(t)

    # ---- expressions
    def operand(s, e, ln):
        """An ALU source: a register name, or a number 0..511.  Returns (text, temp to free or None)."""
        c = s.const(e)
        if isinstance(c, int) and 0 <= c <= 511: return str(c), None
        if e[0] == 'id' and e[1] in s.vars: return s.vars[e[1]], None
        t = s.take('value', ln); s.value(e, t, ln); return t, t
    def value(s, e, dst, ln):
        """Code that leaves the value of e in register dst."""
        c = s.const(e)
        if c == 'z': s.err(ln, "'z can only be given to a pin")
        if c is not None: return s.emit(f'ldi {dst}, {c & 0xffff}', ln)
        k = e[0]
        if k == 'id':
            if e[1] in s.pins:                                   # a pin as a number: 0 or 1
                p = s.rpin(s.pin(e[1], ln), ln); l = s.label()
                s.emit(f'ldi {dst}, 0', ln); s.emit(f'jlo {p}, {l}', ln); s.emit(f'ldi {dst}, 1', ln); s.lab(l); return
            src = s.var(e[1], ln)
            if src != dst: s.emit(f'mov {dst}, {src}', ln)
            return
        if k == 'sys':
            if e[1] != '$time': s.err(ln, f'{e[1]} is not known')
            return s.emit(f'since {dst}, 0', ln)
        if k == 'sel':
            hi, lo = s.const(e[2]), s.const(e[3])
            if hi is None or lo is None: s.err(ln, 'a bit select needs constant positions')
            s.value(('bin', '>>', ('id', e[1]), ('num', lo)) if lo else ('id', e[1]), dst, ln)
            if hi < 15:
                mask = (1 << hi - lo + 1) - 1; x, t = s.operand(('num', mask), ln); s.emit(f'and {dst}, {x}', ln)
                if t: s.free(t)
            return
        if k == 'cat':                                           # {pin, v[15:1]} and {v[14:0], pin}: a bit shifted in
            sh = s.shift_in(e)
            if not sh: s.err(ln, 'the only concatenations compiled are {pin, v[15:1]} and {v[14:0], pin}')
            p, v, msb = sh; src = s.var(v, ln); s.rpin(p, ln)
            if src != dst: s.emit(f'mov {dst}, {src}', ln)
            return s.emit(f'in {p}, {dst}' + (', msb' if msb else ''), ln)
        if k == 'un':
            if e[1] == '~': s.value(e[2], dst, ln); t = s.take('ones', ln); s.emit(f'ldi {t}, 65535', ln); s.emit(f'xor {dst}, {t}', ln); return s.free(t)
            if e[1] == '-': t = s.take('value', ln); s.value(e[2], t, ln); s.emit(f'ldi {dst}, 0', ln); s.emit(f'sub {dst}, {t}', ln); return s.free(t)
        if k == 'bin' and e[1] in ALUOP:
            o, a, b = e[1], e[2], e[3]
            if o == '-' and a == ('sys', '$time'):               # $time - v
                x, t = s.operand(b, ln); s.emit(f'since {dst}, {x}', ln)
                if t: s.free(t)
                return
            if o in ('<<', '>>'):
                n = s.const(b)
                if not isinstance(n, int): s.err(ln, 'a shift needs a constant distance (the chip uses only four bits of a variable one)')
                if n >= 16: return s.emit(f'ldi {dst}, 0', ln)
            bvar = b[0] == 'id' and s.vars.get(b[1]) == dst
            if bvar and not (a[0] == 'id' and s.vars.get(a[1]) == dst):
                if o in COMM: a, b = b, a
                else:
                    t = s.take('value', ln); s.value(a, t, ln); s.emit(f'{ALUOP[o]} {t}, {dst}', ln); s.emit(f'mov {dst}, {t}', ln); return s.free(t)
            if s.reads(b, dst):                                  # the right side needs the old value: work it out first
                t = s.take('value', ln); s.value(b, t, ln); s.value(a, dst, ln); s.emit(f'{ALUOP[o]} {dst}, {t}', ln); return s.free(t)
            s.value(a, dst, ln); x, t = s.operand(b, ln); s.emit(f'{ALUOP[o]} {dst}, {x}', ln)
            if t: s.free(t)
            return
        if k == 'bin' and e[1] in ('==', '!=', '<', '<=', '>', '>=', '&&', '||') or k == 'un':
            yes, done = s.label(), s.label()                     # a condition used as a number
            s.cond(e, yes, None, ln); s.emit(f'ldi {dst}, 0', ln); s.emit('jmp ' + done, ln)
            s.lab(yes); s.emit(f'ldi {dst}, 1', ln); s.lab(done); return
        s.err(ln, f'this expression is outside the subset ({e[0]} {e[1] if len(e) > 1 else ""})')
    def reads(s, e, reg):
        """Does expression e read the variable kept in reg?"""
        if not isinstance(e, tuple): return False
        if e[0] in ('id', 'sel') and s.vars.get(e[1]) == reg: return True
        return any(s.reads(x, reg) for x in e[1:] if isinstance(x, tuple)) or any(s.reads(y, reg) for x in e[1:] if isinstance(x, list) for y in x)
    def shift_in(s, e):
        """(pin, variable, msb first) if e is a one-bit shift-in, else None."""
        if e[0] != 'cat' or len(e[1]) != 2: return None
        a, b = e[1]
        if a[0] == 'id' and a[1] in s.pins and b[0] == 'sel' and (s.const(b[2]), s.const(b[3])) == (15, 1): return a[1], b[1], False
        if b[0] == 'id' and b[1] in s.pins and a[0] == 'sel' and (s.const(a[2]), s.const(a[3])) == (14, 0): return b[1], a[1], True
        return None

    def cond(s, e, yes, no, ln):
        """Jump to yes if e is true, to no if false; a label of None means fall through."""
        def jump(inst_true, inst_false):
            if yes and no: s.emit(inst_true + yes, ln); s.emit('jmp ' + no, ln)
            elif yes: s.emit(inst_true + yes, ln)
            elif no: s.emit(inst_false + no, ln)
        c = s.const(e)
        if isinstance(c, int):
            t = yes if c else no
            if t: s.emit('jmp ' + t, ln)
            return
        k = e[0]
        if k == 'un' and e[1] == '!': return s.cond(e[2], no, yes, ln)
        if k == 'bin' and e[1] == '&&':
            if no: s.cond(e[2], None, no, ln); return s.cond(e[3], yes, no, ln)
            skip = s.label(); s.cond(e[2], None, skip, ln); s.cond(e[3], yes, None, ln); return s.lab(skip)
        if k == 'bin' and e[1] == '||':
            if yes: s.cond(e[2], yes, None, ln); return s.cond(e[3], yes, no, ln)
            skip = s.label(); s.cond(e[2], skip, None, ln); s.cond(e[3], None, no, ln); return s.lab(skip)
        if k == 'id' and e[1] in s.pins: s.rpin(e[1], ln); return jump(f'jhi {e[1]}, ', f'jlo {e[1]}, ')
        if k == 'fn' and e[1] == 'host_empty':
            ch = s.channel(e[2][0], ln); l = s.label()
            if yes: s.emit(f'jempty {ch}, {yes}', ln); return s.emit('jmp ' + no, ln) if no else None
            s.emit(f'jempty {ch}, {l}', ln); s.emit('jmp ' + no, ln); return s.lab(l)
        if k == 'bin' and e[1] in ('==', '!=') and e[2][0] == 'id' and e[2][1] in s.pins and s.const(e[3]) in (0, 1):
            pos = (s.const(e[3]) == 1) == (e[1] == '==')
            return s.cond(e[2], yes, no, ln) if pos else s.cond(e[2], no, yes, ln)
        if k == 'sel' and s.const(e[2]) is not None and e[2] == e[3]:
            return s._bit(s.var(e[1], ln), s.const(e[2]), yes, no, ln)
        if k == 'bin' and e[1] in ('==', '!=', '<', '>=', '>', '<='):
            o, a, b = e[1], e[2], e[3]
            if o in ('>', '<='): a, b = b, a; o = {'>': '<', '<=': '>='}[o]
            flip = o in ('!=', '>=')
            if flip: yes, no = no, yes
            ra, ta = s.operand(a, ln)
            if not re.fullmatch(r'[rg]\d', ra): ta = s.take('value', ln); s.emit(f'ldi {ta}, {ra}', ln); ra = ta
            if o in ('==', '!=') and s.const(b) == 0: jump(f'jz {ra}, ', f'jnz {ra}, ')
            else:
                rb, tb = s.operand(b, ln); s.emit(f'{"teq" if o in ("==", "!=") else "tlt"} {ra}, {rb}', ln); jump('jt ', 'jnt ')
                if tb: s.free(tb)
            if ta: s.free(ta)
            return
        # anything else: nonzero means true
        t = s.take('value', ln); s.value(e, t, ln); jump(f'jnz {t}, ', f'jz {t}, '); s.free(t)
    def _bit(s, r, b, yes, no, ln):
        if b == 0 and yes and not no: return s.emit(f'jb0 {r}, {yes}', ln)
        if b == 15 and yes and not no: return s.emit(f'jneg {r}, {yes}', ln)
        s.emit(f'tbit {r}, {b}', ln)
        if yes: s.emit('jt ' + yes, ln)
        if no and yes: s.emit('jmp ' + no, ln)
        elif no: s.emit('jnt ' + no, ln)

    # ---- statements
    def block(s, body, ln):
        i = 0
        while i < len(body):
            st = body[i]; nx = body[i + 1] if i + 1 < len(body) else None
            # pin = v[0]; v = v >> 1;   and   pin = v[15]; v = v << 1;   are one instruction
            if st[0] == 'assign' and st[1] in s.pins and nx and nx[0] == 'assign':
                b = s.bit_of(st[2])
                if b and nx[1] == b[0] and nx[2] == ('bin', '>>' if b[1] == 0 else '<<', ('id', b[0]), ('num', 1)):
                    s.overwrite(st[1]); s.out(st[1], s.var(b[0], st[-1]), b[1], b[2], False, st[-1]); i += 2; continue
            s.stmt(st); i += 1
    def overwrite(s, pin):
        """Verilog keeps the last of two assignments to a pin in one instant; the chip keeps the lower level.  In a
        straight run of code the earlier one is simply taken out.  (check_pins refuses the cases this cannot reach.)"""
        for k in range(len(s.code) - 1, -1, -1):
            x = s.code[k]
            if not isinstance(x, Ins) or x.adv or x.loop or x.op().startswith('j') or x.op() in ('spin', 'cut', 'usurp', 'pop', 'setn', 'frame'): return
            if x.op() == 'pin':
                parts = [a.strip() for a in x.text[3:].split(',')]
                keep = [a for a in parts if a.split('=')[0] != pin]
                if len(keep) < len(parts):
                    if keep: x.text = 'pin ' + ', '.join(keep)
                    else: del s.code[k]
                    return
            elif x.op() == 'out' and x.text.split()[1].rstrip(',') == pin:
                if 'hold' in x.text: del s.code[k]                                  # an out that also shifts must stay
                return
    def out(s, pin, r, msb, inv, hold, ln):
        fl = [f for f, on in (('msb', msb), ('inv', inv), ('hold', hold)) if on]
        return s.emit(f'out {pin}, {r}' + (', ' + ' '.join(fl) if fl else ''), ln)
    def bit_of(s, e):
        """(variable, 0 or 15, inverted) if e is v[0], v[15], ~v[0] or ~v[15]."""
        inv = False
        if e[0] == 'un' and e[1] in ('~', '!'): inv = True; e = e[2]
        if e[0] == 'sel' and e[2] == e[3] and s.const(e[2]) in (0, 15) and e[1] in s.vars: return e[1], s.const(e[2]), inv
        return None
    def stmt(s, st):
        k = st[0]; ln = st[-1]
        if k == 'block':
            for n, init, l in st[2]:
                s.declare(n, l, glob=True)
                if init is not None: s.value(init, s.vars[n], l)
            return s.block(st[1], ln)
        if k == 'delay': s.fits(st[1], ln, span=True); return s.delay(st[1], ln)
        if k == 'edge': return s.advance(f'@{st[1]} {s.rpin(s.pin(st[2], ln), ln)}', ln)
        if k == 'wait':
            c = st[1]; lvl = 'hi'
            while True:
                if c[0] == 'un' and c[1] in ('!', '~'): c = c[2]; lvl = 'lo' if lvl == 'hi' else 'hi'
                elif c[0] == 'bin' and c[1] in ('==', '!=') and s.const(c[3]) in (0, 1):
                    if (s.const(c[3]) == 1) != (c[1] == '=='): lvl = 'lo' if lvl == 'hi' else 'hi'
                    c = c[2]
                else: break
            if c[0] != 'id' or c[1] not in s.pins: s.err(ln, 'wait() takes a pin, or a pin compared with 0 or 1')
            return s.advance(f'@{lvl} {s.rpin(c[1], ln)}', ln)
        if k == 'assign':
            n, e = st[1], st[2]; s.fits(e, ln, 16 if n in s.vars else 1)
            if n in s.pins:
                if s.pins[n][1] != 'output': s.err(ln, f'{n} is an input port')
                c = s.const(e)
                if c is not None:
                    v = {0: '0', 1: '1', 'z': 'z'}.get(c)
                    if v is None: s.err(ln, f'a pin takes 0, 1 or z')
                    s.overwrite(n); p = s.last()
                    if p and p.op() == 'pin' and not p.adv and not p.loop and ',' not in p.text: p.text += f', {n}={v}'
                    else: s.emit(f'pin {n}={v}', ln)
                    return
                b = s.bit_of(e)
                if b: s.overwrite(n); return s.out(n, s.var(b[0], ln), b[1], b[2], True, ln)
                t = s.take('value', ln); s.value(e, t, ln); s.overwrite(n); s.out(n, t, False, False, True, ln); return s.free(t)
            return s.value(e, s.var(n, ln), ln)
        if k == 'if':
            s.fits(st[1], ln, truth=True)
            if st[3] is None:
                end = s.label(); s.cond(st[1], None, end, ln); s.stmt(st[2]); return s.lab(end)
            els, end = s.label(), s.label()
            s.cond(st[1], None, els, ln); s.stmt(st[2]); s.emit('jmp ' + end, ln); s.lab(els); s.stmt(st[3]); return s.lab(end)
        if k == 'forever':
            top = s.label(); s.lab(top); s.loops += 1; s.stmt(st[1]); s.loops -= 1; return s.emit('jmp ' + top, ln)
        if k == 'while':
            s.fits(st[1], ln, truth=True); top, end = s.label(), s.label(); s.lab(top); s.cond(st[1], None, end, ln)
            s.loops += 1; s.stmt(st[2]); s.loops -= 1; s.emit('jmp ' + top, ln); return s.lab(end)
        if k == 'repeat':
            s.fits(st[1], ln, span=True); s.loops += 1
            try: return s.repeat(st)
            finally: s.loops -= 1
        if k == 'fork': return s.fork(st)
        if k == 'cut': return s.emit('cut', ln)
        if k == 'anycont':
            s.lab(s.pending_any[0])
            if s.pending_any[1]: s.emit('frame 0', ln)                        # the winner ran in a frame of its own: back to frame 0
            return
        if k == 'return':
            if not s.ret: s.err(ln, 'return outside a task')
            return s.emit('jmp ' + s.ret[-1], ln)
        if k == 'call': return s.call(st)
        s.err(ln, f'{k} is not compiled')

    def channel(s, e, ln):
        """The chip adds the running frame to a channel number (so one program can serve four ports); take it off again."""
        ch = s.const(e)
        if not isinstance(ch, int) or not 0 <= ch <= 3: s.err(ln, 'a host channel is a constant 0 to 3')
        return ch ^ s.sess[s.session]['frame']
    def has_host(s, st):
        if not isinstance(st, (tuple, list)): return False
        if isinstance(st, tuple) and st and st[0] in ('call', 'fn') and isinstance(st[1], str):
            if st[1] in ('host_get', 'host_put', 'host_put16', 'host_empty'): return True
            if st[1] in s.m['tasks'] and st[0] == 'call': return s.has_host(s.m['tasks'][st[1]]['body'])
        return any(s.has_host(x) for x in st)
    def has_none(s, st):
        """Line of a join_none inside a statement (tasks included), or 0."""
        if not isinstance(st, (tuple, list)): return 0
        if isinstance(st, tuple) and st and st[0] == 'fork' and st[2] == 'join_none': return st[3]
        if isinstance(st, tuple) and st and st[0] == 'call' and st[1] in s.m['tasks']: return s.has_none(s.m['tasks'][st[1]]['body'])
        return next((n for x in st for n in [s.has_none(x)] if n), 0)
    def has_fork(s, st):
        if not isinstance(st, (tuple, list)): return False
        if isinstance(st, tuple) and st and st[0] == 'fork': return True
        if isinstance(st, tuple) and st and st[0] == 'call' and st[1] in s.m['tasks']: return s.has_fork(s.m['tasks'][st[1]]['body'])
        return any(s.has_fork(x) for x in st)
    def repeat(s, st):
        ln = st[-1]; n = s.const(st[1])
        if isinstance(n, int) and n <= 0: return
        if isinstance(n, int) and n <= 32 and not s.has_fork(st[2]):
            # try the thread's own loop counter: a body of 1, 2 or 4 plain instructions
            snap = (len(s.code), dict(s.vars), dict(s.used), set(s.sess[s.session]['ever']), s.nlab)
            s.emit(f'setn {n}', ln); start = len(s.code); s.stmt(st[2]); body = s.code[start:]
            plain = all(isinstance(x, Ins) and x.op() not in ('setn', 'pop') and not x.op().startswith('j') and not x.loop
                        and x.adv not in ('end', 'join') for x in body)
            if plain:
                # the loop flag goes on the last of 1, 2 or 4 instructions; fill up with idle ones if that makes it fit
                pad = next((k for k in (0, 1, 2) if len(body) + k in (1, 2, 4) and (k or body[-1].op() in CAN_LOOP)), None)
                if pad is not None:
                    for _ in range(pad): body.append(s.emit('nop', ln))
                    body[-1].loop = f'loop{len(body) - 1}'; return
            del s.code[snap[0]:]; s.vars, s.used, s.nlab = snap[1], snap[2], snap[4]; s.sess[s.session]['ever'] = snap[3]
        t = s.take('a loop count', ln); top = s.label()
        if isinstance(n, int): s.emit(f'ldi {t}, {n & 0xffff}', ln)
        else:
            end = s.label(); s.value(st[1], t, ln); s.emit(f'jz {t}, {end}', ln)
        s.lab(top); s.stmt(st[2]); s.emit(f'djnz {t}, {top}', ln)
        if not isinstance(n, int): s.lab(end)
        s.free(t)

    def call(s, st, shared=None):
        n, args, ln = st[1], st[2], st[3]
        if not n.startswith('$'):
            for a in args: s.fits(a, ln, 16)
        if n.startswith('$'):
            if n == '$finish': s.emit('nop', ln).adv = 'end'
            return                                               # $display and friends say nothing on the chip
        if n in ('host_get', 'host_put', 'host_put16', 'host_sig'):
            ch = s.const(args[0])
            if not isinstance(ch, int): s.err(ln, f'{n} needs a constant first argument')
            if n == 'host_sig': return s.emit(f'sig {ch}', ln)
            ch = s.channel(args[0], ln)
            if n == 'host_get':
                if args[1][0] != 'id': s.err(ln, 'host_get(channel, variable)')
                r = s.var(args[1][1], ln); s.emit(f'pop {r}, {ch}', ln); return s.emit(f'and {r}, 255', ln)
            e = args[1]; hi = ''
            if n == 'host_put':
                if e[0] == 'bin' and e[1] == '>>' and s.const(e[3]) == 8: e = e[2]; hi = ', hi'
                elif e[0] == 'sel' and (s.const(e[2]), s.const(e[3])) == (15, 8): e = ('id', e[1]); hi = ', hi'
                elif e[0] == 'sel' and (s.const(e[2]), s.const(e[3])) == (7, 0): e = ('id', e[1])
                elif e[0] == 'bin' and e[1] == '&' and s.const(e[3]) == 255: e = e[2]
            x, t = s.operand(e, ln)
            if not re.fullmatch(r'[rg]\d', x): t = s.take('value', ln); s.emit(f'ldi {t}, {x}', ln); x = t
            s.emit(f'{"pushw" if n == "host_put16" else "push"} {x}, {ch}{hi}', ln)
            if t: s.free(t)
            return
        if n not in s.m['tasks']: s.err(ln, f'{n} is not a task of this module')
        tk = s.m['tasks'][n]
        if len(args) != len(tk['args']): s.err(ln, f'{n} takes {len(tk["args"])} arguments')
        if n in s.active: s.err(ln, f'{n} calls itself')
        for a, e in zip(tk['args'], args): s.value(e, tk['regs'][a], ln)       # evaluated in the caller's names
        if shared is not None:                                                # fork branches calling the same task: one body
            if shared in s.bodies: s.sess[s.session]['keep'] = True; return s.emit('jmp ' + s.bodies[shared], ln)
            s.bodies[shared] = s.label(n); s.lab(s.bodies[shared])
        saved = dict(s.vars); s.vars.update(tk['regs']); s.in_task += 1; s.active.append(n)
        for a, init, l in tk['locals']:
            if init is not None: s.value(init, tk['regs'][a], l)
        out = s.label('ret'); s.ret.append(out); s.stmt(s.fix_any(tk['body'] + (ln,))); s.ret.pop(); s.lab(out)
        s.vars = saved; s.in_task -= 1; s.active.pop()

    def fork(s, st):
        branches, how, ln = st[1], st[2], st[3]
        cont = s.label('after'); frames = [1, 2, 3, 0]; mine = []; s.nfork += 1
        if how == 'join_none' and s.loops: s.err(ln, 'join_none inside a loop: a branch started again while its last run is still going would share its registers')
        me = s.sess[s.session]; inner = next((n for b in branches for n in [s.has_none(b)] if n), 0)
        if how == 'join' and (me.get('bg') or inner):
            s.err(ln, f"join while a join_none branch (line {me.get('bg') or inner}) may still be running: the chip's join waits for every thread "
                      'this one has started. Start that branch from an initial block of its own, or use join_any with disable fork')
        if how == 'join_none' or inner: me['bg'] = ln if how == 'join_none' else inner
        # Branches that begin with a constant delay, each no shorter than the one before:  fork a(); #12 b(); #24 c(); join
        # The parent has nothing to do until the join, so it starts each branch when its delay is up instead of
        # starting them all at once to sleep.  The same thing happens at the same times, but the instant of the fork
        # has one thread's work in it instead of all of them.
        def lead(b):
            if b[0] == 'block' and not b[2] and len(b[1]) > 1 and b[1][0][0] == 'delay' and isinstance(s.const(b[1][0][1]), int): return s.const(b[1][0][1])
            return 0
        leads = [lead(b) for b in branches]; at = 0
        if how == 'join_none' or leads != sorted(leads) or not any(leads): leads = [0] * len(branches)
        for b, d in zip(branches, leads):
            if d:
                if d > at: s.delay(('num', d - at), ln); at = d
                b = ('block', b[1][1:], [], b[3])
            one = b
            while one[0] == 'block' and len(one[1]) == 1 and not one[2]: one = one[1][0]
            own = one[0] == 'call' and one[1] in s.m['tasks']                 # a task call gets a frame of its own
            f = None
            if own:
                if s.in_task or s.ctx: s.err(ln, 'task calls can run side by side only when the fork is written in an initial block')
                f = frames.pop(0) if frames else s.err(ln, 'at most four task calls can run side by side: there are four frames')
                if f == 0 and (how == 'join_none' or len(s.m['initials']) > 1):
                    s.err(ln, 'a fourth task call side by side needs frame 0: only with join or join_any, and a single initial block')
            e = s.label('branch'); mine.append([e, b, how, cont, f, s.ctx, cont if own else None, (s.session, s.nfork, set(s.used))])
            s.emit(f'spin {e}' + (f', {f}' if own else ''), ln)
        for x in mine:
            if x[4] is not None: x[5] = 0 if 0 in [y[4] for y in mine] else -1          # -1: registers of its own
        s.later += [tuple(x) for x in mine]
        if how == 'join_none': return
        j = s.emit('nop', ln); j.adv = 'join'; j.kids = [x[0] for x in mine]
        if how == 'join_any':
            s.emit('nop', ln).adv = 'end'                                     # reached only if every branch stopped without finishing
            s.pending_any = (cont, any(x[4] is not None for x in mine))       # placed by the disable fork that follows
        else: s.lab(cont)

    def thread(s, entry, body, tail, pool, share=None):
        """One thread's code: body, then how it ends."""
        s.lab(entry)
        if pool: s.load_pool()
        one = body
        while one[0] == 'block' and len(one[1]) == 1 and not one[2]: one = one[1][0]
        if share is not None and one[0] == 'call' and one[1] in s.m['tasks'] and not s.has_host(s.m['tasks'][one[1]]['body']):
            key = (one[1], tail, share)
            first = key not in s.bodies
            s.call(one, shared=key)
            if not first: return                                              # it jumped into the copy already there
        else: s.stmt(s.fix_any(body))
        ln = body[-1]; p = s.last()
        if tail: s.emit(f'usurp {tail}', ln)
        elif not (p and p.op() == 'jmp'): s.emit('nop', ln).adv = 'end'

    def compile(s):
        inits = s.m['initials']
        if not inits: raise SvError('the module has no initial block')
        s.build_pool()
        for n, tk in s.m['tasks'].items():                                    # a task's arguments and variables keep their registers
            saved = dict(s.vars)
            for a in tk['args']: s.declare(a, 0, glob=False)
            for a, init, l in tk['locals']: s.declare(a, l, glob=False)
            tk['regs'] = {a: s.vars[a] for a in list(tk['args']) + [x[0] for x in tk['locals']]}
            s.vars = saved
        for n, init, l in s.inits: s.value(init, s.vars[n], l)
        names = [f'init{i}' for i in range(len(inits))]
        if len(inits) > 1:
            for n in names: s.emit(f'spin {n}')
            s.emit('nop').adv = 'end'
        queue = [(n, b, 'top', None, None, 0, None, (0, 0, set())) for n, b in zip(names, inits)]; nctx = 0; nsess = 0
        while queue or s.later:
            if not queue: queue, s.later = s.later, []
            entry, body, how, cont, frame, ctx, share, (par, fid, live) = queue.pop(0)
            nsess += 1; s.session = nsess; s.ctx = ctx
            if ctx < 0: nctx += 1; s.ctx = nctx
            s.sess[nsess] = dict(parent=par, fork=fid, kind='join_none' if how == 'top' else how, live=live, ever=set(), brk=ctx < 0,
                                 frame=s.sess[par]['frame'] if frame is None else frame)
            s.thread(entry, body, cont if how == 'join_any' else None, pool=frame is not None or how == 'top', share=share)
            assert not (set(s.used) & s.sess[nsess]['ever']), s.used
        s.tidy()
        s.check_pins()
        return s.text()

    def tidy(s):
        """Three small things, none of which changes what happens when: a long-delay register is not loaded in a thread
        whose frame never waits by it; a jump to a jump goes straight to the end; a jump nothing can reach goes."""
        def root(n):
            while n and not s.sess[n].get('loads'): n = s.sess[n]['parent']
            return n
        waits = {}
        for x in s.code:
            if isinstance(x, Ins):
                for r in re.findall(r'#(r\d)', x.adv): waits.setdefault(root(getattr(x, 'sess', 0)), set()).add(r)
        s.code = [x for x in s.code if not (isinstance(x, Ins) and getattr(x, 'pool', None) and not s.sess[x.sess].get('keep')
                                            and x.pool not in waits.get(root(x.sess), ()))]
        JUMPS = ('jmp', 'jz', 'jnz', 'jb0', 'jneg', 'djnz', 'jhi', 'jlo', 'jt', 'jnt', 'jrun', 'jnrun', 'jempty', 'jlast')
        plain = lambda x: isinstance(x, Ins) and x.op() == 'jmp' and not x.adv and not x.loop
        for _ in range(8):
            to = {}; pend = []
            for x in s.code:
                if isinstance(x, Ins):
                    if plain(x): to.update({l: x.text.split()[-1] for l in pend if l != x.text.split()[-1]})
                    pend = []
                else: pend.append(x)
            moved = False
            for x in s.code:
                if isinstance(x, Ins) and x.op() in JUMPS and x.text.split()[-1] in to:
                    w = x.text.split(); x.text = x.text[:len(x.text) - len(w[-1])] + to[w[-1]]; moved = True
            if not moved: break
        named = set()
        for x in s.code:
            if isinstance(x, Ins):
                named.update(re.findall(r'[A-Za-z_]\w*', x.text.split(None, 1)[1] if ' ' in x.text else '')); named.update(getattr(x, 'kids', ()))
        named.update(v[0] if isinstance(v, tuple) else v for v in [s.pending_any] if v)
        out = []; i = 0
        while i < len(s.code):
            x = s.code[i]
            if plain(x) or (isinstance(x, Ins) and x.adv == 'end'):                 # what follows is reached only through a label
                out.append(x); i += 1
                while i < len(s.code):
                    j = i; labs = []
                    while j < len(s.code) and not isinstance(s.code[j], Ins): labs.append(s.code[j]); j += 1
                    if j < len(s.code) and plain(s.code[j]) and not any(l in named for l in labs): i = j + 1
                    else: break
                continue
            out.append(x); i += 1
        s.code = out

    def check_pins(s):
        """Refuse a pin that can be given two levels in one instant where the chip and Verilog would differ.

        Verilog keeps the last assignment.  The chip schedules both for the same cycle and the lower level wins
        (0 under 1 under z).  The two agree when the later level is not above the earlier one.  This follows every
        path through a thread's code from one passing of time to the next.  A delay held in a variable is taken
        to be at least one cycle."""
        ins = [x for x in s.code if isinstance(x, Ins)]; at = {}; k = 0
        for x in s.code:
            if isinstance(x, Ins): k += 1
            else: at[x] = k
        def writes(x):
            if x.op() == 'pin': return [(a.split('=')[0].strip(), a.split('=')[1].strip()) for a in x.text[3:].split(',')]
            if x.op() == 'out': return [(x.text.split()[1].rstrip(','), 'v')]
            return []
        def nexts(i, x, spins=True):
            a = x.text.replace(',', ' ').split(); op = a[0]; out = []
            if x.adv == 'end': return list(after_end.get(i, ())) if spins else []
            if op == 'jmp' or (op in ('usurp', 'cut') and len(a) > 1): out = [at[a[-1]]]
            elif op.startswith('j') or op == 'djnz': out = [i + 1, at[a[-1]]]
            elif op == 'spin' and spins: out = [i + 1, at[a[1]]]                # the new thread starts in the same instant
            else: out = [i + 1]
            if x.loop: out.append(i - int(x.loop[4]))
            return [j for j in out if j < len(ins)]
        # a branch that ends lets its parent carry on from the join, perhaps in the same instant
        after_end = {}
        for j, x in enumerate(ins):
            for kid in getattr(x, 'kids', ()):
                seen = set(); todo = [at[kid]]
                while todo:
                    i = todo.pop()
                    if i in seen or i >= len(ins): continue
                    seen.add(i)
                    if ins[i].adv == 'end': after_end.setdefault(i, set()).add(j + 1)
                    todo += nexts(i, ins[i], spins=False)
        passes = lambda x: bool(re.match(r'#|@(pos|neg|any)\b', x.adv))
        state = {0: {}}; work = [0]
        while work:
            i = work.pop(); x = ins[i]; cur = {p: set(v) for p, v in state[i].items()}
            for p, c in writes(x):
                for (c0, l0) in cur.get(p, ()):
                    if c != '0' and not (c0 == 'z' or (c0 == '1' and c in ('1', 'v'))):
                        s.err(x.ln, f'{p} is given two levels in the same instant (the other is on line {l0}). Verilog keeps the last one; '
                                    'the chip would keep the lower. Let time pass between them, or give the pin its level once')
                cur[p] = {(c, x.ln)}
            # Time passes after the instruction.  A thread it starts begins in the instant of the instruction itself,
            # before that: "spin b #3" starts b now and lets three cycles pass for the thread that started it.
            kid = at[x.text.replace(',', ' ').split()[1]] if x.op() == 'spin' else None
            for j in nexts(i, x):
                nxt = cur if j == kid or not passes(x) else {}
                old = state.get(j)
                if old is None: state[j] = {p: set(v) for p, v in nxt.items()}; work.append(j); continue
                grew = False
                for p, v in nxt.items():
                    if not v <= old.get(p, set()): old.setdefault(p, set()).update(v); grew = True
                if grew: work.append(j)

    def fix_any(s, st):
        """fork .. join_any must be followed by disable fork; the pair becomes the fork and the place the winner carries on from."""
        if not isinstance(st, tuple) or not st: return st
        bad = lambda x: isinstance(x, tuple) and x and x[0] == 'fork' and x[2] == 'join_any'
        if st[0] == 'block':
            out = []; body = st[1]; i = 0
            while i < len(body):
                x = body[i]
                if bad(x):
                    if i + 1 >= len(body) or body[i + 1][0] != 'cut':
                        s.err(x[-1], 'join_any must be followed by disable fork: the first branch to finish takes over and the others stop')
                    out += [x, ('anycont', x[-1])]; i += 2; continue
                out.append(s.fix_any(x)); i += 1
            return ('block', out) + st[2:]
        if st[0] in ('if', 'forever', 'while', 'repeat'):
            for x in st:
                if bad(x): s.err(x[-1], 'join_any must be followed by disable fork (put both in a begin .. end)')
            return tuple(s.fix_any(x) if isinstance(x, tuple) and x and x[0] in ('block', 'if', 'forever', 'while', 'repeat') else x for x in st)
        if bad(st): s.err(st[-1], 'join_any must be followed by disable fork (put both in a begin .. end)')
        return st

    def text(s):
        w = max([len(x.text) for x in s.code if isinstance(x, Ins)] + [8]) + 2
        out = [f'// {s.m["name"]}: compiled by tools/mosv.py from SystemVerilog']
        for n, (p, d) in s.pins.items(): out.append(f'.pin {n} {p}'.ljust(24) + f'// {d}' + (', open drain' if n in s.m['od'] else ''))
        if s.m['od_mask']: out.append(f'// The host sets these pins open-drain before starting: register 2 = 0x{s.m["od_mask"]:04x}')
        for i in sorted(s.ever): out.append('// ' + ';  '.join(sorted(s.ever[i])))
        pend = ''
        for x in s.code:
            if not isinstance(x, Ins): pend += x + ': '; continue
            src = s.src[x.ln - 1].strip() if 0 < x.ln <= len(s.src) else ''
            if len(pend) > 10: out.append(pend.rstrip()); pend = ''
            line = f'{pend:<10}{x.text:<{w}}{x.adv:<10} {x.loop}'.rstrip()
            out.append(f'{line:<{w + 28}}// {x.ln}: {src}' if src else line); pend = ''
        if pend: out.append(f'{pend:<10}nop  end')
        return '\n'.join(out) + '\n'

def compile_sv(text, params=None):
    """(assembly text, parsed module).  params replaces the value of localparams, like a parameter override."""
    m = Parser(text).module()
    return Compiler(m, text, params).compile(), m

def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('src'); ap.add_argument('-o'); ap.add_argument('-x', help='write the program image (hex words)')
    ap.add_argument('-D', action='append', default=[], metavar='NAME=VALUE', help='give a localparam another value')
    a = ap.parse_args()
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import moasm
    try:
        asm, m = compile_sv(open(a.src).read(), {x.split('=')[0]: int(x.split('=')[1], 0) for x in a.D}); p = moasm.Asm(asm)
        c = moasm.chains(p.words); k = max(c, key=lambda x: c[x][1])
    except (SvError, moasm.AsmError) as e: sys.exit(f'{a.src}: {e}')
    asm += f'// {len(p.words)} words.  Alone, needs latency >= {c[k][1] + 3}\n'
    if a.o: open(a.o, 'w').write(asm)
    if a.x: open(a.x, 'w').write(''.join(f'{w:08x}\n' for w in p.words))
    if not a.o and not a.x: sys.stdout.write(asm)

if __name__ == '__main__': main()
