# bob-3d-skill

A [Claude Code](https://claude.com/claude-code) skill for driving [Bob](https://github.com/bndrwe/bob),
a headless 3D modeller and CPU path tracer, from scripts. It adds what the upstream skill does not cover:
a safe Python wrapper, verified pitfalls, and render settings measured on a CPU-only laptop.

![five experiments](overview.png)

*Perfume bottle, low-poly city, isometric room, gearbox, animated sculpture — all made with the scripts in `skill/examples/`.*

## Install
You need Bob (`bob version` works) and Python 3.9+. ffmpeg is optional (to encode animations).
From GitHub (works now):
```sh
npx skills add RaviKiran752/bob-3d-skill
```
From npm (once published):
```sh
npx @ravikiran752/bob-3d-skill install        # -> ~/.claude/skills/bob-3d
npx @ravikiran752/bob-3d-skill install --project   # -> ./.claude/skills/bob-3d
npx @ravikiran752/bob-3d-skill doctor         # checks bob / python3 / ffmpeg
```
Restart Claude Code, then ask for a 3D model, render or GLB export. The installer only replaces a directory it created
itself, and there is no postinstall hook: nothing is written until you run `install`.

## What is inside
- `SKILL.md` — workflow, the traps below, settings table.
- `wrapper/bobkit.py` — validates a script, runs `bob eval --json` with timeout and rlimits, returns structured JSON
  (`check`, `preview`, `render`, `export`, `bench`, `caps`). Outputs are confined to `$BOBKIT_WORKSPACE` (default: cwd).
- `examples/` — five complete scenes (glass perfume bottle, procedural city, isometric room, parametric gearbox, animation).
- `reference/field-notes.md` — measurements and lessons in full.

## Things this skill knows that cost real time to find (bob 0.1.10)
- `--scene` combined with `--render` **changes the rendered image**; render and export in separate calls.
- `z0=` and `at=` z are *added*; a clean `bob eval` does not catch wrong placement, so check bounding boxes and look at the render.
- `gear()` takes `pressure_angle` as its 4th positional argument; bores must be named.
- On 4 cores / 8 threads: 8 threads is only ~9 % faster than 4; parallel jobs add no throughput.

## Limits
Measurements are from one machine (i5-1135G7, no GPU) and one Bob version; treat them as a starting point.
The wrapper is resource hygiene, **not a hardened sandbox**. Untested here: HDRI/photo textures, `loft`, `deform`,
`terrain`, Blender import.

## Develop
```sh
npm test                                   # installer tests
BOBKIT_WORKSPACE=$(mktemp -d) python3 skill/wrapper/test_bobkit.py   # wrapper tests (needs bob)
```
MIT licensed. Not affiliated with Bob or Anthropic. See THIRD_PARTY.md.
