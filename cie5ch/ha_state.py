#!/usr/bin/env python3
"""Compact state poller: group, member, and the CIE 5ch template light."""

import json
import os
import urllib.request

TOK = (
    open(os.path.expanduser("~/.config/opencode/secrets/home-assistant-token"))
    .read()
    .strip()
)


def get(eid):
    req = urllib.request.Request(
        "https://ha.melhome.me/api/states/" + eid,
        headers={"Authorization": "Bearer " + TOK},
    )
    d = json.loads(urllib.request.urlopen(req, timeout=30).read())
    a = d["attributes"]
    return {
        "state": d["state"],
        "rgbww": a.get("rgbww_color"),
        "bri": a.get("brightness"),
        "mode": a.get("color_mode"),
        "cct": a.get("color_temp_kelvin"),
        "xy": a.get("xy_color"),
    }


for e in [
    "light.ceiling_lights_2",
    "light.living_room_strip_lights",
    "light.strip_lights_cie_5ch",
]:
    print(e, json.dumps(get(e)))
