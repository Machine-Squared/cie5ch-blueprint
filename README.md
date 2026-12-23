# cie5ch-blueprint

A Home Assistant **template-entity blueprint** that wraps any RGBWW-capable light entity
(WLED 5-channel strips, etc.) and exposes it as a **CIE-xy + color-temperature light**
powered by a physically-motivated 5-channel color mixer.

Give it any CIE 1931 chromaticity `(x, y)` or any CCT in 1000–15000 K and it solves for
the *exact* R/G/B/CW/WW bytes your strip's white LEDs + RGB primaries must emit —
smooth, flat-brightness, gamut-aware, and byte-exact.

```
HA light.turn_on xy_color / color_temp_kelvin
        │
        ▼
┌──────────────────────────── cie5ch blueprint ────────────────────────────┐
│ xy/CCT ──► 6 white-priority barycentric triangles (XYZ-linear)           │
│        ──► flat-luminance normalize (Y→0.8)                              │
│        ──► blend-100 device model: solve (w, cct) byte pair exactly      │
│        ──► light.turn_on rgbww_color + brightness ──► raw light entity   │
└───────────────────────────────────────────────────────────────────────────┘
```

## What you get

Per wrapped device, one entity that:

- accepts `xy_color` (any chromaticity, with a clamped-projection fallback for
  out-of-gamut colors) and `color_temp_kelvin` (1000–15000 K, slider capped via inputs),
- keeps **brightness flat while sliding CCT** (equal perceived luminance, verified flat
  to <2% per step from 2400–15000 K; below ~2400 K dims intentionally — gamut physics),
- shows the right HA state: whites report a live kelvin + `color_temp` mode, colors
  report true `xy` + `xy` mode (hybrid mirror rule — see `cie5ch-blueprint.yaml` comments),
- is **stateless**: brightness-only calls never rewrite color; color-only calls never
  rewrite brightness.

Multiple wrappers = multiple strips, each independently controllable, while a normal HA
light group of the wrappers fans out xy/CCT/brightness to all of them.

## Device requirements (WLED RGB+CCT strips)

The device model is calibrated to this exact firmware config — **verify before use**:

| WLED setting | Required value |
|---|---|
| LED type | Analog PWM, RGB+CCT (5ch) |
| **CCT additive blending** | **100%** |
| Color gamma | **2.8** |
| Auto white calculate | **None** (the blueprint computes white bytes itself) |
| CCT from RGB (`cctFromRgb`) | **Off** |

Why: the blueprint solves `(w, cct)` byte pairs for the exact duty pipeline the device
runs (`duty = gamma(byte)` applied to the *combined* white, then split linearly between
warm/cold LEDs, blend divisor 128 at 100%). Wrong blending/gamma → colors dim or tint
at mid-CCTs. Wrong auto-white → colored commands get white injected and go pastel.

## Install

1. Copy `cie5ch-blueprint.yaml` to your HA config:
   `<config>/blueprints/template/cie5ch.yaml`
2. Add instances to `templates.yaml` — `use_blueprint` goes at **document level**:

```yaml
# light.strip_lights_cie_bed etc.
- use_blueprint:
    path: cie5ch.yaml
    input:
      name: Strip Lights CIE Bed
      unique_id: cie5ch_bed
      target_light: light.living_room_strip_lights   # raw RGBWW light
      min_kelvin: 1000
      max_kelvin: 8000       # UI slider cap; raw calls up to 15000K still work
- use_blueprint:
    path: cie5ch.yaml
    input:
      name: Strip Lights CIE PC
      unique_id: cie5ch_pc
      target_light: light.living_room_right_strip_lights_wled_2
      min_kelvin: 1000
      max_kelvin: 8000
```

3. Developer Tools → Actions → `template.reload` (or restart).
4. Optional: put the wrappers (not the raw lights) into a HA light group — the group
   fans out xy/kelvin/brightness and keeps per-device control.

No HACS, no custom component — plain template entities + a blueprint.

## Tuning knobs

| Knob | Where | Default | Effect |
|---|---|---|---|
| WW / CCT emitter chromaticities | `cie5ch.js` `emitters()` (Krystek 3000 K / 6000 K) + mirrors in `assemble-yaml.py` | Krystek curves | White balance accuracy. Retune if pure W/C whites look tinted. |
| Target luminance `Y_T` | `cie5ch.js` + mirror | 0.8 | Overall brightness curve shape |
| CW luminance weight | mirrors (×0.8) | 0.8 | Relative brightness of cold-white point |
| Edge-blend tolerance `TAU` | `gen-jinja2.py` (0.15) + `cie5ch.js` | 0.15 | How far across triangle edges colors cross-fade (0.1→harder, 0.2→smoother) |
| Blend % / gamma | `cie5ch.js` `BLEND_PCT=100`, `GAMMA=2.8` | match device | **Must match WLED config** |
| Locus threshold | mirrors (0.007) | 0.007 | xy-vs-kelvin mode-switch sensitivity |
| Kelvin slider cap | `max_kelvin` input | 8000 | UI only; the math runs 1000–15000 K |

## The math (short version)

1. CCT → CIE xy via Krystek's blackbody approximation.
2. Work in the affine chart `u = x/y, v = (1−x−y)/y` where XYZ-linear mixing is linear.
3. Six **white-priority triangles** over the gamut: [WW,CW,R], [WW,CW,G], [WW,CW,B],
   [WW,R,G], [CW,B,G], [R,G,B]. Barycentric coordinates pick the containing triangle;
   whites get priority so tints come from the RGB channels, never muddying the white
   pair. The target color must be inside the triangle; a neighbor's edge blends in
   across boundaries (Tolerance-weighted, quadratic falloff) so transitions are smooth,
   and out-of-gamut colors get a clamped-projection fallback.
4. Flat brightness: normalize so relative luminance Y = 0.8 (sRGB luminance weights,
   WW = 1.0, CW = 0.8), so brightness doesn't rollercoaster as you slide CCT.
5. Device solve: WLED gammas the **combined** white byte, then splits warm/cold duty
   linearly. The chain solves that transform's inverse in closed form (2 branches:
   warm-dominant / cold-dominant) so emitted bytes round-trip through the device exactly.
6. State mirrors do the forward direction (rgbww bytes → duties → XYZ → achieved xy →
   McCamy CCT) so HA always shows what the light *actually* produces.

The reference implementation, `cie5ch.js`, is the **source of truth**; the Jinja chain is
generated from the same spec and verified byte-identical against it (see below).

## Development

```
node cie5ch.js                 # self-test: sweep flatness, round-trip, gamut, OOG
python3 cie5ch/assemble-blueprint.py   # regenerate cie5ch-blueprint.yaml + legacy variant
python3 cie5ch/extract-tests.py        # extract chain + mirror tests from generated YAML
python3 cie5ch/test-live2.py           # verify byte-exact against LIVE HA Jinja (needs ha_mcp.py + token)
```

The three implementations — node reference, python simulator (inside `gen-jinja2.py`),
and the generated Jinja chain as evaluated by the real HA instance — are cross-checked
against each other on every change. Any math edit happens in `cie5ch.js` AND the
`STEPS` spec in `gen-jinja2.py`; then regenerate + run all three tests.

### Why the Jinja is one giant `calc:` template

HA's script `variables:` step renders each variable to a string and re-parses it —
and its parser **deliberately keeps scientific-notation numbers as strings**
(`1.11e-16` → str). Tiny barycentric coordinates are common at gamut vertices, and one
string value poisons all later arithmetic (`1 - l11` → int − str TypeError). The entire
chain therefore lives in a **single template** as `{% set %}` lines (native floats
throughout) with one final list literal. Do not split it back into separate variables,
and `| float` wrappers do not fix it. See `cie5ch/extract-tests.py` for the regression
tests that keep it honest.

### Known quirk: exact pure whites

A command of *exactly* 3000 K or 6000 K (the nominal white points) emits pure-white
bytes (`r=g=b=0`), which HA's WLED integration may report as `color_temp` mode with
`rgbww_color: null` (e.g. 6000 K → reports 6535 K, an endpoint artifact of its byte→kelvin
labeling). The mirrors detect this via the target light's reported kelvin, so the wrapper
keeps showing sensible state; the device itself is correct.

## Files

```
cie5ch-blueprint.yaml   the deployable blueprint (generated — edit the generators)
cie5ch.js               node reference solver + self-test (source of truth)
cie5ch/
  assemble-blueprint.py  generator → cie5ch-blueprint.yaml
  gen-jinja2.py          Jinja chain spec (STEPS) + python sim + node cross-check
  assemble-yaml.py       legacy single-entity variant generator (mirrors shared here)
  extract-tests.py       pull chain + mirror tests from generated YAML
  test-live2.py          live HA-Jinja byte-exact test suite (31 tests)
  ha_state.py, ha_full.py  REST state pollers (token: ~/.config/opencode/secrets/)
ha_mcp.py               minimal HA MCP-over-HTTP CLI (used by test-live2.py)
```

## License

MIT — see `LICENSE`.
