#!/usr/bin/env python3
"""Full attribute dump of light.strip_lights_cie_5ch (REST)."""

import json
import os
import urllib.request

TOK = (
    open(os.path.expanduser("~/.config/opencode/secrets/home-assistant-token"))
    .read()
    .strip()
)
req = urllib.request.Request(
    "https://ha.melhome.me/api/states/light.strip_lights_cie_5ch",
    headers={"Authorization": "Bearer " + TOK},
)
d = json.loads(urllib.request.urlopen(req, timeout=30).read())
print(json.dumps(d["attributes"], indent=1)[:1500])
