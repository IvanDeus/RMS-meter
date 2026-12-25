"""
A small EEL2 / JSFX interpreter - just enough of the language to actually
execute RMS_Meter.jsfx outside of REAPER, so the DSP can be verified and the
@gfx drawing code can be rendered to a PNG.

Supported: sections, numbers ($x / $'c' / $pi), strings, named strings (#x),
arrays (auto allocated), unary/binary/bitwise/comparison operators, ?:,
assignment operators, while(), loop(), block statements, user functions with
local(), and the built-in math/gfx functions used by the plug-in.
"""
import math
import struct
import zlib
import re

# --------------------------------------------------------------------------
# tokenizer
# --------------------------------------------------------------------------
OPS = ['===', '!==', '<<=', '>>=', '<=', '>=', '==', '!=', '&&', '||',
       '+=', '-=', '*=', '/=', '%=', '^=', '|=', '&=', '~=', '<<', '>>',
       '+', '-', '*', '/', '%', '^', '<', '>', '&', '|', '~', '!', '=',
       '?', ':', ';', ',', '(', ')', '[', ']']

CONSTS = {'pi': math.pi, 'e': math.e, 'phi': 1.6180339887498949}


class Tok:
    __slots__ = ('kind', 'val', 'pos')

    def __init__(self, kind, val, pos=0):
        self.kind = kind
        self.val = val
        self.pos = pos

    def __repr__(self):
        return 'Tok(%s,%r)' % (self.kind, self.val)


def tokenize(src):
    toks = []
    i, n = 0, len(src)
    while i < n:
        c = src[i]
        if c in ' \t\r\n':
            i += 1
            continue
        if src.startswith('//', i):
            j = src.find('\n', i)
            i = n if j < 0 else j + 1
            continue
        if src.startswith('/*', i):
            j = src.find('*/', i)
            i = n if j < 0 else j + 2
            continue
        if c == '@':
            j = i + 1
            while j < n and (src[j].isalnum() or src[j] == '_'):
                j += 1
            toks.append(Tok('sec', src[i + 1:j].lower(), i))
            i = j
            continue
        if c == '"':
            j = i + 1
            buf = []
            while j < n and src[j] != '"':
                if src[j] == '\\':
                    buf.append(src[j + 1])
                    j += 2
                else:
                    buf.append(src[j])
                    j += 1
            toks.append(Tok('str', ''.join(buf), i))
            i = j + 1
            continue
        if c == '#':
            j = i + 1
            while j < n and (src[j].isalnum() or src[j] == '_'):
                j += 1
            toks.append(Tok('strvar', src[i + 1:j].lower(), i))
            i = j
            continue
        if c == '$':
            if i + 2 < n and src[i + 1] == "'":
                toks.append(Tok('num', float(ord(src[i + 2])), i))
                i += 4
                continue
            m = re.match(r"\$x([0-9a-fA-F]+)", src[i:])
            if m:
                toks.append(Tok('num', float(int(m.group(1), 16)), i))
                i += m.end()
                continue
            m = re.match(r"\$(pi|e|phi)\b", src[i:])
            if m:
                toks.append(Tok('num', CONSTS[m.group(1)], i))
                i += m.end()
                continue
            raise SyntaxError('bad $-constant at %d' % i)
        if c.isdigit() or (c == '.' and i + 1 < n and src[i + 1].isdigit()):
            m = re.match(r"(\d+\.?\d*|\.\d+)", src[i:])
            toks.append(Tok('num', float(m.group(0)), i))
            i += m.end()
            continue
        if c.isalpha() or c == '_':
            m = re.match(r"[A-Za-z_][A-Za-z0-9_.]*", src[i:])
            toks.append(Tok('ident', m.group(0).lower(), i))
            i += m.end()
            continue
        for op in OPS:
            if src.startswith(op, i):
                toks.append(Tok('op', op, i))
                i += len(op)
                break
        else:
            raise SyntaxError('bad character %r at %d' % (c, i))
    toks.append(Tok('eof', '', n))
    return toks


# --------------------------------------------------------------------------
# parser  ->  AST tuples
# --------------------------------------------------------------------------
class Parser:
    def __init__(self, toks):
        self.t = toks
        self.i = 0

    def peek(self, k=0):
        return self.t[min(self.i + k, len(self.t) - 1)]

    def next(self):
        tk = self.t[self.i]
        self.i += 1
        return tk

    def at_op(self, *vals):
        tk = self.peek()
        return tk.kind == 'op' and tk.val in vals

    def at_kw(self, *vals):
        tk = self.peek()
        return tk.kind == 'ident' and tk.val in vals

    def expect_op(self, val):
        tk = self.next()
        if tk.kind != 'op' or tk.val != val:
            raise SyntaxError('expected %r, got %r' % (val, tk))
        return tk

    def eat_op(self, val):
        if self.at_op(val):
            self.next()
            return True
        return False

    # ---------------- program / sections --------------------------------
    def parse_program(self):
        secs = {}
        funcs = {}
        while self.peek().kind != 'eof':
            tk = self.next()
            if tk.kind != 'sec':
                raise SyntaxError('expected @section, got %r' % (tk,))
            # optional numeric arguments (e.g. "@gfx 640 380")
            while self.peek().kind == 'num':
                self.next()
            body = []
            while self.peek().kind not in ('sec', 'eof'):
                st = self.parse_stmt(funcs)
                if st is not None:
                    body.append(st)
            secs.setdefault(tk.val, []).extend(body)
        return secs, funcs

    # ---------------- statements ----------------------------------------
    def parse_stmt(self, funcs):
        if self.at_kw('function'):
            self.next()
            name = self.next().val
            self.expect_op('(')
            params = []
            while not self.at_op(')'):
                params.append(self.next().val)
                if self.at_op(','):
                    self.next()
            self.expect_op(')')
            locals_ = []
            if self.at_kw('local'):
                self.next()
                self.expect_op('(')
                while not self.at_op(')'):
                    locals_.append(self.next().val)
                    if self.at_op(','):
                        self.next()
                self.expect_op(')')
            body = self.parse_block()
            self.eat_op(';')
            funcs[name] = (params, locals_, body)
            return None
        if self.at_kw('while'):
            self.next()
            self.expect_op('(')
            cond = self.parse_expr()
            self.expect_op(')')
            body = self.parse_block()
            self.eat_op(';')
            return ('while', cond, body)
        if self.at_kw('loop'):
            self.next()
            self.expect_op('(')
            count = self.parse_expr()
            self.expect_op(',')
            body = []
            while not self.at_op(')'):
                st = self.parse_stmt(funcs)
                if st is not None:
                    body.append(st)
            self.expect_op(')')
            self.eat_op(';')
            return ('loop', count, body)
        node = self.parse_expr()
        if self.at_op(';'):
            self.next()
        elif not (self.at_op(')') or self.at_op(',') or self.peek().kind in ('sec', 'eof')):
            tk = self.peek()
            raise SyntaxError('unexpected %r after expression at %d' % (tk, tk.pos))
        return ('expr', node)

    def parse_block(self):
        self.expect_op('(')
        body = []
        while not self.at_op(')'):
            if self.peek().kind == 'eof':
                raise SyntaxError('unexpected eof in block')
            st = self.parse_stmt({})
            if st is not None:
                body.append(st)
        self.expect_op(')')
        return ('block', body)

    # ---------------- expressions ----------------------------------------
    def parse_expr(self):
        return self.parse_assign()

    def parse_assign(self):
        lhs = self.parse_ternary()
        if self.at_op('=', '+=', '-=', '*=', '/=', '%=', '^=', '|=', '&=', '~='):
            op = self.next().val
            rhs = self.parse_assign()
            return ('assign', op, lhs, rhs)
        return lhs

    def parse_ternary(self):
        cond = self.parse_logic()
        if self.at_op('?'):
            self.next()
            a = self.parse_assign()
            b = None
            if self.at_op(':'):
                self.next()
                b = self.parse_assign()
            return ('tern', cond, a, b)
        return cond

    def parse_logic(self):
        node = self.parse_cmp()
        while self.at_op('&&', '||'):
            op = self.next().val
            node = ('logic', op, node, self.parse_cmp())
        return node

    def parse_cmp(self):
        node = self.parse_bit()
        while self.at_op('==', '!=', '===', '!==', '<', '>', '<=', '>='):
            op = self.next().val
            node = ('cmp', op, node, self.parse_bit())
        return node

    def parse_bit(self):
        node = self.parse_add()
        while self.at_op('|', '&', '~'):
            op = self.next().val
            node = ('bit', op, node, self.parse_add())
        return node

    def parse_add(self):
        node = self.parse_mul()
        while self.at_op('+', '-'):
            op = self.next().val
            node = ('bin', op, node, self.parse_mul())
        return node

    def parse_mul(self):
        node = self.parse_div()
        while self.at_op('*'):
            self.next()
            node = ('bin', '*', node, self.parse_div())
        return node

    def parse_div(self):
        node = self.parse_shift()
        while self.at_op('/'):
            self.next()
            node = ('bin', '/', node, self.parse_shift())
        return node

    def parse_shift(self):
        node = self.parse_mod()
        while self.at_op('<<', '>>'):
            op = self.next().val
            node = ('bit', op, node, self.parse_mod())
        return node

    def parse_mod(self):
        node = self.parse_power()
        while self.at_op('%'):
            self.next()
            node = ('binmod', node, self.parse_power())
        return node

    def parse_power(self):
        node = self.parse_unary()
        if self.at_op('^'):
            self.next()
            return ('bin', '^', node, self.parse_power())
        return node

    def parse_unary(self):
        if self.at_op('!', '-', '+'):
            op = self.next().val
            return ('un', op, self.parse_unary())
        return self.parse_postfix()

    def parse_postfix(self):
        node = self.parse_primary()
        while True:
            if self.at_op('['):
                self.next()
                idx = self.parse_expr()
                self.expect_op(']')
                if node[0] != 'var':
                    raise SyntaxError('bad array base')
                node = ('arr', node[1], idx)
            else:
                break
        return node

    def parse_primary(self):
        tk = self.next()
        if tk.kind == 'num':
            return ('num', tk.val)
        if tk.kind == 'str':
            return ('str', tk.val)
        if tk.kind == 'strvar':
            return ('strvar', tk.val)
        if tk.kind == 'ident':
            if self.at_op('('):
                self.next()
                args = []
                while not self.at_op(')'):
                    args.append(self.parse_expr())
                    if self.at_op(','):
                        self.next()
                    elif not self.at_op(')'):
                        tk = self.peek()
                        raise SyntaxError('expected , or ) in argument list, got %r at %d'
                                          % (tk, tk.pos))
                self.expect_op(')')
                return ('call', tk.val, args)
            return ('var', tk.val)
        if tk.kind == 'op' and tk.val == '(':
            body = []
            while not self.at_op(')'):
                if self.peek().kind == 'eof':
                    raise SyntaxError('unexpected eof')
                if self.at_op(';'):
                    self.next()
                    continue
                body.append(self.parse_stmt({}))
            self.expect_op(')')
            return ('block', body)
        raise SyntaxError('unexpected token %r at %d' % (tk, tk.pos))


# --------------------------------------------------------------------------
# gfx recorder + tiny software rasteriser
# --------------------------------------------------------------------------
FONT = {
    ' ': ['000', '000', '000', '000', '000'],
    'A': ['010', '101', '111', '101', '101'],
    'B': ['110', '101', '110', '101', '110'],
    'C': ['011', '100', '100', '100', '011'],
    'D': ['110', '101', '101', '101', '110'],
    'E': ['111', '100', '110', '100', '111'],
    'F': ['111', '100', '110', '100', '100'],
    'G': ['011', '100', '101', '101', '011'],
    'H': ['101', '101', '111', '101', '101'],
    'I': ['111', '010', '010', '010', '111'],
    'J': ['001', '001', '001', '101', '010'],
    'K': ['101', '101', '110', '101', '101'],
    'L': ['100', '100', '100', '100', '111'],
    'M': ['101', '111', '111', '101', '101'],
    'N': ['101', '111', '111', '111', '101'],
    'O': ['010', '101', '101', '101', '010'],
    'P': ['110', '101', '110', '100', '100'],
    'Q': ['010', '101', '101', '111', '011'],
    'R': ['110', '101', '110', '101', '101'],
    'S': ['011', '100', '010', '001', '110'],
    'T': ['111', '010', '010', '010', '010'],
    'U': ['101', '101', '101', '101', '111'],
    'V': ['101', '101', '101', '101', '010'],
    'W': ['101', '101', '111', '111', '101'],
    'X': ['101', '101', '010', '101', '101'],
    'Y': ['101', '101', '010', '010', '010'],
    'Z': ['111', '001', '010', '100', '111'],
    '0': ['111', '101', '101', '101', '111'],
    '1': ['010', '110', '010', '010', '111'],
    '2': ['110', '001', '010', '100', '111'],
    '3': ['110', '001', '010', '001', '110'],
    '4': ['101', '101', '111', '001', '001'],
    '5': ['111', '100', '110', '001', '110'],
    '6': ['011', '100', '111', '101', '111'],
    '7': ['111', '001', '010', '010', '010'],
    '8': ['111', '101', '111', '101', '111'],
    '9': ['111', '101', '111', '001', '110'],
    '.': ['000', '000', '000', '000', '010'],
    ',': ['000', '000', '000', '010', '100'],
    '-': ['000', '000', '111', '000', '000'],
    '+': ['000', '010', '111', '010', '000'],
    '/': ['001', '001', '010', '100', '100'],
    ':': ['000', '010', '000', '010', '000'],
    '%': ['101', '001', '010', '100', '101'],
    '(': ['010', '100', '100', '100', '010'],
    ')': ['010', '001', '001', '001', '010'],
    '!': ['010', '010', '010', '000', '010'],
    '=': ['000', '111', '000', '111', '000'],
}


class Gfx:
    """Records drawing calls and rasterises them into an RGB buffer."""

    def __init__(self, w, h):
        self.w, self.h = w, h
        self.buf = bytearray(b'\x00\x00\x00' * (w * h))
        self.ops = []
        self.color = (1.0, 1.0, 1.0, 1.0)
        self.fonts = {}
        self.zoom = 1.0

    # ---- drawing primitives
    def set(self, r, g, b, a=1.0):
        self.color = (r, g, b, a)

    def fill(self, x, y, w, h):
        z = self.zoom
        x, y, w, h = x * z, y * z, w * z, h * z
        r, g, b, a = self.color
        R, G, B = int(r * 255), int(g * 255), int(b * 255)
        x0, y0 = int(round(x)), int(round(y))
        x1, y1 = int(round(x + w)), int(round(y + h))
        x0, x1 = max(0, min(x0, x1)), min(self.w, max(x0, x1))
        y0, y1 = max(0, min(y0, y1)), min(self.h, max(y0, y1))
        for yy in range(y0, y1):
            row = yy * self.w * 3
            for xx in range(x0, x1):
                o = row + xx * 3
                if a >= 0.999:
                    self.buf[o] = R
                    self.buf[o + 1] = G
                    self.buf[o + 2] = B
                else:
                    self.buf[o] = int(self.buf[o] * (1 - a) + R * a)
                    self.buf[o + 1] = int(self.buf[o + 1] * (1 - a) + G * a)
                    self.buf[o + 2] = int(self.buf[o + 2] * (1 - a) + B * a)

    def text_size(self, s, fontid):
        size = self.fonts.get(fontid, (None, 12))[1]
        scale = max(1, int(round(size / 7.0)))
        return len(s) * 4 * scale, 5 * scale

    def draw_text(self, s, fontid, flags=0):
        w, h = self.text_size(s, fontid)
        x, y = self.gx, self.gy
        if flags & 2:
            x -= w
        elif flags & 1:
            x -= w / 2
        if flags & 8:
            y -= h
        elif flags & 4:
            y -= h / 2
        self.ops.append(('text', x, y, s, w, h))
        scale = max(1, int(round(self.fonts.get(fontid, (None, 12))[1] / 7.0)))
        r, g, b, a = self.color
        for ci, ch in enumerate(s.upper()):
            gl = FONT.get(ch)
            if not gl:
                continue
            for ry, rowbits in enumerate(gl):
                for rx, bit in enumerate(rowbits):
                    if bit == '1':
                        self.fill(x + (ci * 4 + rx) * scale,
                                  y + ry * scale, scale, scale)


# --------------------------------------------------------------------------
# interpreter
# --------------------------------------------------------------------------
class Interp:
    def __init__(self, src, srate=48000.0):
        src = src[src.find('\n@'):] if src.lstrip().startswith('//') else src
        # drop the description header (everything before the first @section)
        idx = src.find('@init')
        if idx > 0:
            src = src[idx:]
        toks = tokenize(src)
        self.secs, self.funcs = Parser(toks).parse_program()
        self.v = {'srate': float(srate), 'samplesblock': 0.0,
                  'play_state': 0.0, 'gfx_w': 0.0, 'gfx_h': 0.0,
                  'mouse_cap': 0.0, 'mouse_x': 0.0, 'mouse_y': 0.0,
                  'gfx_x': 0.0, 'gfx_y': 0.0, 'gfx_texth': 0.0}
        self.s = {}
        self.mem = {}          # flat sample memory, keyed by absolute address
        self.frames = []
        self.gfx = None
        self.gfx_setfont_args = {}
        self.calls = 0

    # ---- helpers
    def get(self, name):
        for f in reversed(self.frames):
            if name in f:
                return f[name]
        return self.v.get(name, 0.0)

    def setvar(self, name, val):
        for f in reversed(self.frames):
            if name in f:
                f[name] = val
                return
        self.v[name] = val

    def addr(self, base, idx):
        return int(base + idx + 0.00001)

    # ---- execution
    def run(self, sec):
        for st in self.secs.get(sec, []):
            self.exec_stmt(st)

    def exec_stmt(self, st):
        k = st[0]
        if k == 'expr':
            return self.ev(st[1])
        if k == 'while':
            guard = 0
            while self.ev(st[1]):
                self.exec_stmt(st[2])
                guard += 1
                if guard > 1000000:
                    raise RuntimeError('runaway while')
            return 0.0
        if k == 'loop':
            n = int(self.ev(st[1]))
            val = 0.0
            for _ in range(max(0, min(n, 1000000))):
                val = self.exec_block(st[2])
            return val
        if k == 'block':
            return self.exec_block(st[1])
        raise RuntimeError('bad stmt %r' % (k,))

    def exec_block(self, stmts):
        val = 0.0
        for st in stmts:
            val = self.exec_stmt(st)
        return val

    def ev(self, n):
        k = n[0]
        if k == 'num':
            return n[1]
        if k == 'str':
            return n[1]
        if k == 'strvar':
            return self.s.get(n[1], '')
        if k == 'var':
            return self.get(n[1])
        if k == 'arr':
            return self.mem.get(self.addr(self.get(n[1]), self.ev(n[2])), 0.0)
        if k == 'un':
            if n[1] == '-':
                return -self.ev(n[2])
            if n[1] == '+':
                return self.ev(n[2])
            return 0.0 if self.ev(n[2]) else 1.0
        if k == 'bin':
            a, b = self.ev(n[2]), self.ev(n[3])
            op = n[1]
            if op == '+':
                return a + b
            if op == '-':
                return a - b
            if op == '*':
                return a * b
            if op == '/':
                return a / b if b != 0 else 0.0
            if op == '^':
                return a ** b
        if k == 'binmod':
            a, b = self.ev(n[1]), self.ev(n[2])
            a, b = abs(int(a)), abs(int(b))
            return float(a % b) if b else 0.0
        if k == 'bit':
            a, b = int(self.ev(n[2])), int(self.ev(n[3]))
            op = n[1]
            if op == '&':
                return float(a & b)
            if op == '|':
                return float(a | b)
            if op == '~':
                return float(a ^ b)
            if op == '<<':
                return float(a << b)
            if op == '>>':
                return float(a >> b)
        if k == 'cmp':
            a, b = self.ev(n[2]), self.ev(n[3])
            op = n[1]
            if op in ('==', '==='):
                return 1.0 if (abs(a - b) < 1e-5 if op == '==' else a == b) else 0.0
            if op in ('!=', '!=='):
                return 0.0 if (abs(a - b) < 1e-5 if op == '!=' else a == b) else 1.0
            if op == '<':
                return 1.0 if a < b else 0.0
            if op == '>':
                return 1.0 if a > b else 0.0
            if op == '<=':
                return 1.0 if a <= b else 0.0
            if op == '>=':
                return 1.0 if a >= b else 0.0
        if k == 'logic':
            a = self.ev(n[2])
            if n[1] == '&&':
                return self.ev(n[3]) if a else 0.0
            return 1.0 if a else (self.ev(n[3]) and 1.0 or 0.0)
        if k == 'tern':
            if self.ev(n[1]):
                return self.ev(n[2])
            return self.ev(n[3]) if n[3] is not None else 0.0
        if k == 'assign':
            return self.do_assign(n[1], n[2], n[3])
        if k == 'block':
            return self.exec_block(n[1])
        if k == 'call':
            return self.do_call(n[1], n[2])
        raise RuntimeError('bad node %r' % (k,))

    def lval(self, node):
        if node[0] == 'var':
            return ('v', node[1])
        if node[0] == 'arr':
            return ('m', self.addr(self.get(node[1]), self.ev(node[2])))
        raise RuntimeError('not assignable: %r' % (node,))

    def do_assign(self, op, lhs, rhs):
        if lhs[0] == 'strvar':
            val = self.ev(rhs)
            if op == '=':
                self.s[lhs[1]] = val
            elif op == '+=':
                self.s[lhs[1]] = self.s.get(lhs[1], '') + val
            return self.s[lhs[1]]
        ref = self.lval(lhs)
        if ref[0] == 'v':
            cur = self.get(ref[1])
        else:
            cur = self.mem.get(ref[1], 0.0)
        val = self.ev(rhs)
        if op == '=':
            new = val
        elif op == '+=':
            new = cur + val
        elif op == '-=':
            new = cur - val
        elif op == '*=':
            new = cur * val
        elif op == '/=':
            new = cur / val if val else 0.0
        elif op == '%=':
            new = float(abs(int(cur)) % abs(int(val))) if val else 0.0
        elif op == '^=':
            new = cur ** val
        elif op == '|=':
            new = float(int(cur) | int(val))
        elif op == '&=':
            new = float(int(cur) & int(val))
        elif op == '~=':
            new = float(int(cur) ^ int(val))
        else:
            raise RuntimeError('bad assign op ' + op)
        if ref[0] == 'v':
            self.setvar(ref[1], new)
        else:
            self.mem[ref[1]] = new
        return new

    def do_call(self, name, args):
        if name == 'abs':
            return abs(self.ev(args[0]))
        if name == 'min':
            return min(self.ev(args[0]), self.ev(args[1]))
        if name == 'max':
            return max(self.ev(args[0]), self.ev(args[1]))
        if name == 'floor':
            return float(math.floor(self.ev(args[0])))
        if name == 'ceil':
            return float(math.ceil(self.ev(args[0])))
        if name == 'round':
            v = self.ev(args[0])
            return float(math.floor(v + 0.5))
        if name == 'sqrt':
            v = self.ev(args[0])
            return math.sqrt(v) if v > 0 else 0.0
        if name == 'sqr':
            v = self.ev(args[0])
            return v * v
        if name == 'log':
            v = self.ev(args[0])
            return math.log(v) if v > 0 else -1e30
        if name == 'log10':
            v = self.ev(args[0])
            return math.log10(v) if v > 0 else -1e30
        if name == 'exp':
            return math.exp(self.ev(args[0]))
        if name == 'sin':
            return math.sin(self.ev(args[0]))
        if name == 'cos':
            return math.cos(self.ev(args[0]))
        if name == 'tan':
            return math.tan(self.ev(args[0]))
        if name == 'atan':
            return math.atan(self.ev(args[0]))
        if name == 'atan2':
            return math.atan2(self.ev(args[0]), self.ev(args[1]))
        if name == 'pow':
            return self.ev(args[0]) ** self.ev(args[1])
        if name == 'sign':
            v = self.ev(args[0])
            return 1.0 if v > 0 else (-1.0 if v < 0 else 0.0)
        if name == 'invsqrt':
            v = self.ev(args[0])
            return 1.0 / math.sqrt(v) if v > 0 else 0.0
        if name == 'memset':
            dest = int(self.ev(args[0]))
            val = self.ev(args[1])
            n = int(self.ev(args[2]))
            if val == 0:
                self.mem = {k: v for k, v in self.mem.items()
                            if not (dest <= k < dest + n)}
            else:
                for k in range(dest, dest + n):
                    self.mem[k] = val
            return 0.0
        if name == 'strlen':
            return float(len(self.ev(args[0])))
        if name == 'strcpy':
            dest = args[0]
            val = self.ev(args[1])
            self.s[dest[1]] = val
            return val
        if name == 'strcat':
            dest = args[0]
            val = self.ev(args[1])
            self.s[dest[1]] = self.s.get(dest[1], '') + val
            return self.s[dest[1]]
        if name == 'sprintf':
            dest = args[0]
            if dest[0] == 'strvar':
                fmt = self.ev(args[1])
                vals = [self.ev(a) for a in args[2:]]
                try:
                    out = fmt % tuple(vals)
                except TypeError:
                    out = fmt % (tuple(vals)[0],)
                self.s[dest[1]] = out
                return out
            return 0.0
        if name == 'spl':
            return self.get('spl%d' % int(self.ev(args[0])))
        if name == 'slider':
            return self.get('slider%d' % int(self.ev(args[0])))
        # ---- gfx
        if name == 'gfx_set':
            vals = [self.ev(a) for a in args]
            while len(vals) < 4:
                vals.append(1.0)
            self.gfx_set(*vals[:4])
            return 0.0
        if name == 'gfx_rect':
            x, y, w, h = [self.ev(a) for a in args]
            self.gfx.fill(x, y, w, h)
            return 0.0
        if name == 'gfx_line':
            x1, y1, x2, y2 = [self.ev(a) for a in args[:4]]
            self.gfx.fill(x1, y1, max(1, abs(x2 - x1)), max(1, abs(y2 - y1)))
            return 0.0
        if name == 'gfx_setfont':
            idx = int(self.ev(args[0]))
            face = self.ev(args[1]) if len(args) > 1 else ''
            size = self.ev(args[2]) if len(args) > 2 else 12
            self.gfx.fonts[idx] = (face, max(6, size))
            self.v['gfx_texth'] = size
            self.font_id = idx
            return 0.0
        if name == 'gfx_drawstr':
            s = self.ev(args[0])
            flags = int(self.ev(args[1])) if len(args) > 1 else 0
            self.gfx.gx = self.get('gfx_x')
            self.gfx.gy = self.get('gfx_y')
            self.gfx.draw_text(s, getattr(self, 'font_id', 0), flags)
            return 0.0
        if name == 'gfx_measurestr':
            s = self.ev(args[0])
            w, h = self.gfx.text_size(s, getattr(self, 'font_id', 0))
            for a, val in ((args[1], float(w)), (args[2], float(h))):
                if a[0] == 'var':
                    self.setvar(a[1], val)
            return 0.0
        # ---- user function
        if name in self.funcs:
            params, locals_, body = self.funcs[name]
            frame = {p: 0.0 for p in locals_}
            for i, p in enumerate(params):
                frame[p] = self.ev(args[i]) if i < len(args) else 0.0
            self.frames.append(frame)
            try:
                return self.exec_block(body[1])
            finally:
                self.frames.pop()
        raise RuntimeError('unknown function %r' % (name,))

    def gfx_set(self, r, g, b, a):
        if self.gfx is not None:
            self.gfx.set(r, g, b, a)
        self.v['gfx_r'] = r
        self.v['gfx_g'] = g
        self.v['gfx_b'] = b
        self.v['gfx_a'] = a

    # ---- housekeeping
    def set_slider_defaults(self, src):
        for m in re.finditer(r'slider(\d+):\s*([-0-9.]+)', src):
            self.v['slider' + m.group(1)] = float(m.group(2))


def write_png(path, w, h, buf):
    raw = bytearray()
    for y in range(h):
        raw.append(0)
        raw += buf[y * w * 3:(y + 1) * w * 3]

    def chunk(tag, data):
        c = struct.pack('>I', len(data)) + tag + data
        return c + struct.pack('>I', zlib.crc32(tag + data) & 0xffffffff)

    png = b'\x89PNG\r\n\x1a\n'
    png += chunk(b'IHDR', struct.pack('>IIBBBBB', w, h, 8, 2, 0, 0, 0))
    png += chunk(b'IDAT', zlib.compress(bytes(raw), 9))
    png += chunk(b'IEND', b'')
    open(path, 'wb').write(png)


# --------------------------------------------------------------------------
# runner
# --------------------------------------------------------------------------
def run_plugin(jsfx_path, seconds=1.0, srate=48000.0, signal=None, block=256,
               ui=True, ui_size=(640, 380), mouse=None):
    """signal(t) -> (left, right); runs the plug-in and returns the interpreter."""
    src = open(jsfx_path, 'r', encoding='utf-8').read()
    it = Interp(src, srate)
    it.set_slider_defaults(src)
    it.run('init')
    it.run('slider')

    n = int(seconds * srate)
    t = 0
    while t < n:
        nb = min(block, n - t)
        it.v['samplesblock'] = float(nb)
        it.run('block')
        for _ in range(nb):
            l, r = signal(t / srate) if signal else (0.0, 0.0)
            it.v['spl0'] = l
            it.v['spl1'] = r
            it.run('sample')
            t += 1
    it.v['samplesblock'] = float(block)

    if ui:
        w, h = ui_size
        it.gfx = Gfx(w, h)
        it.v['gfx_w'] = float(w)
        it.v['gfx_h'] = float(h)
        if mouse is not None:
            it.v['mouse_cap'] = float(mouse)
            it.v['mouse_x'] = 10.0
            it.v['mouse_y'] = 10.0
        it.run('gfx')
    return it
