import sys, math, random
sys.path.insert(0, 'tools')
import eel2

SR = 48000.0
JS = 'RMS_Meter.jsfx'

rnd = random.Random(7)


def sig(t):
    # a plausible musical signal: L louder than R, partially correlated
    l = 0.30 * math.sin(2 * math.pi * 220 * t) + 0.06 * rnd.uniform(-1, 1)
    r = 0.22 * math.sin(2 * math.pi * 220 * t + 0.4) + 0.05 * rnd.uniform(-1, 1)
    return (l, r)


it = eel2.run_plugin(JS, seconds=1.2, srate=SR, signal=sig, ui=False)

w, h = 640, 380
it.gfx = eel2.Gfx(w, h)
it.v['gfx_w'] = float(w)
it.v['gfx_h'] = float(h)
it.v['mouse_cap'] = 0.0

# make the meters show something interesting
it.v['pb_l'] = -9.8
it.v['pb_r'] = -13.1
it.v['ph_l'] = -6.4
it.v['ph_r'] = -10.2
it.v['rmsb_l'] = -13.5
it.v['rmsb_r'] = -16.8
it.v['rms_l'] = -13.5
it.v['rms_r'] = -16.8
it.v['clip_l'] = 1
it.run('gfx')

eel2.write_png('ui_preview.png', w, h, it.gfx.buf)
print('wrote ui_preview.png')
print('ops:', len(it.gfx.ops))
for op in it.gfx.ops[:8]:
    print(op)
