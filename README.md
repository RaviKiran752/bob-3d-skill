# bob-3d-skill

**Let Claude Code model, check and render 3D scenes on a laptop CPU. No GPU, no Blender.**

[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
[![Claude Code skill](https://img.shields.io/badge/Claude%20Code-skill-d97757.svg)](https://claude.com/claude-code)
[![Tested on bob 0.1.10](https://img.shields.io/badge/tested%20on-bob%200.1.10-555.svg)](https://github.com/bndrwe/bob)
[![CPU only](https://img.shields.io/badge/GPU-not%20needed-2ea44f.svg)](#render-settings-measured-on-a-cpu-only-laptop)

A [Claude Code](https://claude.com/claude-code) skill for [Bob](https://github.com/bndrwe/bob), a headless 3D modeller and
CPU path tracer that agents drive from scripts. It adds what the upstream skill does not cover: a safe Python wrapper,
pitfalls verified the hard way, and render settings measured on a CPU-only laptop.

![Perfume bottle, low-poly city, isometric room, gearbox and animated sculpture](overview.png)

*Perfume bottle, low-poly city, isometric room, gearbox, animated sculpture: all made with the scripts in `skill/examples/`.*

## Overview video

[![Watch the 1:10 bob-3d-skill walkthrough](demo-poster.jpg)](demo.mp4)

*1:10 narrated walkthrough covering the `bobkit.py` workflow, verified Bob 0.1.10 traps (`z0 + at` double height, `--scene` + `--render` glass washout, `gear()` args), CPU benchmarks, all five example scenes, and install. ([Open `demo.mp4` directly](demo.mp4))*

## Quick start

You need Bob (`bob version` works) and Python 3.9+. ffmpeg is optional (to encode animations).

```sh
npx skills add RaviKiran752/bob-3d-skill
```

Restart Claude Code, then ask for a 3D model, a render or a GLB export.

## Things to ask Claude

- "Render a glass perfume bottle product shot and export a GLB."
- "Make a low-poly city at dusk and render it at 1200 px."
- "Model a two-stage gearbox, check every part is watertight, and export STL in mm."
- "Animate a glowing sculpture for 4 seconds and encode it as MP4."

## Why this exists

Bob is great, but a few things cost real time to find. This skill makes Claude avoid them (bob 0.1.10):

- `--scene` combined with `--render` **changes the rendered image**; render and export in separate calls.
- `z0=` and `at=` z are *added*; a clean `bob eval` does not catch wrong placement, so check bounding boxes and look at the render.
- `gear()` takes `pressure_angle` as its 4th positional argument; bores must be named.
- On 4 cores / 8 threads: 8 threads is only ~9 % faster than 4; parallel jobs add no throughput.

## What is inside

- `SKILL.md`: workflow, the traps above, settings table.
- `wrapper/bobkit.py`: validates a script, runs `bob eval --json` with timeout and rlimits, returns structured JSON
  (`check`, `preview`, `render`, `export`, `bench`, `caps`). Outputs are confined to `$BOBKIT_WORKSPACE` (default: cwd).
- `examples/`: five complete scenes (glass perfume bottle, procedural city, isometric room, parametric gearbox, animation).
- `reference/field-notes.md`: measurements and lessons in full.

## Render settings measured on a CPU-only laptop

On an i5-1135G7 (4 cores / 8 threads, no GPU): look-dev at 360-640 px takes 1-3 s, stills at 1000-1300 px take 13-47 s,
and 640x360 animation frames take about 3 s each. Full tables are in `skill/reference/field-notes.md`.

## Limits

Measurements are from one machine (i5-1135G7, no GPU) and one Bob version; treat them as a starting point.
The wrapper is resource hygiene, **not a hardened sandbox**. Untested here: HDRI/photo textures, `loft`, `deform`,
`terrain`, Blender import.

## Develop

```sh
npm test                                   # installer tests
BOBKIT_WORKSPACE=$(mktemp -d) python3 skill/wrapper/test_bobkit.py   # wrapper tests (needs bob)
```

The repo also ships a small installer CLI (`bin/cli.js`: `install`, `uninstall`, `doctor`). It is not on npm yet.

MIT licensed. Not affiliated with Bob or Anthropic. See THIRD_PARTY.md.
