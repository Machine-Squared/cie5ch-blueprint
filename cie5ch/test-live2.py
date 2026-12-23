#!/usr/bin/env python3
import json, os, subprocess, math, sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)


def ha_eval(t):
    r = subprocess.run(
        [
            "python3",
            f"{REPO}/ha_mcp.py",
            "ha_eval_template",
            json.dumps({"template": t}),
        ],
        capture_output=True,
        text=True,
        timeout=300,
        cwd=REPO,
    )
    out = r.stdout.strip()
    try:
        d = json.loads(out)
        return d.get("result") if isinstance(d, dict) else d
    except Exception:
        return "ERR:" + out.replace("\n", " ")[:180] + r.stderr[-120:]


chain = open(os.path.join(HERE, "cie5ch-tpl.txt")).read()
suffix = "{{ [brr, bgg, bbb, cwb, wwb] }}"
assert chain.endswith(suffix)
prefix = chain[: -len(suffix)]

fwd = [
    ("1000K", "{% set color_temp_kelvin = 1000 %}", [255, 47, 0, 0, 0]),
    ("2000K", "{% set color_temp_kelvin = 2000 %}", [255, 155, 26, 0, 69]),
    ("2750K", "{% set color_temp_kelvin = 2750 %}", [193, 127, 0, 0, 213]),
    ("3000K", "{% set color_temp_kelvin = 3000 %}", [0, 0, 0, 0, 235]),
    ("3500K", "{% set color_temp_kelvin = 3500 %}", [0, 80, 0, 74, 213]),
    ("4000K", "{% set color_temp_kelvin = 4000 %}", [0, 88, 0, 173, 190]),
    ("4500K", "{% set color_temp_kelvin = 4500 %}", [0, 86, 0, 210, 109]),
    ("6000K", "{% set color_temp_kelvin = 6000 %}", [0, 0, 0, 255, 0]),
    ("15000K", "{% set color_temp_kelvin = 15000 %}", [0, 151, 237, 227, 0]),
    ("warm-pastel", "{% set x = 0.45 %}{% set y = 0.38 %}", [203, 0, 0, 53, 209]),
    ("D65", "{% set x = 0.312 %}{% set y = 0.329 %}", [0, 108, 115, 247, 0]),
    ("blue-vertex", "{% set x = 0.15 %}{% set y = 0.06 %}", [0, 0, 255, 0, 0]),
    ("magenta-oog", "{% set x = 0.5 %}{% set y = 0.25 %}", [255, 0, 148, 0, 0]),
]
fails = 0
for name, pre, exp in fwd:
    got = ha_eval(pre + chain)
    ok = got == exp
    fails += 0 if ok else 1
    print("FWD %-12s %-22s %s" % (name, got, "OK" if ok else "EXP " + str(exp)))

# passthrough logic
TERN = "{{ [brr, bgg, bbb, cwb, wwb] if (colored or cur is none) else cur }}"
pt = ha_eval(prefix + "{% set colored = false %}{% set cur = [1,2,3,4,5] %}" + TERN)
print("FWD passthrough   %-22s %s" % (pt, "OK" if pt == [1, 2, 3, 4, 5] else "FAIL"))
fails += 0 if pt == [1, 2, 3, 4, 5] else 1
pt2 = ha_eval(
    "{% set color_temp_kelvin = 4500 %}"
    + prefix
    + "{% set colored = false %}{% set cur = none %}"
    + TERN
)
print(
    "FWD cur=none      %-22s %s"
    % (pt2, "OK" if pt2 == [0, 86, 0, 210, 109] else "FAIL")
)
fails += 0 if pt2 == [0, 86, 0, 210, 109] else 1

# ---- mirror tests vs node reference ----
mirrors = json.load(open(os.path.join(HERE, "mirror-tests.json")))
rgbwws = sorted({tuple(json.loads(t[0].split(" ", 1)[1])) for t in mirrors})
js = """
const m = require('%s/cie5ch.js');
const E = m.emitters(3000, 6000);
const cases = %s;
console.log(JSON.stringify(cases.map(c => m.achievedXY({r:c[0],g:c[1],b:c[2],cw:c[3],ww:c[4]}, E))));
""" % (REPO, json.dumps([list(r) for r in rgbwws]))
node = json.loads(
    subprocess.run(["node", "-e", js], capture_output=True, text=True, cwd=REPO).stdout
)
exp_xy = {tuple(k): v for k, v in zip(rgbwws, node)}


def mccamy(x, y):
    n = (x - 0.3320) / (y - 0.1858)
    return -449 * n**3 + 3525 * n**2 - 6823.3 * n + 5520.33


def krystek(T):
    u = (0.860117757 + 1.54118254e-4 * T + 1.28641212e-7 * T * T) / (
        1 + 8.42420235e-4 * T + 7.08145163e-7 * T * T
    )
    v = (0.317398726 + 4.22806245e-5 * T + 4.20481691e-8 * T * T) / (
        1 - 2.89741816e-5 * T + 1.61456053e-7 * T * T
    )
    d = 2 * u - 8 * v + 4
    return 3 * u / d, 2 * v / d


for name, tmpl in mirrors:
    rgb = tuple(json.loads(name.split(" ", 1)[1]))
    got = ha_eval(tmpl)
    kind = name.split()[0]
    zero = sum(rgb) == 0
    if kind == "xy":
        if zero:
            ok = got is None
            print(
                "MIR %-26s %-20s %s" % (name, got, "OK" if ok else "FAIL (want none)")
            )
        else:
            e = exp_xy[rgb]
            K = mccamy(*e)
            k2 = min(15000, max(1000, round(K)))
            x2, y2 = krystek(k2)
            on_locus = ((e[0] - x2) ** 2 + (e[1] - y2) ** 2) ** 0.5 < 0.007
            if on_locus:
                ok = got is None
                print(
                    "MIR %-26s %-20s locus-white -> none %s"
                    % (name, got, "OK" if ok else "FAIL")
                )
            else:
                ok = (
                    isinstance(got, list)
                    and max(abs(a - b) for a, b in zip(got, e)) <= 0.0025
                )
                print(
                    "MIR %-26s %-20s exp~%s %s"
                    % (name, got, [round(v, 4) for v in e], "OK" if ok else "FAIL")
                )
    else:
        if zero:
            ok = got is None
            print(
                "MIR %-26s %-20s %s" % (name, got, "OK" if ok else "FAIL (want none)")
            )
        else:
            e = exp_xy[rgb]
            et = mccamy(*e)
            et = min(15000, max(1000, et))
            ok = isinstance(got, int) and abs(got - et) <= 220
            print("MIR %-26s %-20s exp~%d %s" % (name, got, et, "OK" if ok else "FAIL"))
    fails += 0 if ok else 1

print("ALL OK" if fails == 0 else "FAILURES: %d" % fails)
