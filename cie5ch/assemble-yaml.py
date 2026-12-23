#!/usr/bin/env python3
"""Rebuild cie5ch-light.yaml from HEAD comments + mirrors + the Jinja chain.

The math chain lives in ONE folded `calc:` variable as {% set %} lines so all
values stay native Jinja floats: HA's script `variables:` step renders each
variable to a string and re-parses it, and _parse_result() deliberately keeps
scientific-notation numerics as strings (1.11e-16 -> str), which poisons
downstream arithmetic (int - str). One template = one parse = immune.
"""

import importlib.util
import os

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)

spec = importlib.util.spec_from_file_location(
    "gen_jinja2", os.path.join(HERE, "gen-jinja2.py")
)
g = importlib.util.module_from_spec(spec)
spec.loader.exec_module(g)

VARS = g.jinja_block(indent="              ")

# Shared XYZ-mix Jinja (used in temperature_kelvin mirror).
# rgbww bytes -> device duties (blend+100 model): duty_white = gamma(max byte)
# * byte/max  (device gammas the combined white then splits linearly).
MIX = """          {# STATE MIRROR MATH (shared by both mirrors): read the target's rgbww bytes and recompute the ACTUAL emitted chromaticity — each channel's duty is its byte**2.8 (WLED gamma), whites use the device's blend+100 split (the combined white byte is gamma'd once, then split warm/cold linearly), then XYZ-mix all channels by their emitter chromaticities (R/G/B = sRGB vertices, WW = 3000K, CW = 6000K). #}
          {% set rgbww = state_attr('light.living_room_strip_lights', 'rgbww_color') %}
          {% set ct = state_attr('light.living_room_strip_lights', 'color_temp_kelvin') %}
          {% if rgbww and (rgbww | sum) > 0 %}
            {% set cw = rgbww[3] %}
            {% set ww = rgbww[4] %}
            {% set mx = [ww, cw] | max %}
            {% set chans = [[(rgbww[0] / 255) ** 2.8 * 0.2126, 0.64, 0.33], [(rgbww[1] / 255) ** 2.8 * 0.7152, 0.30, 0.60], [(rgbww[2] / 255) ** 2.8 * 0.0722, 0.15, 0.06]] %}
            {% if mx > 0 %}
              {% set wd = (mx / 255) ** 2.8 %}
              {% set chans = chans + [[wd * ww / mx, 0.43696, 0.40441], [wd * cw / mx * 0.8, 0.32214, 0.33157]] %}
            {% endif %}
            {% set ch = namespace(X=0, Y=0, Z=0) %}
            {% for c in chans %}
              {% set ch.X = ch.X + c[0] * c[1] / c[2] %}
              {% set ch.Y = ch.Y + c[0] %}
              {% set ch.Z = ch.Z + c[0] * (1 - c[1] - c[2]) / c[2] %}
            {% endfor %}
            {% set tot = ch.X + ch.Y + ch.Z %}"""

# xy mirror: reports the true xy ONLY for colors off the blackbody locus.
# On-locus whites output none, so the template light keeps color_mode=color_temp
# and HA core (light/entity.py) only exposes color_temp_kelvin while in that
# mode; off-locus colors flip the mode to xy and get an exact chromaticity.
XY = (
    MIX
    + """
            {% set x = ch.X / [tot, 1e-9] | max %}
            {% set y = ch.Y / [tot, 1e-9] | max %}
            {% set dn = y - 0.1858 %}
            {% if dn | abs > 1e-6 %}
              {% set n = (x - 0.3320) / dn %}
              {% set k = -449 * n ** 3 + 3525 * n ** 2 - 6823.3 * n + 5520.33 %}
              {% set k = [1000, [15000, k | round(0) | int] | min] | max %}
              {% set ku = (0.860117757 + 0.000154118254 * k + 1.28641212e-7 * k * k) / (1 + 0.000842420235 * k + 7.08145163e-7 * k * k) %}
              {% set kv = (0.317398726 + 0.0000422806245 * k + 4.20481691e-8 * k * k) / (1 - 0.0000289741816 * k + 1.61456053e-7 * k * k) %}
              {% set dd = 2 * ku - 8 * kv + 4 %}
              {% set dist = ((x - 3 * ku / dd) ** 2 + (y - 2 * kv / dd) ** 2) ** 0.5 %}
              {% if dist < 0.007 %}
                {{ none }}
              {% else %}
                {{ [x | round(4), y | round(4)] }}
              {% endif %}
            {% else %}
              {{ [x | round(4), y | round(4)] }}
            {% endif %}
          {% else %}
            {{ none }}
          {% endif %}"""
)

HEAD = """# Strip Lights (CIE 5ch) — full colorimetric RGBWW mixer for the WLED 5-channel
# analog strips (WW pinned to 3000K, CW pinned to 6000K; RGB diodes extend the
# gamut below WW and into saturated colors). Accepts xy (set_xy) and color
# temperature; mirrors state from the left strip; drives the group in sync.
#
# HOW IT WORKS
#   xy -> barycentric mix over 6 candidate emitter triangles (white-priority),
#   blended with neighbouring triangles that share an edge (TAU) so transitions
#   across triangle boundaries are smooth. Blending is exact: every triangle
#   containing the target reproduces its chromaticity, so any mix of them does
#   too. Brightness is then normalized to a constant relative luminance (Y_T)
#   so sliding the CCT slider never changes perceived brightness.
#   White path replicates the WLED device exactly: the device gammas the single
#   white byte, then splits warm/cold duty LINEARLY in duty space (BusPwm::show,
#   TYPE_ANALOG_5CH). This template solves for the (white, cct) pair directly
#   and emits the exact on-grid rgbww bytes HA's python-wled library round-trips.
#
# TUNING KNOBS (edit the numbers below; keep them in sync with cie5ch.js)
#   1.25              = 1/Y_CW — CW relative luminance at full duty (Y_CW=0.8).
#                       Raise Y_CW (-> 1/0.8 smaller) if CW looks too bright.
#   4.703668862652869 = 1/Y_R   (Y_R = 0.2126)
#   1.3982102908277405= 1/Y_G   (Y_G = 0.7152)
#   13.850415512465375= 1/Y_B   (Y_B = 0.0722)
#   0.2126/0.7152/0.0722 in Ym = same RGB luminances
#   0.8 in Ym / s3    = Y_CW (cold white luminance) / Y_T (brightness target).
#   128 and 1.9921875 = device white split divisor (255-127) and duty-sum
#                       headroom (255/128) for CCT blend +100 (internal 127).
#                       BOTH UNITS MUST KEEP BLEND AT +100.
#   0.15 in aNN       = TAU, triangle-edge blend width (lambda units).
#   2.8               = WLED color gamma (must match device gamma, both units).
#
# BRIGHTNESS-ONLY CHANGES pass through the member's current rgbww unchanged
# (colored/cur) so dragging brightness never re-derives color from stale attrs.
#
# THE CHAIN RUNS IN ONE `calc:` VARIABLE ({% set %} lines, native floats).
# Do NOT split it back into per-variable entries: HA script variables render
# to strings and _parse_result() rejects scientific notation (keeps it a
# string) -> "1 - l11" -> int - str TypeError. See cie5ch/README.md.
#
# DEPENDS ON: light.ceiling_lights_2 (group), light.living_room_strip_lights
#             (rgbww mirror source), light.living_room_right_strip_lights_wled_2
#
"""

TOP = (
    """- light:
    - name: Strip Lights (CIE 5ch)
      unique_id: strip_lights_cie5ch
      icon: mdi:led-strip-variant
      min_kelvin: 1000
      max_kelvin: 8000
      state: "{{ states('light.ceiling_lights_2') }}"
      level: "{{ state_attr('light.ceiling_lights_2', 'brightness') }}"
      xy: >-
"""
    + XY
    + """
      temperature_kelvin: >-
"""
    + MIX
    + """
            {% set x = ch.X / [tot, 1e-9] | max %}
            {% set y = ch.Y / [tot, 1e-9] | max %}
            {% set dn = y - 0.1858 %}
            {% if dn | abs > 1e-6 %}
              {% set n = (x - 0.3320) / dn %}
              {% set cct = -449 * n ** 3 + 3525 * n ** 2 - 6823.3 * n + 5520.33 %}
              {{ [1000, [15000, cct | round(0) | int] | min] | max }}
            {% else %}
              {{ none }}
            {% endif %}
          {% else %}
            {{ ct if ct is not none else none }}
          {% endif %}
      turn_on: &strip_cie5ch
        - variables:
            colored: "{{ (color_temp_kelvin is defined) or (x is defined) }}"
            cur: "{{ state_attr('light.living_room_strip_lights', 'rgbww_color') }}"
            calc: >-
              {% set k = (color_temp_kelvin if color_temp_kelvin is defined else none) or state_attr('light.ceiling_lights_2', 'color_temp_kelvin') | float(4000) %}
              {% set ku = (0.860117757 + 0.000154118254 * k + 1.28641212e-7 * k * k) / (1 + 0.000842420235 * k + 7.08145163e-7 * k * k) %}
              {% set kv = (0.317398726 + 0.0000422806245 * k + 4.20481691e-8 * k * k) / (1 - 0.0000289741816 * k + 1.61456053e-7 * k * k) %}
              {% set tx = (x | float(0.4)) if x is defined else 3 * ku / (2 * ku - 8 * kv + 4) %}
              {% set ty = (y | float(0.4)) if y is defined else 2 * kv / (2 * ku - 8 * kv + 4) %}
              {% set pu = tx / ty %}
              {% set pv = (1 - tx - ty) / ty %}
"""
)

MID = """              {{ [brr, bgg, bbb, cwb, wwb] }}
            bri: "{{ (brightness if brightness is defined else none) or state_attr('light.ceiling_lights_2', 'brightness') | float(255) }}"
        - action: light.turn_on
          target:
            entity_id:
              - light.ceiling_lights_2
          data:
            rgbww_color: "{{ calc if (colored or cur is none) else cur }}"
            brightness: "{{ bri | round | int }}"
      set_level: *strip_cie5ch
      set_temperature: *strip_cie5ch
      set_xy: *strip_cie5ch
      turn_off:
        - action: light.turn_off
          target:
            entity_id:
              - light.ceiling_lights_2
"""

out = HEAD + TOP + VARS + "\n" + MID
open(os.path.join(REPO, "cie5ch-light.yaml"), "w").write(out)
print("bytes:", len(out))
