#!/usr/bin/env python3
"""Extract the forward Jinja chain + mirror test cases from cie5ch-light.yaml.

Produces (next to this script):
  cie5ch-tpl.txt      - the calc chain (already {% set %} lines + list output)
  mirror-tests.json   - xy/temp mirror templates with rgbww literals inlined

Requires pyyaml. Then run test-live2.py to verify everything against live HA Jinja.
"""

import json
import os

import yaml

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)

d = yaml.safe_load(open(os.path.join(REPO, "cie5ch-light.yaml")))
L = d[0]["light"][0]


def lit(t, rgb):
    t = t.replace(
        "state_attr('light.living_room_strip_lights', 'rgbww_color')", json.dumps(rgb)
    )
    t = t.replace(
        "state_attr('light.living_room_strip_lights', 'color_temp_kelvin')", "none"
    )
    return t


cases = [
    [0, 86, 0, 210, 109],  # 4500K
    [0, 0, 0, 0, 235],  # 3000K
    [0, 0, 0, 255, 0],  # 6000K
    [0, 0, 255, 0, 0],  # blue
    [255, 0, 0, 0, 0],  # red
    [0, 0, 0, 0, 0],  # all off -> none
    [255, 224, 160, 0, 0],  # peach
    [255, 0, 148, 0, 0],  # magenta (out-of-gamut fallback)
]
tests = []
for c in cases:
    tests.append(["xy " + str(c), lit(L["xy"], c)])
    tests.append(["temp " + str(c), lit(L["temperature_kelvin"], c)])
open(os.path.join(HERE, "mirror-tests.json"), "w").write(json.dumps(tests))

chain = L["turn_on"][0]["variables"]["calc"]
open(os.path.join(HERE, "cie5ch-tpl.txt"), "w").write(chain)
print("extracted chain (%d chars) + %d mirror tests" % (len(chain), len(tests)))
