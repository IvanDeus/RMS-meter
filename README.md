# RMS-meter
A loudness meter for REAPER, written as a JSFX plug-in
# RMS Meter

**A peak / RMS / loudness meter for REAPER, written as a JSFX plug-in.**

`v1.0.1` · JSFX · stereo · Windows / macOS / Linux · no installer, no DLL

RMS Meter is a single-file metering plug-in for [REAPER](https://www.reaper.fm/).
It shows sample peak with peak-hold and clip detection, RMS over a true rectangular
window, ITU-R BS.1770-4 K-weighted loudness (momentary + short-term), and stereo
correlation — in one compact, resizable panel.

It is a **pass-through** effect: audio is never modified, only measured.

---

## Contents

- [Features](#features)
- [Screenshot](#screenshot)
- [Installation](#installation)
- [Usage](#usage)
- [How it measures](#how-it-measures)
- [Performance](#performance)
- [Compatibility](#compatibility)
- [Repository layout](#repository-layout)
- [Development](#development)
- [Contributing](#contributing)
- [Changelog](#changelog)
- [License](#license)

---

## Features

- **Peak** — sample-accurate peak with a falling bar, peak-hold marker and sticky clip LEDs
- **True peak** *(optional)* — 4× inter-sample peak estimate via Catmull-Rom interpolation
- **RMS** — true rectangular sliding window, 50–1000 ms (default 300 ms); cost is independent of window length
- **Loudness** — BS.1770-4 K-weighting with coefficients derived for the current sample rate
  - **M** momentary, 400 ms
  - **S** short-term, 3 s
- **Correlation** — −1 … +1 with a centre-zero bar and 300 ms smoothing
- **Resizable vector UI** — dB scale and grid, colour-zoned bars (green/yellow/red), numeric readout panel, adaptive layout for small windows
- **Click anywhere** to clear peak holds and clip LEDs
- **Pass-through** — zero latency, never alters the signal

## Screenshot

![RMS Meter UI](ui_preview.png)

*Rendered from the plug-in's own `@gfx` drawing code by the test harness. Fonts are a
stand-in for the preview; inside REAPER the readouts use Arial / Consolas.*

## Installation

JSFX plug-ins are plain text files living in REAPER's resource folder — there is
nothing to compile and no 32/64-bit variant to pick.

### 1. Find your REAPER resource path

**REAPER → Options → Show REAPER resource path in explorer/finder**

The `Effects` sub-folder inside it is where plug-ins live.

### 2. Copy the plug-in

```powershell
# Windows (PowerShell) — from a clone of this repo
New-Item -ItemType Directory -Force "$env:APPDATA\REAPER\Effects\Meters" | Out-Null
Copy-Item .\RMS_Meter.jsfx "$env:APPDATA\REAPER\Effects\Meters\" -Force
```

```bash
# macOS / Linux
mkdir -p ~/.config/REAPER/Effects/Meters
cp RMS_Meter.jsfx ~/.config/REAPER/Effects/Meters/
# macOS: ~/Library/Application Support/REAPER/Effects/Meters/
```

### 3. Load it

In REAPER's **FX browser**, open the **JS** category and double-click
**“RMS Meter (Peak / RMS / LUFS)”**.

If it is not listed, right-click inside the FX browser and choose
**Scan for new plugins**, or restart REAPER.

> **Uninstall:** delete `RMS_Meter.jsfx`.

## Usage

| Action | Result |
|---|---|
| Click anywhere in the meter | clear peak holds and clip LEDs |
| Insert on the Master | meter the full mix (recommended) |
| Insert on a track / bus | meter that bus; it is a pass-through, so chain order does not matter |

**Bar anatomy**, top to bottom: clip LED → white line (peak hold) → thin bright line
(current peak) → solid colour fill (RMS). The colour zones are fixed to the scale:
green below −18 dBFS, yellow −18…−6, red above −6.

### Controls

| # | Slider | Default | Range | Description |
|---|---|---|---|---|
| 1 | RMS window (ms) | 300 | 50–1000 | length of the rectangular RMS window |
| 2 | Peak hold (ms) | 1500 | 0–5000 | hold time before the marker starts falling |
| 3 | Peak fall (dB/s) | 18 | 3–60 | release rate of the peak bar |
| 4 | True-peak estimate (4×) | On | Off/On | inter-sample peak detection |
| 5 | Loudness readout (LUFS) | On | Off/On | show/hide the M and S values |
| 6 | Clear clip on play start | On | Off/On | re-arm clip LEDs on every start |

### Reading LUFS

**M** (400 ms) reacts like a fast loudness meter — useful for balancing hits and
dialogue. **S** (3 s) is the one to watch when setting overall level.

Streaming platforms normalise to roughly −14 LUFS *integrated*; a short-term reading
hovering around −14…−11 usually lands close. Broadcast (EBU R128) works to
−23 LUFS integrated. This plug-in intentionally shows **momentary and short-term
only** — integrated loudness and LRA require programme-wide gating and are a
different tool.

## How it measures

**Peak**

```
peak = max(|x[n]|)  over the meter block
```

With true-peak enabled, three Catmull-Rom interpolated points are evaluated between
each pair of samples and the largest magnitude wins.

**RMS** — a genuine rectangular window, not a one-pole approximation:

```
rms = sqrt( (1/N) * sum_{k=0..N-1} x[n-k]^2 )
```

The sum is maintained incrementally (add the new squared sample, subtract the one
leaving the window), so CPU cost does not grow with the window length.

**Loudness** — ITU-R BS.1770-4:

```
L = -0.691 + 10 * log10( sum_ch mean_square(K_weighted_ch) )
```

K-weighting is a high-shelf (~+4 dB above 2 kHz) followed by an RLB high-pass
(~38 Hz), both derived analytically for the *current* sample rate at `@init`,
so the meter is accurate at 44.1, 48, 88.2, 96… kHz alike.

*Reference point:* a 1 kHz sine at −23 dBFS on both channels reads **−23.0 LUFS**
(EBU Tech 3341 case 1).

**Correlation**

```
corr = sum(L*R) / sqrt( sum(L^2) * sum(R^2) )
```

smoothed with a 300 ms one-pole, so it does not flicker.

## Performance

- **CPU:** a few dozen floating-point ops per sample — negligible next to any real
  instrument or effect; safe on the master bus of a large project.
- **Memory:** ≈3 MB at 48 kHz, ≈12 MB at 192 kHz (four ring buffers).
- **Latency:** zero; the plug-in does not touch the audio path.

## Compatibility

- REAPER **5.30 or newer** (uses `gfx_drawstr` alignment flags introduced in 5.30);
  developed against the JSFX reference documentation for REAPER 7.x.
- Windows / macOS / Linux — JSFX is platform independent.
- **Stereo only** (2 in / 2 out).
- The DSP and drawing code are verified by an executable harness (see
  [Development](#development)). EEL2 compile-time compatibility is checked against the
  documented language rules — no `round()`, no scientific-notation literals, explicit
  memory layout. If REAPER still reports a syntax error, please open an issue with the
  exact message.

## Repository layout

```
.
├── RMS_Meter.jsfx      the plug-in — the only file you need
├── README.md
├── CHANGELOG.md
├── ui_preview.png      UI preview rendered from the @gfx code
└── tools/
    ├── eel2.py         minimal EEL2/JSFX interpreter + software rasteriser
    ├── test_meter.py   DSP test suite (reference-implementation cross-checks)
    └── render_ui.py    renders the plug-in UI to a PNG
```

## Development

The plug-in is a single ASCII `.jsfx` file — edit it in any text editor. There is no
build step; REAPER recompiles the file when it is reloaded (or on **FX → Reload**).

### Test harness

Because REAPER is not scriptable from CI, this repo ships a small interpreter that
executes the **actual** `.jsfx` file outside REAPER and checks the numbers against an
independent implementation:

```bash
python3 tools/test_meter.py     # DSP tests  → expects "FAILURES: 0"
python3 tools/render_ui.py      # writes ui_preview.png
```

The suite verifies, among other things:

| Check | Expected |
|---|---|
| 1 kHz sine, −23 dBFS, both channels | peak −23.00, RMS −26.01, LUFS −22.99 |
| K-weighting coefficients @ 48 kHz | match published BS.1770 values to 1e-9 |
| LUFS vs an independent reference (white noise) | agreement to 0.001 dB |
| Anti-phase stereo | correlation −1.000 |
| Full-scale sine | clip flags set, peak 0.00 dBFS |
| RMS window 50/300/1000 ms at 44.1/48/96 kHz | correct, rate independent |
| Block size of 1 sample, mouse reset, silence | correct |

### EEL2 gotchas (please keep these in mind when editing)

- There is **no `if`/`else`** — use `cond ? ( ... ) : ( ... );`
- There is **no `round()`** — use `floor(x + 0.5)`
- There is **no scientific notation** — `1e-6` is a syntax error; write `0.000001`
  (see `tiny_a` / `tiny_p` / `tiny_c` in `@init`)
- `buf[i]` literally means *“the value of `buf`, plus `i`”* — allocate buffers by
  handing out explicit base offsets (see the memory map in `@init`)
- Variable names are **case-insensitive** (`peakL` and `peakl` are the same variable)
  and global unless listed in a function's `local(...)`. Every identifier must be
  unique ignoring case.
- Functions cannot recurse, and must be defined before they are called.
- `gfx_setfont` takes a font **index 1–16**, then face, size, flags (`$'b'` = bold).
- Arrays (`buf[i]`) are auto-allocated; the plug-in uses ~8 s of ring buffers.


## Contributing

Issues and pull requests are welcome. Please:

1. Keep the plug-in a **single, dependency-free `.jsfx`** file.
2. Keep the source **pure ASCII** (REAPER's editor and older installs are safest that way).
3. Run `python3 tools/test_meter.py` and make sure it ends with `FAILURES: 0`.
4. Respect the EEL2 gotchas listed above.

## Changelog

See [CHANGELOG.md](CHANGELOG.md) for the full history. Latest release: **1.0.1**.

## License

MIT — free to use, modify and redistribute, including in commercial projects.
Add the standard `LICENSE` text with your own copyright line if you publish this.

## Acknowledgements

- K-weighting and loudness definitions: **ITU-R BS.1770-4**
- Conformance reference points: **EBU Tech 3341 / R128**
- Coefficient formulation cross-checked against the approach used by
  [libebur128](https://github.com/jiixyj/libebur128)
- Built for [REAPER](https://www.reaper.fm/) by Cockos

2026 [ ivan deus ]
