---
name: bob-3d
description: Drive Bob (the headless 3D modeller + CPU path tracer, github.com/bndrwe/bob) safely and efficiently on CPU-only machines. Use for rendering product shots, scenes, mechanical parts, GLB/STL exports and animations from `.pipe` scripts, with timeouts, resource limits, structured JSON results and measured render-setting advice. Complements the upstream `bob` skill (language reference); this one adds the wrapper, hardware tuning and verified pitfalls.
---

# Bob on CPU: wrapper + verified field notes

Prerequisites: `bob` on PATH (`bob version`), Python 3.9+. Optional: `ffmpeg` (encode animation frames), Pillow+numpy (one wrapper test).
Language reference is `bob spec` (and `bob spec materials|scene|anim|sculta|cli`); do not invent syntax that is not there.

## Run everything through the wrapper
`<skill dir>/wrapper/bobkit.py` validates a script, runs `bob` with a timeout and rlimits, and prints one JSON object.
Outputs are confined to `$BOBKIT_WORKSPACE` (default: current directory). Set it to your project folder.
```sh
B=<skill dir>/wrapper/bobkit.py
python3 $B check   scene.pipe                                   # ms: watertight / pieces / warnings / bboxes, no render
python3 $B preview scene.pipe -o out/p.png                      # 400 px, 8 spp, ~1 s (verified faithful: same look as final)
python3 $B render  scene.pipe -o out/x.png --glb out/x.glb --scene
python3 $B render  scene.pipe -o out/f/f.png --frames 96 --fps 24 --timeout 900   # numbered PNGs f_0000.png...
ffmpeg -framerate 24 -i out/f/f_%04d.png -c:v libx264 -pix_fmt yuv420p out/x.mp4
python3 $B caps ; python3 $B bench scene.pipe                   # machine + timing at several spp
```
Python: `import bobkit; r = bobkit.run_script(path_or_text, render=..., outputs=[...], scene=True, limits=bobkit.Limits(timeout_s=300, threads=4))`.
Result: `ok, error, error_kind(validation|syntax|timeout|resource|crash|output), parts{name:{watertight,volume,bbox_min,bbox_max,components?,genus?}}, warnings, log, files, timing{wall_s,cpu_s,peak_rss_mb}, quality`.
It never raises for Bob errors. Loop: read `error` (line/col) -> fix -> `check` again.

## Workflow
1. `check` until every part is watertight, piece counts are what you meant, and warnings are understood.
2. **Print/inspect bboxes of anything that must sit on or align with something else.** A clean `check` does not catch wrong placement.
3. `preview`, then **look at the image** (crop to details). Thumbnails hide placement bugs.
4. Final render + exports. For animation render PNG frames first, then encode.

## Traps (all verified, bob 0.1.10)
- **`--scene` together with `--render` changes the picture** (glass washed out). The wrapper renders and exports in separate bob calls; do the same if you call raw `bob`.
- `shape(z0=a, at=(x,y,z))` adds `a` and `z`: give a height in only one of them (`box(..., at=(0,0,0.74), z0=0.74)` floats at 1.48).
- `gear(teeth, module=, h=, bore=)`: 4th positional arg is `pressure_angle`; use names. Gears and most shapes are centred on z=0.
- No chained comparisons (`a < x <= b`); use `and`. Quote `axis="y"` if a variable `y` exists.
- `rot(90,0,0)` sends +z to -y. `--fps` must be an int (`24`, not `24.0`). Multi-frame `.png` output is `name_0000.png`.
- Emissive surfaces: dark albedo + `emissive=` / `emission=`. Small-scene lights are single-digit watts at 0.3-0.4 m.
- A list of shapes assigned to one name is one part with many components (expected).
- STL/OBJ write only the last part unless `--scene`; units are metres (`units("mm")` for printing).

## Render settings that fit a 4-core / 8-thread laptop (measured; scale to yours)
Time is linear in pixels x spp; ~0.25-0.7 s per Mpix per spp at 8 threads depending on scene (glass + bounces=10 is the worst case).
Threads: 4 threads ~ 8 threads (+9 % wall for 8, +60 % CPU time); parallel jobs give no extra throughput.
Look-dev 360-640 px @ 8-24 spp (1-3 s). Stills 1000-1300 px @ 48-64 spp (13-47 s). Animation 640x360 @ 24 spp ~3 s/frame.
Peak RSS ~ 30 MB + 170 MB per Mpix. Denoiser is simple; at <=8 spp glass is noisy.

## Safety notes
Static checks reject path-like strings escaping the workspace, outputs outside it, oversize scripts. Child gets a new process group (killed on timeout),
RLIMIT_AS/FSIZE/CPU (CPU is summed over threads; default scales with timeout x cores), no core dumps, nice 10, scrubbed env. This is hygiene, **not a hardened sandbox**:
run untrusted scripts in a container.

More detail, hardware tables and lessons: `reference/field-notes.md`. Worked scenes (perfume, city, isometric room, gearbox, animation): `examples/`.
