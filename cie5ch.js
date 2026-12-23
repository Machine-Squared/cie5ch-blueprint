#!/usr/bin/env node
// cie5ch.js v2 - CIE xy / CCT -> 5-channel RGBWW mixer for WLED analog 5CH.
//
// Why v2 (all three fixes for Melody's complaints):
//  1. TRIANGLE BLENDING: v1 hard-picked one triangle (3 channels) per color,
//     so crossing a triangle edge swapped channels abruptly. v2 blends the
//     duty vectors of every triangle that contains the target, weighted by how
//     deeply it contains it. Since every valid triangle reproduces the target
//     chromaticity EXACTLY, any convex blend of them does too - so blending is
//     colorimetrically free.
//  2. LUMINANCE NORMALIZATION: v1 normalized max-channel to 255, so perceived
//     brightness tracked whichever channel happened to top out. v2 normalizes
//     relative luminance Y to a constant (Y_T) for every in-gamut color that
//     can reach it -> flat brightness while sliding CCT.
//  3. CORRECT WLED WHITE PATH: the device does NOT gamma the ww/cw bytes
//     separately. BusPwm::show (TYPE_ANALOG_5CH, no cct-IC) applies gamma to
//     the single white byte w, then splits duty LINEARLY in duty space:
//       duty_ww = ((w/255)^GAMMA) * warm/255, duty_cw = ((w/255)^GAMMA) * cold/255
//     where (warm, cold) = split_white(255, cct) with the additive overdrive
//     (blend +100 -> internal 127 -> warm=int((255-cct)*255/128), clamped 255).
//     HA sends (ww, cw) bytes; python-wled combine_white() searches (w, cct)
//     USING THE DEVICE'S OWN BLEND (proven live 2026-12-21: bytes (94,178)
//     arrived as (w=178,cct=187) = the 127-grid split, and the device duty
//     ratio 135/255 confirmed warmOf/coldOf on the 128 divisor).
//     v2 solves for (w, cct) directly and emits the EXACT on-grid (ww, cw)
//     pair, so combine_white round-trips with zero error.
//
//   v3 (2026-12-21): BLEND_PCT 33 -> 100 (Melody set both units to additive).
//     With blend +100 one white always saturates at full gamma(w) (warm for
//     cct<=127, cold for cct>=128) and the other scales -> closed form is a
//     clean 2-branch solve, no middle band. Full 0-100% duty range for both
//     whites; total white duty headroom 2x (vs 1.197x at +33).
//
// Emitters: sRGB R/G/B primaries, WW = blackbody(wwK), CW = blackbody(cwK).
// Mixing is linear in XYZ => barycentrics in affine (u,v) space, u=x/y,
// v=(1-x-y)/y. lambda_i = relative-luminance share; duty_i = lambda_i / Y_i.
//
// Tuning knobs: GAMMA (WLED color gamma), BLEND_PCT (WLED CCT blend),
// Y_WW/Y_CW (relative luminance of white LEDs at full duty; raise the one
// that looks too dim), TAU (edge-blend width in lambda units), Y_T
// (brightness target; = min(Y_WW, Y_CW) keeps whites flat).
//
// Run: node cie5ch.js

const GAMMA = 2.8;
const BLEND_PCT = 100; // WLED "CCT blend" (additive) on both units, set 2026-12-21
const Y_WW = 1.0;     // warm white relative luminance at full duty
const Y_CW = 0.8;     // cold white (lower = CW emitter weaker -> gets more duty)
const TAU = 0.15;     // triangle-blend width (lambda units)
const EPS = 0.005;    // inside-triangle tolerance

const Y_R = 0.2126, Y_G = 0.7152, Y_B = 0.0722;
const Y_T = Math.min(Y_WW, Y_CW); // flat-brightness target for whites

// python-wled _internal_cct_blend, verbatim
function internalBlend(pct) {
  pct = Math.max(-100, Math.min(100, pct));
  return Math.trunc((pct * 127 + (pct >= 0 ? 50 : -50)) / 100);
}
const BLEND = internalBlend(BLEND_PCT); // +33 -> 42

// python-wled split_white warm/cold multipliers for a given cct byte (at w=255)
function warmOf(cct) { return Math.min(255, Math.trunc((255 - cct) * 255 / (255 - BLEND))); }
function coldOf(cct)  { return Math.min(255, Math.trunc(cct * 255 / (255 - BLEND))); }
// split_white(white, cct): ww = white*warm//255, cw = white*cold//255
function splitW(white, cct) { return [Math.trunc(white * warmOf(cct) / 255), Math.trunc(white * coldOf(cct) / 255)]; }

// python-wled combine_white, verbatim brute force (returns [white, cct])
function combineW(warm, cold) {
  if (!warm && !cold) return [0, 127];
  let best = null;
  for (let cct = 0; cct < 256; cct++) {
    const fw = warmOf(cct), fc = coldOf(cct);
    const cands = new Set();
    for (const [t, f] of [[warm, fw], [cold, fc]]) if (f) for (const o of [-1, 0, 1, 2])
      cands.add(Math.min(255, Math.max(0, Math.trunc(t * 255 / f) + o)));
    for (const w of cands) {
      const [gw, gc] = splitW(w, cct);
      const err = Math.abs(gw - warm) + Math.abs(gc - cold);
      if (!best || err < best[0]) best = [err, w, cct];
    }
  }
  return [best[1], best[2]];
}

function emitters(wwK, cwK) {
  const [wx, wy] = cctToXY(wwK), [cx, cy] = cctToXY(cwK);
  return {
    r:  { x: 0.6400, y: 0.3300, Y: Y_R },
    g:  { x: 0.3000, y: 0.6000, Y: Y_G },
    b:  { x: 0.1500, y: 0.0600, Y: Y_B },
    ww: { x: wx, y: wy, Y: Y_WW },
    cw: { x: cx, y: cy, Y: Y_CW },
  };
}

function cctToXY(T) {
  const u = (0.860117757 + 1.54118254e-4 * T + 1.28641212e-7 * T * T) /
            (1 + 8.42420235e-4 * T + 7.08145163e-7 * T * T);
  const v = (0.317398726 + 4.22806245e-5 * T + 4.20481691e-8 * T * T) /
            (1 - 2.89741816e-5 * T + 1.61456053e-7 * T * T);
  const d = 2 * u - 8 * v + 4;
  return [3 * u / d, 2 * v / d];
}

function uv(e) { return { u: e.x / e.y, v: (1 - e.x - e.y) / e.y }; }

function bary(P, A, B, C) {
  const d = (B.v - C.v) * (A.u - C.u) + (C.u - B.u) * (A.v - C.v);
  if (Math.abs(d) < 1e-12) return null;
  const l1 = ((B.v - C.v) * (P.u - C.u) + (C.u - B.u) * (P.v - C.v)) / d;
  const l2 = ((C.v - A.v) * (P.u - A.u) + (A.u - C.u) * (P.v - A.v)) / d;
  return [l1, l2, 1 - l1 - l2];
}

// candidate triangles, white-priority order
const TRIS = [
  ['ww', 'cw', 'r'],
  ['ww', 'cw', 'g'],
  ['ww', 'cw', 'b'],
  ['ww', 'r', 'g'],
  ['cw', 'b', 'g'],
  ['r', 'g', 'b'],
];

// Adjacency: shared edge between triangle pair (i,j) -> which channel's lambda
// of each triangle is the "transition coordinate" (that triangle's vertex
// opposite the shared edge). Blend happens ONLY between the winning triangle
// and its valid edge-neighbours; a global depth blend would let the giant
// r+g+b triangle contaminate every white (it contains almost all whites).
// lambdas are indexed in TRIS channel order.
const ADJ = [
  // [i, j, oppLambdaIdx_i, oppLambdaIdx_j]
  [0, 1, 2, 2], // T1/T2 share (ww,cw) -> opp = r / g
  [0, 2, 2, 2], // T1/T3 share (ww,cw)
  [0, 3, 1, 2], // T1/T4 share (ww,r) -> opp = cw / g
  [1, 2, 2, 2], // T2/T3 share (ww,cw)
  [1, 3, 1, 1], // T2/T4 share (ww,g) -> opp = cw / r
  [1, 4, 0, 1], // T2/T5 share (cw,g) -> opp = ww / b
  [2, 4, 0, 2], // T3/T5 share (cw,b) -> opp = ww / g
  [3, 5, 0, 2], // T4/T6 share (r,g)  -> opp = ww / b
  [4, 5, 0, 0], // T5/T6 share (b,g)  -> opp = cw / r
];

// xy -> blended linear duties {r,g,b,ww,cw} (each 0..~1, whites sum <= 255/213)
function solveXY(x, y, E) {
  const P = { u: x / y, v: (1 - x - y) / y };
  const EU = {};
  for (const k in E) EU[k] = uv(E[k]);
  // pass 1: lambdas, validity, per-triangle max-normalised duty vectors
  const tris = [];
  for (const tri of TRIS) {
    const L = bary(P, ...tri.map(k => EU[k]));
    if (!L) { tris.push(null); continue; }
    const ok = Math.min(...L) >= -EPS;
    const Lh = L.map(l => Math.max(0, l));
    const d = { r: 0, g: 0, b: 0, ww: 0, cw: 0 };
    tri.forEach((k, i) => { d[k] = Lh[i] / E[k].Y; });
    const mx = Math.max(d.r, d.g, d.b, d.ww, d.cw) || 1e-9;
    for (const k in d) d[k] /= mx;                 // per-triangle: max duty = 1
    tris.push({ L, ok, d });
  }
  // pass 2: winner = first valid in white-priority order
  const win = tris.findIndex(t => t && t.ok);
  if (win < 0) {
    // out of gamut: clamped r+g+b barycentrics = approximate edge projection
    if (!tris[5]) return { duty: null, used: 'none' };
    return { duty: tris[5].d, used: 'clamped-projection' };
  }
  const wt = tris.map(t => (t && t.ok) ? 0 : 0);
  wt[win] = 1;
  // pass 3: neighbours of the winner across shared edges, weighted by
  // proximity to that edge: a = clamp(1 - lambda_opp/TAU, 0, 1)^2
  for (const [i, j, oi, oj] of ADJ) {
    if (win === i && tris[j] && tris[j].ok)
      wt[j] += Math.pow(Math.min(1, Math.max(0, 1 - tris[i].L[oi] / TAU)), 2);
    else if (win === j && tris[i] && tris[i].ok)
      wt[i] += Math.pow(Math.min(1, Math.max(0, 1 - tris[j].L[oj] / TAU)), 2);
  }
  let num = { r: 0, g: 0, b: 0, ww: 0, cw: 0 }, den = 0;
  tris.forEach((t, k) => { if (!t || wt[k] === 0) return;
    for (const c in num) num[c] += wt[k] * t.d[c]; den += wt[k]; });
  for (const k in num) num[k] /= den;
  const used = tris.map((t, k) => t && wt[k] > 0 ? TRIS[k].join('+') + (k === win ? '*' : ':' + wt[k].toFixed(2)) : null).filter(Boolean).join(' | ');
  return { duty: num, used };
}

// blended duties -> apply headroom caps + luminance normalization
function normalize(duty) {
  let d = { ...duty };
  const mx = Math.max(d.r, d.g, d.b, d.ww, d.cw);
  if (mx > 1) for (const k in d) d[k] /= mx;
  // white duty caps: sum <= 255/(255-BLEND) (mid-cct overdrive), each <= 1
  const wsum = d.ww + d.cw, wmax = Math.max(d.ww, d.cw);
  const s2 = Math.min(1, (255 / (255 - BLEND)) / (wsum || 1e-9), 1 / (wmax || 1e-9));
  for (const k in d) d[k] *= s2;
  // flat perceived brightness: Y -> Y_T (never brighten past channel ceiling)
  const Y = d.r * Y_R + d.g * Y_G + d.b * Y_B + d.ww * Y_WW + d.cw * Y_CW;
  const s3 = Math.min(Y_T / (Y || 1e-9), 1 / (Math.max(...Object.values(d)) || 1e-9));
  for (const k in d) d[k] *= s3;
  return d;
}

// duties -> HA rgbww bytes (r,g,b,cw,ww) + the (w, cct) the device will use.
// Blend +100 (internal 127, divisor D=255-127=128) closed forms:
//   warm duty >= cold duty: dominant white is warm, saturates at gamma(w);
//     w = 255*Lww^(1/G); cct = 128*Lcw/Lww (0..127, warmOf=255 throughout)
//   cold dominant: mirror image; cct = 255 - 128*Lww/Lcw (128..255, coldOf=255)
// (with blend<100 the dominant white would also saturate at 255 in its
//  branch - the formulas below stay valid for any BLEND via D = 255-BLEND)
function dutyToBytes(d) {
  const rb = v => Math.floor(255 * Math.pow(Math.max(0, v), 1 / GAMMA) + 0.5);
  const D = 255 - BLEND;
  let w, cct;
  if (d.ww + d.cw < 1e-9) { w = 0; cct = 127; }
  else if (d.ww >= d.cw) { cct = Math.min(127, Math.floor(D * d.cw / Math.max(d.ww, 1e-9) + 0.5)); w = rb(d.ww); }
  else { cct = 255 - Math.min(127, Math.floor(D * d.ww / Math.max(d.cw, 1e-9) + 0.5)); w = rb(d.cw); }
  const [ww, cw] = w ? splitW(w, cct) : [0, 0];
  return { r: rb(d.r), g: rb(d.g), b: rb(d.b), cw, ww, w, cct };
}

// full device model: bytes -> duties -> achieved xy (what the room shows)
function achievedXY(bytes, E) {
  const [w, cct] = combineW(bytes.ww, bytes.cw);
  const wd = Math.pow(w / 255, GAMMA);
  const warm = warmOf(cct), cold = coldOf(cct);
  const L = { r: bytes.r / 255, g: bytes.g / 255, b: bytes.b / 255 };
  L.r = Math.pow(L.r, GAMMA); L.g = Math.pow(L.g, GAMMA); L.b = Math.pow(L.b, GAMMA);
  L.ww = wd * warm / 255; L.cw = wd * cold / 255;
  let X = 0, Y = 0, Z = 0;
  for (const k of ['r','g','b','ww','cw']) {
    const e = E[k];
    X += L[k] * e.Y * e.x / e.y; Y += L[k] * e.Y; Z += L[k] * e.Y * (1 - e.x - e.y) / e.y;
  }
  return [X / (X + Y + Z), Y / (X + Y + Z)];
}

function solveCCT(T, E) { return solveXY(...cctToXY(T), E); }

// ---- self-test ----
function selfTest() {
  const E = emitters(3000, 6000);
  console.log(`GAMMA=${GAMMA} blend=${BLEND_PCT}% (internal ${BLEND}) Y_T=${Y_T} TAU=${TAU}`);
  console.log('emitters ww', E.ww.x.toFixed(4), E.ww.y.toFixed(4), '| cw', E.cw.x.toFixed(4), E.cw.y.toFixed(4));
  console.log('\nCCT    rgbww[r,g,b,cw,ww]        w   cct   D     Y     dY    dxy     tri');
  let prevY = null, maxJump = 0;
  for (let T = 1000; T <= 15000; T += T < 3000 ? 250 : 500) {
    const { duty, used } = solveCCT(T, E);
    const d = normalize(duty);
    const b = dutyToBytes(d);
    const ach = achievedXY(b, E);
    const [tx, ty] = cctToXY(T);
    const dxy = Math.hypot(ach[0] - tx, ach[1] - ty);
    const D = b.w ? Math.pow(b.w / 255, GAMMA) * (warmOf(b.cct) + coldOf(b.cct)) / 255 : 0;
    const Y = d.r * Y_R + d.g * Y_G + d.b * Y_B + d.ww * Y_WW + d.cw * Y_CW;
    const dY = prevY === null ? 0 : Math.abs(Y - prevY);
    if (prevY !== null && dY > maxJump) maxJump = dY;
    prevY = Y;
    console.log(`${String(T).padStart(5)}K [${String(b.r).padStart(3)},${String(b.g).padStart(3)},${String(b.b).padStart(3)},${String(b.cw).padStart(3)},${String(b.ww).padStart(3)}] ${String(b.w).padStart(4)} ${String(b.cct).padStart(4)} ${D.toFixed(3)} ${Y.toFixed(3)} ${prevY && dY.toFixed(4)} ${dxy.toFixed(4)}  ${used}`);
  }
  console.log('\nXY targets:');
  for (const [nm, x, y] of [['red', .64, .33], ['green', .3, .6], ['blue', .15, .06], ['magenta', .5, .25], ['D65', .312, .329], ['warm pastel', .45, .38], ['cool pastel', .28, .3], ['cyan', .2, .35], ['deep green', .1, .7]]) {
    const { duty, used } = solveXY(x, y, E);
    if (!duty) { console.log(nm.padEnd(12), 'OUT OF GAMUT'); continue; }
    const b = dutyToBytes(normalize(duty));
    const ach = achievedXY(b, E);
    console.log(nm.padEnd(12), JSON.stringify([b.r, b.g, b.b, b.cw, b.ww]), 'w', b.w, 'cct', b.cct, 'dxy', Math.hypot(ach[0] - x, ach[1] - y).toFixed(4), used);
  }
  console.log('\ncombine_white fidelity (on-grid bytes must round-trip (w,cct) exactly):');
  let worst = 0;
  for (let T = 1000; T <= 15000; T += 100) {
    const b = dutyToBytes(normalize(solveCCT(T, E).duty));
    if (!b.w) continue;
    const [w2, c2] = combineW(b.ww, b.cw);
    worst = Math.max(worst, Math.abs(w2 - b.w), Math.abs(c2 - b.cct));
  }
  console.log('  worst |dw|,|dcct| over CCT sweep:', worst);
  console.log('  max luminance step between adjacent sweep points:', maxJump.toFixed(4));
}

if (require.main === module) selfTest();
module.exports = { emitters, cctToXY, solveXY, solveCCT, normalize, dutyToBytes, achievedXY, combineW, splitW, warmOf, coldOf, GAMMA, BLEND, Y_T, Y_WW, Y_CW, Y_R, Y_G, Y_B, TAU };
