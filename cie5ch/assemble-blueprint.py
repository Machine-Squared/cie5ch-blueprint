#!/usr/bin/env python3
"""Rebuild cie5ch-blueprint.yaml — a generic template-entity blueprint that
wraps ANY RGBWW-capable light (WLED 5ch) into a CIE-xy + color-temp light.

Instantiate from templates.yaml with:

    - use_blueprint:
        path: cie5ch.yaml
        input:
          name: Strip Lights CIE Bed
          unique_id: cie5ch_bed
          target_light: light.living_room_strip_lights

Blueprint inputs are injected as Jinja variables via the section `variables:`
map (core pattern: template/blueprints/inverted_binary_sensor.yaml), so every
entity template can reference `target_light`. The action scripts can NOT see
entity variables, so scripts reference `!input target_light` only at whole-YAML
nodes (target:) and otherwise stay stateless: no stale-group reads, no rgbww
passthrough — brightness-only calls simply send brightness and the device
keeps its own color.

The math is single-sourced: gen-jinja2.py (chain) + assemble-yaml.py (mirrors).
Comments added here land verbatim in the generated blueprint, so the deployed
file is the annotated one.

NOTE: `use_blueprint` is only valid at the DOCUMENT level in templates.yaml
(`- use_blueprint: ...`), NOT inside a `- light:` list item.
"""

import importlib.util
import os

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)


def _load(name):
    spec = importlib.util.spec_from_file_location(name, os.path.join(HERE, name))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


g = _load("gen-jinja2.py")
ay = _load("assemble-yaml.py")  # also rebuilds cie5ch-light.yaml (single source)

VARS = g.jinja_block(indent="            ")

# The mirrors in assemble-yaml.py are hardcoded to one entity; the blueprint
# parameterizes them via the `target_light` Jinja variable (injected by the
# `variables:` section below).
TARGET_ATTR = "state_attr('light.living_room_strip_lights', 'rgbww_color')"
TARGET_CT = "state_attr('light.living_room_strip_lights', 'color_temp_kelvin')"


def _param(s):
    return s.replace(TARGET_ATTR, "state_attr(target_light, 'rgbww_color')").replace(
        TARGET_CT, "state_attr(target_light, 'color_temp_kelvin')"
    )


MIX = _param(ay.MIX)
XY = _param(ay.XY)

HEAD = """\
# =============================================================================
# CIE 5-channel light wrapper — Home Assistant template-entity blueprint
# =============================================================================
# Wraps ANY rgbww-capable light entity (built for WLED 5-channel RGB+CCT) into
# a light whose interface is color science instead of LED plumbing:
#
#   * You command it in CIE xy chromaticity or correlated color temperature.
#   * It solves the best emitter mix (warm white + cold white + sRGB RGB) with
#     a white-priority 6-triangle barycentric model, keeps brightness flat
#     across the whole kelvin range, and sends exact rgbww bytes to the target.
#   * Its state mirrors the target, showing a live kelvin value for whites and
#     true xy for colors (see the mirror comments below for how that works).
#
# Math source of truth: ../cie5ch.js (node reference, `node cie5ch.js` runs a
# full sweep + round-trip self-test). This file is GENERATED — edit
# assemble-blueprint.py / gen-jinja2.py and re-run, never edit the YAML by
# hand. Pipeline: node sweep == python sim == live HA Jinja (see README.md).
#
# Device requirements on the target WLED (both channels matter to the math):
#   * "CCT additive blending" = 100%   (the white-byte split model below)
#   * color gamma = 2.8                (same curve the encoder assumes)
#   * "Auto white from RGB" = None     (we compute every byte ourselves)
#   * cctFromRgb OFF
#
# Deploy: copy to <config>/blueprints/template/cie5ch.yaml, then instantiate
# from templates.yaml (see module docstring of cie5ch/assemble-blueprint.py).
# =============================================================================
blueprint:
  name: CIE 5-channel light wrapper
  description: >-
    Wraps an RGBWW-capable light entity (e.g. WLED 5-channel RGB+CCT) into a
    light with a CIE-xy + correlated-color-temperature interface. Accepts
    color_temp_kelvin and xy_color; solves the emitter mix with a white-priority
    6-triangle barycentric model and flat-luminance CCT, then sends exact
    rgbww bytes to the target. State mirrors the target entity.
  domain: template
  input:
    name:
      name: Name
      selector:
        text: {}
    unique_id:
      name: Unique ID
      selector:
        text: {}
    target_light:
      name: Target light
      description: RGBWW-capable light entity to wrap (WLED 5ch recommended).
      selector:
        entity:
          domain: light
    min_kelvin:
      name: Minimum color temperature (K)
      default: 1000
      selector:
        number:
          min: 1000
          max: 5000
          step: 100
          unit_of_measurement: K
    max_kelvin:
      name: Maximum color temperature (K)
      default: 8000
      selector:
        number:
          min: 3000
          max: 20000
          step: 100
          unit_of_measurement: K

# `variables:` is the bridge between blueprint inputs and Jinja: HA merges it
# into every ENTITY template's run variables (core pattern: the built-in
# inverted_binary_sensor blueprint), so `{{ target_light }}` resolves inside
# state/level/xy/temperature below. Action SCRIPTS never see these, which is
# why turn_on uses `!input target_light` at whole-YAML nodes instead.
variables:
  target_light: !input target_light
name: !input name
unique_id: !input unique_id
light:
  - icon: mdi:led-strip-variant
    min_kelvin: !input min_kelvin
    max_kelvin: !input max_kelvin

    # State mirror: on/off + brightness are pure passthroughs of the target.
    state: "{{ states(target_light) }}"
    level: "{{ state_attr(target_light, 'brightness') }}"

    # xy mirror (the hybrid one). HA only ever shows ONE color interface:
    # the template light exposes both xy and color_temp, and whichever mirror
    # answers last wins the color_mode. To keep a working kelvin slider for
    # whites while still showing exact chromaticity for colors, this mirror
    # plays possum: it reports `none` (staying in color_temp mode) when the
    # light's ACHIEVED chromaticity sits within 0.007 of the blackbody locus
    # (computed via McCamy's CCT approximation + Krystek locus lookup); off-
    # locus colors report their true xy and flip the mode to xy.
    xy: >-
"""

# Between the two mirrors: the temperature mirror.
MID = """
    # Color-temperature mirror. Same XYZ math as the xy mirror, but reports
    # the McCamy CCT of the achieved chromaticity — i.e. the kelvin the light
    # is ACTUALLY emitting (the device cct byte is just a duty ratio, not a
    # measured color). The `else` branch handles WLED's pure-white quirk: HA
    # normalizes all-white rgbww bytes (r=g=b=w=0) to plain color_temp mode
    # with the rgbww attribute NULL, so we fall back to the target's reported
    # kelvin (hence the `ct` read above).
    temperature_kelvin: >-
"""

# Closes the temperature mirror + the command path.
TAIL = """
    # ---------------------------------------------------------------------
    # Command path. All light modes (turn_on / set_level / set_temperature /
    # set_xy) share one script via the &cie5ch anchor.
    #
    # THE calc: RULE — the entire 121-step math chain lives inside ONE folded
    # template as Jinja `set` lines. HA renders script `variables:` one template
    # `variables:` one template at a time and re-parses each rendered string;
    # its parser deliberately keeps scientific notation (tiny floats like
    # 1.11e-16) as STRINGS, so a split chain dies on the next arithmetic
    # ("int - str"). One template => one parse (the final list literal) =>
    # native floats throughout. Never split it up.
    #
    # `colored` is true iff the command carries a color (kelvin or xy); it
    # selects between the four branches below. The script is stateless:
    # brightness-only calls send brightness alone and the device keeps its
    # current color — no stale-state reads, no rewrite.
    turn_on: &cie5ch
      - variables:
          calc: >-
            {% set k = (color_temp_kelvin | float) if color_temp_kelvin is defined else 4000.0 %}
            {% set ku = (0.860117757 + 0.000154118254 * k + 1.28641212e-7 * k * k) / (1 + 0.000842420235 * k + 7.08145163e-7 * k * k) %}
            {% set kv = (0.317398726 + 0.0000422806245 * k + 4.20481691e-8 * k * k) / (1 - 0.0000289741816 * k + 1.61456053e-7 * k * k) %}
            {% set tx = (x | float(0.4)) if x is defined else 3 * ku / (2 * ku - 8 * kv + 4) %}
            {% set ty = (y | float(0.4)) if y is defined else 2 * kv / (2 * ku - 8 * kv + 4) %}
            {% set pu = tx / ty %}
            {% set pv = (1 - tx - ty) / ty %}
"""

END = """
            {{ [brr, bgg, bbb, cwb, wwb] }}
          # colored: did the command carry a color (kelvin or xy)?
          colored: "{{ (color_temp_kelvin is defined) or (x is defined) }}"
      # color + brightness: send solved rgbww bytes AND brightness
      - if:
          - "{{ colored and brightness is defined }}"
        then:
          - action: light.turn_on
            target:
              entity_id: !input target_light
            data:
              rgbww_color: "{{ calc }}"
              brightness: "{{ brightness | round | int }}"
      # color only: new color, device keeps its current brightness
      - if:
          - "{{ colored and brightness is not defined }}"
        then:
          - action: light.turn_on
            target:
              entity_id: !input target_light
            data:
              rgbww_color: "{{ calc }}"
      # brightness only: device keeps its own color (nothing to re-solve)
      - if:
          - "{{ not colored and brightness is defined }}"
        then:
          - action: light.turn_on
            target:
              entity_id: !input target_light
            data:
              brightness: "{{ brightness | round | int }}"
      # bare turn_on (no params at all)
      - if:
          - "{{ not colored and brightness is not defined }}"
        then:
          - action: light.turn_on
            target:
              entity_id: !input target_light
    # every action mode runs the same script; HA passes the respective
    # light-service kwargs (brightness / color_temp_kelvin / xy_color...)
    set_level: *cie5ch
    set_temperature: *cie5ch
    set_xy: *cie5ch
    turn_off:
      - action: light.turn_off
        target:
          entity_id: !input target_light
"""

# The tail of the temperature mirror: xy -> McCamy CCT, with the pure-white
# (`ct`) fallback.
CT_TAIL = """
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
"""

BODY = HEAD + XY + MID + MIX + CT_TAIL + TAIL + VARS + END

open(os.path.join(REPO, "cie5ch-blueprint.yaml"), "w").write(BODY)
print("bytes:", len(BODY))
