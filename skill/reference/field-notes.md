<!-- Full field notes behind SKILL.md. Written against bob 0.1.10 on an i5-1135G7 (4C/8T), no GPU. Paths like scripts/ and wrapper/ refer to the original dev workspace; in the installed skill the wrapper is at `<skill dir>/wrapper/bobkit.py` and examples at `<skill dir>/examples/`. -->
# AGENTS.md — driving Bob (3D modeller + CPU path tracer) on this machine

Everything here was run on **bob 0.1.10**, Arch Linux, **i5-1135G7 (4 cores / 8 threads, AVX-512), 15 GB RAM,
no usable GPU**. "Verified" = I ran it in this workspace. "Assumption" = not tested. Source of truth for the
language is `bob spec` (+ `bob spec materials|scene|anim|sculta|cli`, dumped to `docs/spec_*.txt`);
upstream README and examples are in `docs/upstream/`.

## Layout
```
AGENTS.md              this file
scripts/0N_*.pipe      the five experiments (reusable, commented)
wrapper/bobkit.py      Python wrapper: validate -> run with limits -> structured JSON  (use this, not raw `bob`)
wrapper/test_bobkit.py 21 self-tests (`python3 wrapper/test_bobkit.py`)
wrapper/bench_hw.py    hardware sweep; results in out/_bench/hw_results.json
docs/RESULTS.md        per-experiment timings and image-quality notes
out/                   PNG / GLB / STL / MP4 / GIF outputs (all generated files live under this workspace)
```

## The loop that works (use the wrapper)
```sh
python3 wrapper/bobkit.py check   scripts/x.pipe                       # ms: geometry checks + warnings, no render
python3 wrapper/bobkit.py render  scripts/x.pipe -o out/x_fast.png --size 360x440 --spp 24   # ~2 s "faithful look"
python3 wrapper/bobkit.py render  scripts/x.pipe -o out/x.png --glb out/x.glb --scene        # final + model
python3 wrapper/bobkit.py render  scripts/x.pipe -o out/frames/f.png --frames 96 --fps 24 --timeout 900   # animation
ffmpeg -framerate 24 -i out/frames/f_%04d.png -c:v libx264 -pix_fmt yuv420p out/x.mp4
```
In Python: `import bobkit; r = bobkit.run_script(path_or_text, render=..., outputs=[...], scene=True, limits=bobkit.Limits(...))`.
Result keys: `ok, error, error_kind(validation|syntax|timeout|resource|crash|output|none), parts{name:{faces,watertight,volume,bbox_min,bbox_max,components?,genus?}}, warnings[], log[], files{}, timing{wall_s,cpu_s,peak_rss_mb}, quality{non_watertight[],multi_piece{},warnings,clean}`.
Never raises for Bob-level errors. Fix loop for an agent: read `error` (it has line/col) -> edit -> rerun `check`.

**Preview rule (verified):** `--preview` (400 px wide, 8 spp) is trustworthy: pixel-identical to an explicit
`--size 400x488 --spp 8` render and within noise (mean 2/255) of a 64-spp render of the same size. Spp and resolution do **not**
change the look; they only change noise. Use `check` for geometry, `--preview` for look-dev, then the final.

**TRAP (verified, cost me an hour): `--scene` changes the picture.** `bob eval --render x.png --out x.glb --scene` renders glass
visibly differently (washed-out liquid, a mirrored floor/wall seam on the glass) than `--render x.png` alone (mean pixel diff 9.6/255 on
the perfume bottle; `--out x.glb` *without* `--scene`, and `--out x.stl`, change nothing). Cause unknown (not investigated further).
`bobkit` therefore always runs render and scene-export as **two separate bob calls** (the export takes ~50 ms) and
`test_bobkit.py` has a regression test for it. If you call raw `bob`, do the same.

## Wrapper safety model (all verified by `test_bobkit.py`)
- Script is sent on **stdin** (`bob eval --json ... -`); never through a shell; `$(...)`/backticks in scripts are inert.
- Static validation before running: size cap (256 KiB), NUL bytes, any string literal that looks like a path
  (`/abs`, `~`, `..`, `.hdr/.png/...`) must stay inside the workspace, huge `range()` guard.
- Outputs only inside the workspace, only `.glb .stl .obj .png .gif .y4m`.
- Child process: new session (process group killed on timeout), `RLIMIT_AS` 6 GiB, `RLIMIT_FSIZE` 512 MiB,
  no core dumps, `nice 10`, scrubbed env (`HOME`=workspace). **`RLIMIT_CPU` counts CPU seconds across all threads**:
  default is `timeout * ncpu * 1.1` (an earlier fixed 1800 s limit killed a 96-frame animation at frame 79).
- `Limits(threads=N)` appends `render(threads=N)`; a second `render()` call merges with the script's (verified).
- Not a real sandbox: Bob's language has no file/network primitives besides the texture/hdri readers the validator constrains, but I did not
  audit the binary or test for network use. For hostile scripts run the wrapper in a container/namespace.

## Hardware-specific recommendations (measured: `out/_bench/hw_results.json`)
Reference scene: perfume bottle (glass + metal), bounces=10.

| Question | Result |
|---|---|
| Threads (360x440, 16 spp) | 1→6.9 s, 2→3.9 s, 4→2.2 s, **8→2.0 s**. Only 4 physical cores: 8 threads use 13.4 CPU-s vs 8.4 CPU-s for 4 threads, for ~9 % less wall time |
| Time vs spp | linear in spp and pixels. Cost per Mpix per spp at 8 threads **depends on the scene**: room 0.25, city 0.33, gearbox 0.57, animation 0.58, glass perfume (bounces=10) 0.7 s. Plan with the glass number, expect better |
| Noise vs spp (RMSE vs own 512-spp render, denoiser on) | 2:.043 4:.040 8:.037 16:.031 32:.025 64:.019 128:.014 — diminishing; the denoiser makes 8-16 spp usable |
| Resolution | time ∝ pixels (11.4 s/Mpix at 16 spp); peak RSS ≈ 170 MB/Mpix, ~30 MB floor. 4K would be < 2.5 GB |
| Concurrency (8 jobs) | 1×8 thr 29.4 jobs/min, 2×4 30.0, 4×2 30.4, 8×1 30.4 → **no throughput gain**; CPU-bound. Run 1-2 jobs at a time |
| GPU | **None used.** Iris Xe is present but upstream only lists experimental CUDA/OptiX (Windows) and Metal builds; `nvidia-smi` fails (no driver) |

Practical settings: layout/geometry = `check` only (ms). Look-dev = 360-640 px, 8-24 spp (1-3 s).
Stills = 1000-1300 px, 48-64 spp (13-40 s). Animation = 640x360, 24 spp ≈ 3 s/frame (96 frames = 5 min).
Use `Limits(threads=4)` when you want to keep the desktop responsive; use default (8) for speed.
Memory is never the constraint here; wall time is.

## Verified language facts (and traps)
Units metres, Z up, degrees. `name = shape | op | op`; a line starting with `|` continues. Parts whose name starts
with `_` are helpers (not exported). Defaults: studio rig, framing camera, ground under the lowest part.
- **No chained comparisons**: `30 < x <= 60` → error. `x > 30 and x <= 60` works.
- `gear(teeth, module=, h=, pressure_angle=, bore=)`: the **4th positional arg is pressure_angle** (error "must be from 5 to 45").
  Use `gear(20, module=0.002, h=0.01, bore=0.004)`. The gear is **centred** on z=0 (bbox -h/2..h/2, verified), like other shapes. Mesh check: `clearance(g1,g2)` printed +0.09 mm with
  centre distance `module*(z1+z2)/2` and the second gear rotated `180/z2` deg (z2 even).
- `cyl(..., axis="y")`: if a variable named `y` exists the bare word is read as a number → **quote the axis**.
- `rot(90,0,0)` maps +z → −y. Check bboxes after rotating; I put gears inside a plate by forgetting this.
- `shape(z0=a, at=(x,y,z))`: bottom at `a`, then `at` is **added** — so `box(..., at=(0,0,0.74), z0=0.74)` floats at 1.48. Pass the height in ONE of them. I made this mistake 4 times.
- `thread(...)` runs z=0 upward; `rot(180,0,0)` to point it down. `polygon(n,r,h)`, `pipe(ro,ri,h)`, `torus(R,r,segs=,rings=)`.
- `text3d("GAME", size=, depth=)` works (45 letter pieces, each watertight). Flat on z=0: `rot(90,0,0)` to stand it up.
- `render(frames=N, fps=F)` re-runs the whole script per frame with `t, frame, frames, fps`. `lerp`, `ease` exist. `f.png` + frames → `f_0000.png ...`.
  CLI `--fps 24.0` is rejected: pass `24`.
- `print(...)` and `clearance(a,b)` / `volume` / `bbox` write to the JSON `log`.
- Shader names are bare identifiers: `mat(shader=gradient, color=, color2=)`, `stripes`, `checker`; `mat("windows", lit=0.55)` for lit towers.
- **Emissive geometry**: give it a *dark* albedo (`color=(0.02,0.02,0.02)`) plus `emissive=`/`emission=`; a light albedo gets lit by the scene's lights and blows out.
- Glass: `mat("glass", color=tint, ior=1.5)` works for both vessel and liquid; keep ≥0.3 mm gap between liquid and cavity
  (Bob warns "almost touch" — that warning is intentional there). Glass looked black/murky against a black set and rich against a lit backdrop (observed on one scene, not a general rule).
- Light power: area light 0.3-0.4 m from a 10 cm object needs **~1-7 W**, not 40 (40 W blew the gearbox out). City-scale: sun power 0.7, bloom 0.25 OK.
- `smooth(0)` at top = flat shading (low-poly look); `smooth(30-35)` for round things.
- Ortho camera: `camera(at, look, fov=24, ortho=true)` gave a clean isometric room (fov acts as the view size).
- Lists of shapes in one `name = [ ... ]` become **one part with many components** (`components` > 1 in JSON). That is expected, not an error.
- Exports: `--out x.glb --scene` (all parts + lights + camera), STL/OBJ write only the **last part** unless `--scene`. STL units are metres (use `units("mm")` for printing).

## Experiments (all in `scripts/`, outputs in `out/`)
| # | Script | What it demonstrates | Final render | Peak RSS |
|---|---|---|---|---|
| 1 | `01_perfume.pipe` | glass flask + liquid + gold collar/cap, softboxes, glossy floor | 900x1100 @64 spp, 47 s | 177 MB |
| 2 | `02_city.pipe` | procedural low-poly city, `windows` shader, neon, expressway, dusk sky | 1280x720 @48, 15 s | 169 MB |
| 3 | `03_gameroom.pipe` | isometric cutaway room, emissive screens, neon `text3d`, ortho camera | 1200x900 @48, 13 s | 195 MB |
| 4 | `04_gearbox.pipe` | parametric spur-gear train, bolts with threads, cutaway plates, GLB+STL | 1100x800 @64, 32 s | 176 MB |
| 5 | `05_cinematic.pipe` | animated kinetic sculpture, eased orbit+dolly camera, fog, bloom | 96 frames 640x360 @24, 306 s | 65 MB |

Honest quality notes: all four stills have every part watertight. #1 shows the bottle well; the plaque and liquid are flat-ish
(no label art, no caustics: Bob is a path tracer without photon mapping). #3 and #4 initially shipped with **placement bugs that
no automated check flagged** (desk floating 0.74 m too high, gears 1 cm below their shafts); I found them only by reading the
renders and then bboxes. See lessons 2-3. #5's object motion loops but the camera move is one-shot. #5 GLB = frame 0 only
(`--out` exports frame 0 for animations, per `bob spec anim`).

## Limitations / assumptions not tested
- No GPU path; no OIDN (README: denoiser is "simple"). Noise at ≤8 spp is visible on glass.
- I did not test `hdri=`/`texture=` (no HDRI files in the workspace), `sculta`-only ops like `nurbs`/`unwrap` (README says unsupported),
  `deform`, `loft`, `sheet`, `terrain`, Blender import (`tools/blender/bob_import.py` is upstream, not run here).
- `--y4m` output and Bob's own `.gif` writer were not used; I used PNG frames + ffmpeg (system ffmpeg, not a Bob feature).
- The MCP server (`mcp__bob__*`) exists in this Claude Code setup; I used the CLI through the wrapper for limits and timing.
  Its `render` tool takes script **text**, not a path.

## Lessons learned
1. `eval --json` catches syntax errors, non-watertight parts and "almost touch" gaps — **not wrong placement**. Every placement bug I
   shipped (desk at 1.48 m via double `z0`+`at`; gears 10 mm off their shafts; console floating above its stand) passed `check` clean
   with zero warnings. Defence: print/inspect `bbox_min/max` of anything that must rest on or align with something, and *look at the
   render at full size or cropped* — thumbnails hid all of it.
2. Position rule: give a height via `z0=` **or** `at=` z, never both (see above). `gear()`/`cyl()`/`box()` are centred unless `z0=` is given.
3. Don't draw conclusions from a single odd render: I wrote a wrong "previews mislead on glass" rule from a confounded comparison; changing one
   variable at a time (spp, then size, then export flags) found the real cause (`--scene`).
4. Check scale before lighting: Bob's lights are in watts at real distances; small scenes need single-digit watts. Emissive things need dark albedo.
5. Put resource limits on CPU **seconds across threads**, not wall time only (the first 96-frame animation died at frame 79 on a fixed 1800 s cap).
6. Render to numbered PNGs, then encode: a crash at frame 79 keeps frames.
7. More threads than physical cores buys ~9 %; more concurrent jobs buys nothing. Don't over-engineer parallelism.
