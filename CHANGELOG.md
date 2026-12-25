# Changelog

All notable changes to this project are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Planned

- Multichannel support (up to 8 channels) with per-channel bars
- Integrated loudness (LUFS-I) and loudness range (LRA) with BS.1770 gating
- Optional ITU-compliant true-peak oversampling filter (replacing the cubic estimate)
- Configurable meter scale top (+6 dBFS headroom) and ballistics presets
- CLAP / VST3 build so the meter can be used outside REAPER

## [1.0.1] - 2026-12-23

### Fixed

- **Plug-in failed to compile in REAPER** — `@block:243: syntax error`. The rate
  floors were written as `1e-6`, `1e-12` and `1e-20`; **EEL2 number literals are plain
  decimal only and do not support scientific notation**. They are now the named
  constants `tiny_a`, `tiny_p` and `tiny_c`, spelled out in decimal in `@init`.
- Ring buffers are laid out explicitly in one contiguous memory block
  (`m_kbl` / `m_kbr` / `m_rbl` / `m_rbr`, zeroed with `memset`) rather than relying on
  each array name being given its own region. In EEL2 `buf[i]` means
  “the value of `buf`, plus `i`”, so implicit allocation is not guaranteed.

### Changed

- The test harness now models a **flat memory space** (`buf[i] == memory[value(buf)+i]`)
  and rejects scientific-notation literals and unterminated statements, so this whole
  class of compile-time error is caught before release.

## [1.0.0] - 2026-12-23

Initial public release.

### Added

- **Stereo peak meter** with falling peak bar, peak-hold marker and sticky clip LEDs
  (auto re-armed on playback start).
- **True-peak estimate** — optional 4× inter-sample detection using Catmull-Rom
  interpolation over the last four samples (slider-controlled).
- **RMS meter** using a true rectangular sliding window of 50–1000 ms (default 300 ms),
  maintained by an incremental running sum so cost is independent of window length.
- **ITU-R BS.1770-4 loudness**:
  - momentary **M** (400 ms window),
  - short-term **S** (3 s window),
  - K-weighting coefficients (high-shelf + RLB high-pass) derived for the current
    sample rate at `@init`, so 44.1/48/96 kHz are all accurate.
- **Stereo correlation meter** (−1 … +1) with a centre-zero bar and 300 ms smoothing.
- **Custom vector UI**: header with live RMS-window readout, dB scale and grid,
  colour-zoned bars (green below −18 dBFS, yellow −18…−6, red above −6), numeric
  readout panel, footer hint.
- **Adaptive layout**: numeric type scales with window width and row labels/units are
  hidden automatically when the panel gets narrow.
- **Click-to-reset** of peak holds and clip indicators anywhere in the meter graphic.
- **Six automatable sliders**: RMS window, peak hold time, peak fall rate,
  true-peak on/off, loudness readout on/off, clear-clip-on-play on/off.
- **Zero-latency pass-through** processing; the plug-in never modifies audio.
- **Test harness** (not required to run the plug-in):
  - `tools/eel2.py` — a minimal EEL2/JSFX interpreter with a software rasteriser,
  - `tools/test_meter.py` — DSP test suite with an independent reference
    implementation,
  - `tools/render_ui.py` — renders the plug-in UI to `ui_preview.png`.

### Fixed

Issues caught by the test harness before the first release:

- Replaced `round()`, which is **not part of EEL2**, with `floor(x + 0.5)` — the
  original code would have failed to compile inside REAPER.
- `gfx_setfont` index could exceed the valid 1–16 range in the footer.
- Case-insensitive variable aliasing (`W` vs `w`) that would have corrupted the DSP
  state when `@gfx` ran.
- Correlation bar could escape the panel in very short windows.
- The “Loudness readout” slider was not wired to the display.

### Verified

- 1 kHz sine at −23 dBFS on both channels → peak −23.00 dBFS, RMS −26.01 dBFS,
  **−22.99 LUFS** (EBU Tech 3341 reference point).
- K-weighting coefficients at 48 kHz match the published BS.1770 values to 1e-9.
- LUFS matches an independent implementation to 0.001 dB on white noise; no drift on
  the 3 s short-term window.
- Correct results at 44.1, 48 and 96 kHz, with block sizes down to 1 sample.
- Anti-phase stereo reads correlation −1.000; full-scale input sets the clip flags;
  silence falls to the meter floor.

---

Version numbering follows [SemVer](https://semver.org/): `MAJOR.MINOR.PATCH`, where
the major version changes if the slider set or saved-state layout changes in a way
that breaks existing projects.
