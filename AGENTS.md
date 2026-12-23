# cie5ch-blueprint

Generator-driven Home Assistant template-entity blueprint. The deployable artifact
`cie5ch-blueprint.yaml` (and the legacy `cie5ch-light.yaml`) are **generated — never
hand-edit them.** Edit the generators, then regenerate.

## Pipeline

1. Math changes go in **both** `cie5ch.js` (node source of truth) and the `STEPS`
   spec in `cie5ch/gen-jinja2.py`. `node cie5ch.js` must stay clean.
2. `python3 cie5ch/assemble-blueprint.py` regenerates both YAMLs
   (`assemble-blueprint.py` imports `assemble-yaml.py`, which rebuilds the legacy
   variant on import — both root YAMLs always stay in sync).
3. `python3 cie5ch/extract-tests.py` then `python3 cie5ch/test-live2.py` — the full
   suite (15 forward byte-exact tests + 16 mirror tests) runs against **live HA Jinja**
   via `ha_mcp.py`. Requires network to the HA instance and the token at
   `~/.config/opencode/secrets/home-assistant-token`. If HA is unreachable, node +
   python-sim cross-checks (`python3 cie5ch/gen-jinja2.py`) still catch spec drift.

## Hard rules

- The Jinja math chain stays inside the **single folded `calc:` template** as
  `{% set %}` lines. Never split it into per-variable entries (HA re-parses
  rendered strings and keeps scientific-notation numbers as strings → int−str
  TypeError at gamut edges). Do not "fix" this with `| float`.
- Generator-injected Jinja comments must be `{# ... #}` on their own lines; YAML
  `#` comments may only appear at structural boundaries, never inside block scalars
  (`validate the regenerated YAML with pyyaml + a `!input` constructor before shipping`).
- Device-model constants (blend 100% → divisor 128, gamma 2.8) live in `cie5ch.js`
  and `gen-jinja2.py` STEPS; they must match the physical WLED config
  (CCT additive blending 100%, color gamma 2.8, auto-white None, cctFromRgb off).

## Deploy (live instance)

```
scp cie5ch-blueprint.yaml melody@192.168.0.2:/srv/volumes/smarthome/homeassistant/config/blueprints/template/cie5ch.yaml
# then call service template.reload (ha-mcp or Developer Tools)
```

Blueprint inputs must be referenced at whole-YAML-node positions only
(`target: entity_id: !input target_light`); entity templates see inputs via the
top-level `variables:` bridge ({{ target_light }}); scripts do **not** see entity
variables. `use_blueprint` is only valid at templates.yaml document-item level.

## Environment

- `python3` on this machine: run via `nix-shell -p python3 --run "..."`;
  pyyaml via `nix-shell -p 'python3.withPackages(ps:[ps.pyyaml])'`.
- `ha_mcp.py <tool> '<json>'` speaks HA MCP-over-HTTP (also in the home-assistant-server
  repo); pollers: `cie5ch/ha_state.py`, `cie5ch/ha_full.py`.
- Live lights are user-facing — re-read state before/after any live test; keep test
  brightness low (≤10) and don't restore state unless asked.
