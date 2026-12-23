#!/usr/bin/env python3
# Generates the Jinja variables block for cie5ch-light.yaml v2 AND simulates it
# (in-process, Python) cross-checking against the node reference (cie5ch.js).
#
# Spec syntax: Python/Jinja shared subset. Helpers (transformed for Jinja):
#   floor(X)          -> (X)|int
#   min(a,b,...)      -> [a, b, ...] | min      (filter form: always safe)
#   max(a,b,...)      -> [a, b, ...] | max
#   cond(c, a, b)     -> (a if c else b)
import json, math, os, subprocess, sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)

# (name, expr) steps; pu/pv injected before the chain.
STEPS = [
    # lambdas (affine-collapsed barycentrics, full double precision)
    ("l11", "3.6748087563220366 + -1.8087727891158183 * pu + -1.8357434850716132 * pv"),
    ("l12", "-1.2559400613643901 + 0.57127066793402270 * pu + 1.6282330924158064 * pv"),
    (
        "l21",
        "-0.89292949855328385 + 2.1750953443481964 * pu + -1.1677090417248868 * pv",
    ),
    (
        "l22",
        "0.039489484953684650 + -0.55857088619092832 * pu + 1.4387757488506774 * pv",
    ),
    (
        "l31",
        "-4.3796582851427655 + 5.2161338031739488 * pu + -0.65777287768041315 * pv",
    ),
    ("l32", "5.7016084366688924 + -5.4969307485461751 * pu + 0.61068747605290208 * pv"),
    (
        "l41",
        "-0.75368793840750359 + 0.20555125592931933 * pu + 3.9054738626570642 * pv",
    ),
    (
        "l42",
        "-0.043252366861660896 + 0.61179610005318008 * pu + -1.5758740989895756 * pv",
    ),
    (
        "l51",
        "-1.4105438688734904 + 2.9735789668143853 * pu + -0.45747368720221310 * pv",
    ),
    (
        "l52",
        "0.082449426083000307 + -0.20083933066146006 * pu + 0.10782143548637844 * pv",
    ),
    (
        "l61",
        "-0.32690763052208838 + 0.68915662650602405 * pu + -0.10602409638554215 * pv",
    ),
    (
        "l62",
        "1.3416331994645248 + -0.69317269076305221 * pu + 0.029718875502008024 * pv",
    ),
    ("l13", "1 - l11 - l12"),
    ("l23", "1 - l21 - l22"),
    ("l33", "1 - l31 - l32"),
    ("l43", "1 - l41 - l42"),
    ("l53", "1 - l51 - l52"),
    ("l63", "1 - l61 - l62"),
    ("o1", "l11 >= -0.005 and l12 >= -0.005 and l13 >= -0.005"),
    ("o2", "l21 >= -0.005 and l22 >= -0.005 and l23 >= -0.005"),
    ("o3", "l31 >= -0.005 and l32 >= -0.005 and l33 >= -0.005"),
    ("o4", "l41 >= -0.005 and l42 >= -0.005 and l43 >= -0.005"),
    ("o5", "l51 >= -0.005 and l52 >= -0.005 and l53 >= -0.005"),
    ("o6", "l61 >= -0.005 and l62 >= -0.005 and l63 >= -0.005"),
    ("t1ww", "max(0, l11)"),
    ("t1cw", "max(0, l12)"),
    ("t1r", "max(0, l13)"),
    ("t2ww", "max(0, l21)"),
    ("t2cw", "max(0, l22)"),
    ("t2g", "max(0, l23)"),
    ("t3ww", "max(0, l31)"),
    ("t3cw", "max(0, l32)"),
    ("t3b", "max(0, l33)"),
    ("t4ww", "max(0, l41)"),
    ("t4r", "max(0, l42)"),
    ("t4g", "max(0, l43)"),
    ("t5cw", "max(0, l51)"),
    ("t5b", "max(0, l52)"),
    ("t5g", "max(0, l53)"),
    ("t6r", "max(0, l61)"),
    ("t6g", "max(0, l62)"),
    ("t6b", "max(0, l63)"),
    ("m1", "max(t1ww, 1.25 * t1cw, 4.703668862652869 * t1r, 1e-06)"),
    ("m2", "max(t2ww, 1.25 * t2cw, 1.3982102908277405 * t2g, 1e-06)"),
    ("m3", "max(t3ww, 1.25 * t3cw, 13.850415512465375 * t3b, 1e-06)"),
    ("m4", "max(t4ww, 4.703668862652869 * t4r, 1.3982102908277405 * t4g, 1e-06)"),
    (
        "m5",
        "max(1.25 * t5cw, 13.850415512465375 * t5b, 1.3982102908277405 * t5g, 1e-06)",
    ),
    (
        "m6",
        "max(4.703668862652869 * t6r, 1.3982102908277405 * t6g, 13.850415512465375 * t6b, 1e-06)",
    ),
    ("win1", "cond(o1, 1, 0)"),
    ("win2", "cond(o2 and not o1, 1, 0)"),
    ("win3", "cond(o3 and not (o1 or o2), 1, 0)"),
    ("win4", "cond(o4 and not (o1 or o2 or o3), 1, 0)"),
    ("win5", "cond(o5 and not (o1 or o2 or o3 or o4), 1, 0)"),
    ("win6", "cond(o6 and not (o1 or o2 or o3 or o4 or o5), 1, 0)"),
    ("a12", "cond(win1 == 1 and o2, min(1, max(0, 1 - l13 / 0.15)) ** 2, 0)"),
    ("a21", "cond(win2 == 1 and o1, min(1, max(0, 1 - l23 / 0.15)) ** 2, 0)"),
    ("a13", "cond(win1 == 1 and o3, min(1, max(0, 1 - l13 / 0.15)) ** 2, 0)"),
    ("a31", "cond(win3 == 1 and o1, min(1, max(0, 1 - l33 / 0.15)) ** 2, 0)"),
    ("a14", "cond(win1 == 1 and o4, min(1, max(0, 1 - l12 / 0.15)) ** 2, 0)"),
    ("a41", "cond(win4 == 1 and o1, min(1, max(0, 1 - l43 / 0.15)) ** 2, 0)"),
    ("a23", "cond(win2 == 1 and o3, min(1, max(0, 1 - l23 / 0.15)) ** 2, 0)"),
    ("a32", "cond(win3 == 1 and o2, min(1, max(0, 1 - l33 / 0.15)) ** 2, 0)"),
    ("a24", "cond(win2 == 1 and o4, min(1, max(0, 1 - l22 / 0.15)) ** 2, 0)"),
    ("a42", "cond(win4 == 1 and o2, min(1, max(0, 1 - l42 / 0.15)) ** 2, 0)"),
    ("a25", "cond(win2 == 1 and o5, min(1, max(0, 1 - l21 / 0.15)) ** 2, 0)"),
    ("a52", "cond(win5 == 1 and o2, min(1, max(0, 1 - l53 / 0.15)) ** 2, 0)"),
    ("a35", "cond(win3 == 1 and o5, min(1, max(0, 1 - l31 / 0.15)) ** 2, 0)"),
    ("a53", "cond(win5 == 1 and o3, min(1, max(0, 1 - l52 / 0.15)) ** 2, 0)"),
    ("a46", "cond(win4 == 1 and o6, min(1, max(0, 1 - l41 / 0.15)) ** 2, 0)"),
    ("a64", "cond(win6 == 1 and o4, min(1, max(0, 1 - l63 / 0.15)) ** 2, 0)"),
    ("a56", "cond(win5 == 1 and o6, min(1, max(0, 1 - l51 / 0.15)) ** 2, 0)"),
    ("a65", "cond(win6 == 1 and o5, min(1, max(0, 1 - l61 / 0.15)) ** 2, 0)"),
    ("wt1", "win1 + a21 + a31 + a41"),
    ("wt2", "win2 + a12 + a32 + a42 + a52"),
    ("wt3", "win3 + a13 + a23 + a53"),
    ("wt4", "win4 + a14 + a24 + a64"),
    ("wt5", "win5 + a25 + a35 + a65"),
    ("wt6", "win6 + a46 + a56"),
    ("fb", "cond(not (o1 or o2 or o3 or o4 or o5 or o6), 1, 0)"),
    ("wt6f", "wt6 + fb"),
    ("Stot", "wt1 + wt2 + wt3 + wt4 + wt5 + wt6f"),
    (
        "dww",
        "(wt1 * t1ww / m1 + wt2 * t2ww / m2 + wt3 * t3ww / m3 + wt4 * t4ww / m4) / Stot",
    ),
    (
        "dcw",
        "(1.25 * (wt1 * t1cw / m1 + wt2 * t2cw / m2 + wt3 * t3cw / m3 + wt5 * t5cw / m5)) / Stot",
    ),
    (
        "dr",
        "(4.703668862652869 * (wt1 * t1r / m1 + wt4 * t4r / m4 + wt6f * t6r / m6)) / Stot",
    ),
    (
        "dg",
        "(1.3982102908277405 * (wt2 * t2g / m2 + wt4 * t4g / m4 + wt5 * t5g / m5 + wt6f * t6g / m6)) / Stot",
    ),
    (
        "db",
        "(13.850415512465375 * (wt3 * t3b / m3 + wt5 * t5b / m5 + wt6f * t6b / m6)) / Stot",
    ),
    ("ws", "dww + dcw"),
    (
        "s12",
        "min(1, 1.9921875 / max(ws, 1e-09), 1 / max(dww, dcw, 1e-06))",
    ),  # 255/(255-127) blend+100 headroom
    ("ur", "dr * s12"),
    ("ug", "dg * s12"),
    ("ub", "db * s12"),
    ("uw", "dww * s12"),
    ("uc", "dcw * s12"),
    ("Ym", "0.2126 * ur + 0.7152 * ug + 0.0722 * ub + uw + 0.8 * uc"),
    ("mmx", "max(ur, ug, ub, uw, uc, 1e-09)"),
    ("s3", "min(0.8 / max(Ym, 1e-09), 1 / mmx)"),
    ("ur3", "ur * s3"),
    ("ug3", "ug * s3"),
    ("ub3", "ub * s3"),
    ("uw3", "uw * s3"),
    ("uc3", "uc * s3"),
    ("brr", "floor(255 * ur3 ** (1 / 2.8) + 0.5)"),
    ("bgg", "floor(255 * ug3 ** (1 / 2.8) + 0.5)"),
    ("bbb", "floor(255 * ub3 ** (1 / 2.8) + 0.5)"),
    # white: closed-form inverse of the blend+100 device path (D = 255-127 = 128):
    # dominant white saturates at full gamma(w); other scales by cct over 128.
    ("wmax", "max(uw3, uc3)"),
    ("w", "cond(wmax <= 1e-09, 0, floor(255 * wmax ** (1 / 2.8) + 0.5))"),
    (
        "cct",
        "cond(wmax <= 1e-09, 127, cond(uw3 >= uc3, min(127, floor(128 * uc3 / max(uw3, 1e-09) + 0.5)), 255 - min(127, floor(128 * uw3 / max(uc3, 1e-09) + 0.5))))",
    ),
    ("wm", "min(255, floor((255 - cct) * 255 / 128))"),
    ("cm", "min(255, floor(cct * 255 / 128))"),
    ("wwb", "floor(w * wm / 255)"),
    ("cwb", "floor(w * cm / 255)"),
]


def split_top(s):
    out, depth, cur = [], 0, ""
    for ch in s:
        if ch in "([{":
            depth += 1
        elif ch in ")]}":
            depth -= 1
        if ch == "," and depth == 0:
            out.append(cur)
            cur = ""
        else:
            cur += ch
    out.append(cur)
    return out


def find_close(s, i):
    depth = 0
    while i < len(s):
        if s[i] in "([{":
            depth += 1
        elif s[i] in ")]}":
            depth -= 1
            if depth == 0:
                return i
        i += 1
    raise ValueError("unbalanced")


def to_jinja(e):
    out, i = "", 0
    while i < len(e):
        for fn in ("floor", "cond", "min", "max"):
            if e[i:].startswith(fn + "("):
                j = i + len(fn) + 1
                k = find_close(e, j - 1)
                args = [to_jinja(a.strip()) for a in split_top(e[j:k])]
                if fn == "floor":
                    out += "(%s)|int" % args[0]
                elif fn == "cond":
                    out += "(%s if %s else %s)" % (args[1], args[0], args[2])
                else:
                    out += "[%s] | %s" % (", ".join(args), fn)
                i = k + 1
                break
        else:
            out += e[i]
            i += 1
    return out


def simulate(pu, pv):
    env = {
        "pu": pu,
        "pv": pv,
        "floor": math.floor,
        "min": min,
        "max": max,
        "cond": lambda c, a, b: a if c else b,
    }
    for name, expr in STEPS:
        env[name] = eval(expr, {"__builtins__": {}}, env)
    return [
        int(env["brr"]),
        int(env["bgg"]),
        int(env["bbb"]),
        int(env["cwb"]),
        int(env["wwb"]),
    ]


# Jinja comments injected into the chain before key stages, so the deployed
# blueprint reads like the paper. They fold into the `calc:` block scalar as
# `{# ... #}` — Jinja strips them at parse, they never render, and the folded
# scalar only turns their newlines into spaces. Keep them newline-free.
COMMENTS = {
    "l11": "1. BARYCENTRICS: lambdas of the six white-priority triangles T1..T6 (T1 ww+cw+r, T2 ww+cw+g, T3 ww+cw+b, T4 ww+r+g, T5 cw+b+g, T6 r+g+b), pre-collapsed to affine-chart constants. Input point: pu=x/y, pv=(1-x-y)/y.",
    "l13": "third lambda of each triangle (they sum to 1)",
    "o1": "inside-test: all three lambdas within tolerance => the chromaticity is reachable with this emitter triple",
    "t1ww": "clamp lambdas to [0, inf) for the weighted mix",
    "m1": "per-triangle normalizer: max over the Y-weighted channels, so whichever corner is at full duty caps the triangle (Y weights: sRGB coefs, CW=0.8 lumens/W)",
    "win1": "2. WHITE PRIORITY: first triangle containing the point wins, most-white-first (T1 before ... before T6)",
    "a12": "3. EDGE BLEND: blend the winner with each valid edge-neighbour. Weight = (1 - lambda_opposite/0.15)**2: full blend right at the shared edge, gone within TAU=0.15 of it. Prevents visible seams where triangles meet.",
    "wt1": "total per-triangle weight = winner + its blended neighbours",
    "fb": "out-of-gamut fallback: point inside NO triangle => clamped projection onto T6 (pure RGB) instead",
    "dww": "4. MIX: weighted-average the triangles into linear duty-space per channel, normalized per triangle",
    "ws": "5. HEADROOM: combined white must fit the blend+100 byte budget (white byte maxes at 255*128/255 of full); s12 shrinks the mix until one channel hits full",
    "Ym": "6. FLAT BRIGHTNESS: relative luminance of the mix; the same Y target at every CCT => brightness does not ride the kelvin slider",
    "s3": "scale to Y=0.8 (tunable 'white-point' brightness) without clipping any channel",
    "brr": "7. OUTPUT: gamma 2.8 encode (device applies the same curve, so bytes round-trip to duty)",
    "wmax": "8. WHITE SPLIT: invert WLED's blend+100 pipeline — the device gammas the COMBINED white byte, then splits warm/cold duty LINEARLY over 128. Solved closed-form here so rgbww bytes hit the exact intended duties.",
}


def jinja_block(indent="              "):
    # The whole math chain runs INSIDE ONE template ({% set %} lines) so Jinja
    # values flow natively. HA's script `variables:` step renders each variable
    # to a string and re-parses it; _parse_result() deliberately rejects
    # scientific notation (tiny floats like 1.11e-16 render with exponents),
    # leaving them as strings -> "1 - l11" becomes int - str and dies.
    # One template = one parse (the final list literal) = immune.
    lines = []
    for name, expr in STEPS:
        c = COMMENTS.get(name)
        if c:
            lines.append("%s{# %s #}" % (indent, c))
        lines.append("%s{%% set %s = %s %%}" % (indent, name, to_jinja(expr)))
    return "\n".join(lines)


if __name__ == "__main__":
    open(os.path.join(HERE, "cie5ch-vars.jinja"), "w").write(jinja_block() + "\n")
    pts = []
    for T in [
        1000,
        1500,
        1800,
        2000,
        2250,
        2500,
        2750,
        3000,
        3500,
        4000,
        4500,
        5000,
        5500,
        6000,
        6500,
        8000,
        10000,
        12000,
        15000,
    ]:
        pts.append([("%dK" % T), None, T])
    for lbl, x, y in [
        ("red", 0.64, 0.33),
        ("green", 0.3, 0.6),
        ("blue", 0.15, 0.06),
        ("magenta", 0.5, 0.25),
        ("D65", 0.312, 0.329),
        ("warmpastel", 0.45, 0.38),
        ("coolpastel", 0.28, 0.3),
        ("cyan", 0.2, 0.35),
        ("deepgreen", 0.1, 0.7),
        ("cwxy", 0.32214, 0.33157),
    ]:
        pts.append([lbl, [x, y], None])
    js = """
    const m = require(%s + '/cie5ch.js');
    const E = m.emitters(3000, 6000);
    const pts = %s;
    const out = pts.map(([lbl, xy, T]) => {
      const [x, y] = xy || m.cctToXY(T);
      const { duty } = m.solveXY(x, y, E);
      const b = m.dutyToBytes(m.normalize(duty));
      return [lbl, x / y, (1 - x - y) / y, [b.r, b.g, b.b, b.cw, b.ww]];
    });
    console.log(JSON.stringify(out));
    """ % (json.dumps(REPO), json.dumps(pts))
    res = subprocess.run(
        ["node", "-e", js],
        capture_output=True,
        text=True,
        cwd=REPO,
    )
    if res.returncode:
        print(res.stderr)
        sys.exit(1)
    ok = True
    for lbl, pu, pv, exp in json.loads(res.stdout):
        got = simulate(pu, pv)
        match = got == exp
        ok = ok and match
        print(
            "%-12s sim %-22s node %-22s %s"
            % (lbl, got, exp, "OK" if match else "MISMATCH")
        )
    print("ALL OK" if ok else "FAILURES PRESENT")
