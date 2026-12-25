import sys, math, time, random
sys.path.insert(0, 'tools')
import eel2

SR = 48000.0
JS = 'RMS_Meter.jsfx'


def sine(freq, amp):
    w = 2 * math.pi * freq
    return lambda t: (amp * math.sin(w * t), amp * math.sin(w * t))


def sine_inv(freq, amp):
    w = 2 * math.pi * freq
    return lambda t: (amp * math.sin(w * t), -amp * math.sin(w * t))


def silence(t):
    return (0.0, 0.0)


noise_state = random.Random(1234)


def noise(t):
    return (noise_state.uniform(-1, 1) * 0.1, noise_state.uniform(-1, 1) * 0.1)


def lufs_fields(it):
    d4 = max(1, min(it.v['cnt'], it.v['n400']))
    lm = -0.691 + 10 * math.log10(max((it.v['s4l'] + it.v['s4r']) / d4, 1e-12))
    d3 = max(1, min(it.v['cnt'], it.v['n3']))
    ls = -0.691 + 10 * math.log10(max((it.v['s3l'] + it.v['s3r']) / d3, 1e-12))
    return lm, ls


def corr(it):
    return it.v['clr'] / math.sqrt(max(it.v['cl2'] * it.v['cr2'], 1e-20))


# ---------------------------------------------------------------------------
# independent reference: plain biquads + naive window sums (no ring tricks)
# ---------------------------------------------------------------------------
class RefK:
    def __init__(self, fs):
        f0, G, Q = 1681.974450955533, 3.999843853973347, 0.7071752369554196
        K = math.tan(math.pi * f0 / fs)
        Vh = 10 ** (G / 20.0)
        Vb = Vh ** 0.4996667741545416
        d = 1 + K / Q + K * K
        self.b = [(Vh + Vb * K / Q + K * K) / d,
                  2 * (K * K - Vh) / d,
                  (Vh - Vb * K / Q + K * K) / d]
        self.a = [2 * (K * K - 1) / d, (1 - K / Q + K * K) / d]
        f0, Q = 38.13547087602444, 0.5003270373238773
        K = math.tan(math.pi * f0 / fs)
        d = 1 + K / Q + K * K
        self.b2 = [1.0, -2.0, 1.0]
        self.a2 = [2 * (K * K - 1) / d, (1 - K / Q + K * K) / d]
        self.z = {0: [0.0, 0.0, 0.0, 0.0], 1: [0.0, 0.0, 0.0, 0.0]}

    def run(self, x, ch):
        b, a, z = self.b, self.a, self.z[ch]
        y = b[0] * x + z[0]
        z[0] = b[1] * x - a[0] * y + z[1]
        z[1] = b[2] * x - a[1] * y
        b2, a2 = self.b2, self.a2
        y2 = b2[0] * y + z[2]
        z[2] = b2[1] * y - a2[0] * y2 + z[3]
        z[3] = b2[2] * y - a2[1] * y2
        return y2


def ref_measure(sig, seconds, fs=SR, win=0.4):
    n = int(seconds * fs)
    k = RefK(fs)
    acc = [[], []]
    for i in range(n):
        l, r = sig(i / fs)
        acc[0].append(k.run(l, 0) ** 2)
        acc[1].append(k.run(r, 1) ** 2)
    w = int(win * fs)
    s = sum(acc[0][-w:]) + sum(acc[1][-w:])
    return -0.691 + 10 * math.log10(max(s / w, 1e-12))


def check(label, got, want, tol):
    ok = abs(got - want) <= tol
    print('  %-46s got %8.3f   want %8.3f   %s' % (label, got, want, 'OK' if ok else '** FAIL **'))
    return ok


fails = 0

# ---------------------------------------------------------------------------
print('test 1 : 1 kHz sine, -23 dBFS, both channels, 3.4 s')
t0 = time.time()
it = eel2.run_plugin(JS, seconds=3.4, srate=SR, signal=sine(1000, 10 ** (-23 / 20.0)), ui=False)
lm, ls = lufs_fields(it)
fails += not check('peak hold L (dBFS)', it.v['ph_l'], -23.0, 0.05)
fails += not check('rms L (dBFS)', it.v['rms_l'], -26.02, 0.05)
fails += not check('LUFS momentary', lm, -23.0, 0.1)
fails += not check('LUFS short-term', ls, -23.0, 0.1)
fails += not check('correlation', corr(it), 1.0, 0.001)
fails += not (it.v['clip_l'] == 0 and it.v['clip_r'] == 0)
print('  (%.1fs)' % (time.time() - t0))

# ---------------------------------------------------------------------------
print('test 2 : silence - meters must fall to the floor')
it = eel2.run_plugin(JS, seconds=1.0, srate=SR, signal=silence, ui=False)
lm, ls = lufs_fields(it)
fails += not check('peak hold <= -99', min(it.v['ph_l'], it.v['ph_r']), -100.0, 0.01)
fails += not check('rms <= -99', min(it.v['rms_l'], it.v['rms_r']), -120.0, 0.01)
fails += not check('LUFS <= -99', lm, -120.7, 0.5)

# ---------------------------------------------------------------------------
print('test 3 : anti-phase stereo -> correlation -1')
it = eel2.run_plugin(JS, seconds=0.8, srate=SR, signal=sine_inv(440, 0.2), ui=False)
fails += not check('correlation', corr(it), -1.0, 0.01)

# ---------------------------------------------------------------------------
print('test 4 : full scale sine -> clip, peak 0 dBFS')
it = eel2.run_plugin(JS, seconds=0.5, srate=SR, signal=sine(1000, 1.0), ui=False)
fails += not (it.v['clip_l'] == 1 and it.v['clip_r'] == 1)
fails += not check('peak hold L', it.v['ph_l'], 0.0, 0.05)
print('  clip flags L/R = %d %d' % (it.v['clip_l'], it.v['clip_r']))

# ---------------------------------------------------------------------------
print('test 5 : RMS window slider (50 ms and 1000 ms)')
for ms, want in ((50, -26.02), (1000, -26.02)):
    src = open(JS).read().replace('slider1:300<', 'slider1:%d<' % ms)
    open('tools/_tmp.jsfx', 'w').write(src)
    it = eel2.run_plugin('tools/_tmp.jsfx', seconds=1.3, srate=SR,
                         signal=sine(1000, 10 ** (-23 / 20.0)), ui=False)
    fails += not check('rms @ %d ms window' % ms, it.v['rms_l'], want, 0.05)
    print('     nwin = %d samples (expected %d)' % (it.v['nwin'], ms * 48))

# ---------------------------------------------------------------------------
print('test 6 : LUFS vs independent reference (white noise, 1.2 s)')
noise_state.seed(1234)
it = eel2.run_plugin(JS, seconds=1.2, srate=SR, signal=noise, ui=False)
lm, ls = lufs_fields(it)
noise_state.seed(1234)
ref = ref_measure(noise, 1.2)
fails += not check('momentary vs reference', lm, ref, 0.02)
print('  reference = %.3f  plugin = %.3f' % (ref, lm))

# ---------------------------------------------------------------------------
print('test 7 : filter coefficients at 48 kHz (known BS.1770 values)')
it = eel2.Interp(open(JS).read(), SR)
it.set_slider_defaults(open(JS).read())
it.run('init')
fails += not check('b0s', it.v['b0s'], 1.53512485958697, 1e-9)
fails += not check('b1s', it.v['b1s'], -2.69169618940638, 1e-9)
fails += not check('b2s', it.v['b2s'], 1.19839281085285, 1e-9)
fails += not check('a1s', it.v['a1s'], -1.69065929318241, 1e-9)
fails += not check('a2s', it.v['a2s'], 0.73248077421585, 1e-9)
fails += not check('a1h', it.v['a1h'], -1.99004745483398, 1e-9)
fails += not check('a2h', it.v['a2h'], 0.99007225036621, 1e-9)

# ---------------------------------------------------------------------------
print('test 8 : running sums do not drift (3.4 s steady tone)')
it = eel2.run_plugin(JS, seconds=3.4, srate=SR, signal=sine(1000, 0.5), ui=False)
ref3 = ref_measure(sine(1000, 0.5), 3.4, win=3.0)
lm, ls = lufs_fields(it)
fails += not check('short-term vs reference(3 s)', ls, ref3, 0.02)

print()
print('FAILURES: %d' % fails)
