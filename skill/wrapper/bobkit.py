#!/usr/bin/env python3
"""bobkit: a safe, structured Python wrapper around the `bob` CLI (Bob 0.1.x).

Every public function returns a plain dict (JSON-serialisable) and never raises for
Bob-level failures; `ok` says whether it worked and `error` / `error_kind` say why.

Verified against bob 0.1.10 on Linux x86-64. See ../AGENTS.md.

CLI:
  bobkit.py check   script.pipe                      # eval --json, no files
  bobkit.py preview script.pipe -o out/x.png         # 400px / 8spp look
  bobkit.py render  script.pipe -o out/x.png [--size WxH] [--spp N] [--glb out/x.glb] [--scene]
  bobkit.py export  script.pipe --glb a.glb --stl b.stl [--scene]
  bobkit.py bench   script.pipe                      # timing/memory at several spp
  bobkit.py caps                                     # machine + limits as JSON
All output is one JSON object on stdout.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import resource
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from dataclasses import dataclass, field, asdict
from pathlib import Path

# Everything bob may read/write must live under WORKSPACE: $BOBKIT_WORKSPACE, else the current directory.
WORKSPACE = Path(os.environ.get("BOBKIT_WORKSPACE") or Path.cwd()).resolve()
BOB = os.environ.get("BOB_BIN") or shutil.which("bob") or str(Path.home() / ".local/bin/bob")

OUT_EXTS_MODEL = {".glb", ".stl", ".obj"}
OUT_EXTS_IMAGE = {".png", ".gif", ".y4m"}


@dataclass
class Limits:
    """Resource limits applied to every bob child process."""
    timeout_s: float = 300.0        # wall clock; whole process group is killed on expiry
    cpu_s: int | None = None        # RLIMIT_CPU is summed over ALL threads: None = timeout_s * logical CPUs
    mem_mb: int = 6144              # RLIMIT_AS (virtual); bob peaks ~100s of MB at 1080p
    max_file_mb: int = 512          # RLIMIT_FSIZE per written file
    threads: int | None = None      # None = bob default (8 here). Verified: appends render(threads=N), merges with script's render()
    max_script_kb: int = 256
    nice: int = 10                  # be polite to the desktop


# --------------------------------------------------------------------------- safety
# Bob scripts are a pure expression language; the only file-touching features are
# texture=/rough_tex=/bump_tex=/hdri= (read) and the CLI flags (write). So safety means:
#  1. string literals that look like paths must stay inside the workspace (no abs, no ..)
#  2. outputs are written only to paths we validate (inside the workspace)
#  3. size / time / memory limits
_STR = re.compile(r'"((?:[^"\\]|\\.)*)"|\'((?:[^\'\\]|\\.)*)\'')
_PATHY = re.compile(r'(^/|^~|\.\.|^[A-Za-z]:\\|\.(hdr|exr|png|jpe?g|bmp|tga)$)', re.I)


def validate_script(text: str, limits: Limits, allow_dirs: list[Path] | None = None) -> list[str]:
    """Return a list of problems (empty = OK). Static, conservative."""
    probs: list[str] = []
    if len(text.encode()) > limits.max_script_kb * 1024:
        probs.append(f"script larger than {limits.max_script_kb} KiB")
    if "\x00" in text:
        probs.append("NUL byte in script")
    for m in _STR.finditer(text):
        s = m.group(1) if m.group(1) is not None else m.group(2)
        if _PATHY.search(s):
            p = Path(s)
            if p.is_absolute() or s.startswith("~") or ".." in p.parts:
                probs.append(f"path-like string escapes the workspace: {s!r}")
            else:
                roots = allow_dirs or [WORKSPACE]
                if not any(str((r / p).resolve()).startswith(str(r.resolve())) for r in roots):
                    probs.append(f"path outside allowed dirs: {s!r}")
    # huge loop guards: crude, bob has no unbounded loops but range(10**9) comprehensions exist
    for m in re.finditer(r"range\(\s*([0-9eE\+\*\.\s]+)\s*\)", text):
        try:
            if float(eval(m.group(1), {"__builtins__": {}}, {})) > 2_000_000:
                probs.append(f"range({m.group(1).strip()}) is very large")
        except Exception:
            pass
    return probs


def _inside_workspace(p: Path) -> bool:
    try:
        p.resolve().relative_to(WORKSPACE.resolve())
        return True
    except ValueError:
        return False


# --------------------------------------------------------------------------- execution
def _preexec(limits: Limits):
    def fn():
        os.setsid()
        if limits.mem_mb:
            b = limits.mem_mb * 1024 * 1024
            resource.setrlimit(resource.RLIMIT_AS, (b, b))
        cpu = int(limits.cpu_s or limits.timeout_s * (os.cpu_count() or 1) * 1.1)
        resource.setrlimit(resource.RLIMIT_CPU, (cpu, cpu))
        fb = limits.max_file_mb * 1024 * 1024
        resource.setrlimit(resource.RLIMIT_FSIZE, (fb, fb))
        resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
        try:
            os.nice(limits.nice)
        except OSError:
            pass
    return fn


def _run(args: list[str], stdin_text: str | None, cwd: Path, limits: Limits) -> dict:
    """Run bob, return rc/stdout/stderr/wall/cpu/peak_rss_mb/timed_out."""
    t0 = time.perf_counter()
    proc = subprocess.Popen(
        [BOB, *args], stdin=subprocess.PIPE if stdin_text is not None else subprocess.DEVNULL,
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, cwd=str(cwd), text=True,
        preexec_fn=_preexec(limits), env={"PATH": os.environ.get("PATH", ""), "HOME": str(WORKSPACE)},
    )
    timed_out = False
    try:
        out, err = proc.communicate(stdin_text, timeout=limits.timeout_s)
    except subprocess.TimeoutExpired:
        timed_out = True
        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        out, err = proc.communicate()
    wall = time.perf_counter() - t0
    # ru_maxrss of waited-for children: peak RSS of the largest child (bob itself)
    ru = resource.getrusage(resource.RUSAGE_CHILDREN)
    return dict(rc=proc.returncode, stdout=out, stderr=err, wall_s=round(wall, 3),
                cpu_s=round(ru.ru_utime + ru.ru_stime, 3), timed_out=timed_out,
                peak_rss_mb=round(ru.ru_maxrss / 1024, 1))


def _measure_child(args, stdin_text, cwd, limits) -> dict:
    """Like _run but in a fresh Python subprocess so ru_maxrss is per-invocation, not cumulative."""
    payload = json.dumps(dict(limits=asdict(limits), args=args, stdin=stdin_text, cwd=str(cwd)))
    p = subprocess.run([sys.executable, "-I", str(Path(__file__).resolve()), "_child"], input=payload,
                       capture_output=True, text=True, timeout=limits.timeout_s + 30)
    if p.returncode != 0:
        return dict(rc=-1, stdout="", stderr=p.stderr, wall_s=0, cpu_s=0, timed_out=False, peak_rss_mb=0)
    return json.loads(p.stdout)


def _parse_json(stdout: str):
    try:
        return json.loads(stdout)
    except Exception:
        # bob may print logs before the JSON object
        i = stdout.find("{")
        if i >= 0:
            try:
                return json.loads(stdout[i:])
            except Exception:
                return None
    return None


def run_script(script: str | Path, *, outputs: list[str | Path] | None = None, render: str | Path | None = None,
               scene: bool = False, preview: bool = False, spp: int | None = None, size: str | None = None,
               frames: int | None = None, fps: float | None = None, limits: Limits | None = None,
               cwd: str | Path | None = None, is_text: bool | None = None) -> dict:
    """Validate and run a Bob script. `script` is a path or the script text.

    Returns {ok, error, error_kind, parts, warnings, written, timing{wall_s,cpu_s,peak_rss_mb,bob_eval_ms},
             command, stderr}. error_kind in: validation | syntax | timeout | resource | crash | output | none
    """
    limits = limits or Limits()
    cwd = Path(cwd) if cwd else WORKSPACE
    if is_text is None:
        is_text = isinstance(script, str) and ("\n" in script or "=" in script or "(" in script) and not Path(script).exists()
    try:
        text = script if is_text else Path(script).read_text()
    except OSError as e:
        return dict(ok=False, error=f"cannot read script: {e}", error_kind="validation", parts={}, warnings=[],
                    written=[], timing={}, command=None, stderr="")
    if render and scene and outputs:
        # VERIFIED on bob 0.1.10: passing --scene together with --render CHANGES the picture (glass looked washed out,
        # mean abs pixel diff 9.6/255); --out alone does not. So render first, export the scene in a second call (~50 ms).
        r1 = run_script(text, render=render, outputs=None, scene=False, preview=preview, spp=spp, size=size,
                        frames=frames, fps=fps, limits=limits, cwd=cwd, is_text=True)
        if not r1["ok"]:
            return r1
        r2 = run_script(text, outputs=outputs, scene=True, limits=limits, cwd=cwd, is_text=True)
        if not r2["ok"]:
            r2["error"] = "render ok, scene export failed: " + str(r2["error"])
            return r2
        r1["files"].update(r2["files"])
        r1["timing"]["export_wall_s"] = r2["timing"]["wall_s"]
        r1["split_render_export"] = True
        return r1
    res: dict = dict(ok=False, error=None, error_kind="none", parts={}, warnings=[], written=[], timing={},
                     command=None, stderr="")
    probs = validate_script(text, limits)
    out_paths: list[Path] = []
    for o in list(outputs or []) + ([render] if render else []):
        p = Path(o)
        p = p if p.is_absolute() else (cwd / p)
        ext = p.suffix.lower()
        if not _inside_workspace(p):
            probs.append(f"output outside workspace: {p}")
        if ext not in OUT_EXTS_MODEL | OUT_EXTS_IMAGE:
            probs.append(f"unsupported output extension: {ext}")
        out_paths.append(p)
    if probs:
        res.update(error="; ".join(probs), error_kind="validation")
        return res
    for p in out_paths:
        p.parent.mkdir(parents=True, exist_ok=True)

    if limits.threads:                                  # a 2nd render() call merges with the script's own (verified)
        text += f"\nrender(threads={int(limits.threads)})\n"
    args = ["eval", "--json"]
    for o in outputs or []:
        p = Path(o)
        args += ["--out", str(p if p.is_absolute() else cwd / p)]
    if scene:
        args.append("--scene")
    if render:
        p = Path(render)
        args += ["--render", str(p if p.is_absolute() else cwd / p)]
    if preview:
        args.append("--preview")
    if spp:
        args += ["--spp", str(int(spp))]
    if size:
        if not re.fullmatch(r"\d{2,5}x\d{2,5}", size):
            res.update(error=f"bad size {size!r}", error_kind="validation")
            return res
        args += ["--size", size]
    if frames:
        args += ["--frames", str(int(frames))]
    if fps:
        args += ["--fps", str(int(fps)) if float(fps).is_integer() else str(float(fps))]   # bob rejects "24.0"
    args.append("-")                                  # script on stdin: no temp file, no cwd lookups
    res["command"] = [BOB, *args]
    r = _measure_child(args, text, cwd, limits)
    res["stderr"] = r["stderr"].strip()[-2000:]
    res["timing"] = dict(wall_s=r["wall_s"], cpu_s=r["cpu_s"], peak_rss_mb=r["peak_rss_mb"])
    if r["timed_out"]:
        res.update(error=f"timeout after {limits.timeout_s}s", error_kind="timeout")
        return res
    j = _parse_json(r["stdout"])
    if j is None:
        kind = "resource" if r["rc"] in (-9, -24, -11, 137) else "crash"
        res.update(error=f"no JSON from bob (rc={r['rc']}): {r['stderr'].strip()[:500] or r['stdout'][:500]}", error_kind=kind)
        return res
    res["raw"] = j
    if not j.get("ok", False):
        res.update(error=j.get("error", "unknown bob error"), error_kind="syntax")
        return res
    res["parts"] = j.get("parts", {})
    res["warnings"] = j.get("warnings", [])
    res["log"] = j.get("log", [])
    res["written"] = j.get("written", [])
    res["timing"]["bob_eval_ms"] = j.get("elapsed_ms")
    if "render" in j:
        res["render"] = j["render"]
    expected: list[Path] = []
    for p in out_paths:
        if p.suffix.lower() == ".png" and (frames or 1) > 1:       # numbered frames f.png -> f_0000.png ...
            expected += [p.with_name(f"{p.stem}_{k:04d}.png") for k in range(int(frames))]
        else:
            expected.append(p)
    missing = [str(p) for p in expected if not p.exists()]
    if missing:
        res.update(error=f"bob did not write: {missing[:3]}", error_kind="output")
        return res
    res["files"] = {str(p.relative_to(WORKSPACE)): p.stat().st_size for p in expected[:50]}
    res["ok"] = True
    res["quality"] = quality(res)
    return res


def quality(res: dict, tol_components: dict | None = None) -> dict:
    """Summarise geometric health: non-watertight parts, multi-piece parts, warnings."""
    bad_wt = [n for n, p in res["parts"].items() if p.get("watertight") is False]
    multi = {n: p["components"] for n, p in res["parts"].items() if p.get("components", 1) != 1}
    return dict(parts=len(res["parts"]), non_watertight=bad_wt, multi_piece=multi,
                warnings=len(res["warnings"]), clean=not bad_wt and not res["warnings"])


# convenience wrappers ---------------------------------------------------------
def check(script, **kw) -> dict:
    return run_script(script, **kw)


def preview(script, out, **kw) -> dict:
    return run_script(script, render=out, preview=True, **kw)


def render(script, out, size=None, spp=None, glb=None, scene=False, **kw) -> dict:
    return run_script(script, render=out, size=size, spp=spp, outputs=[glb] if glb else None, scene=scene, **kw)


def export(script, scene=False, **paths) -> dict:
    outs = [v for v in paths.values() if v]
    return run_script(script, outputs=outs, scene=scene)


def inspect_mesh(path: str | Path, limits: Limits | None = None) -> dict:
    limits = limits or Limits()
    p = Path(path)
    p = p if p.is_absolute() else WORKSPACE / p
    if not _inside_workspace(p) or p.suffix.lower() not in {".stl", ".obj"}:
        return dict(ok=False, error="inspect needs an .stl/.obj inside the workspace", error_kind="validation")
    r = _measure_child(["inspect", str(p)], None, WORKSPACE, limits)
    return dict(ok=r["rc"] == 0, output=r["stdout"].strip(), stderr=r["stderr"].strip(), timing=dict(wall_s=r["wall_s"]))


def bench(script, spps=(4, 8, 16, 32), size="640x480", limits: Limits | None = None, tmp=None) -> dict:
    """Time the same render at several sample counts. Writes into out/_bench/."""
    rows = []
    for s in spps:
        o = WORKSPACE / "out" / "_bench" / f"b_{s}.png"
        r = run_script(script, render=o, spp=s, size=size, limits=limits)
        rows.append(dict(spp=s, ok=r["ok"], wall_s=r["timing"].get("wall_s"), cpu_s=r["timing"].get("cpu_s"),
                         peak_rss_mb=r["timing"].get("peak_rss_mb"), error=r["error"]))
    return dict(ok=all(x["ok"] for x in rows), size=size, rows=rows)


def caps() -> dict:
    cpu = next((l.split(":", 1)[1].strip() for l in open("/proc/cpuinfo") if l.startswith("model name")), "?")
    mem = int(next(l.split()[1] for l in open("/proc/meminfo") if l.startswith("MemTotal"))) // 1024
    v = subprocess.run([BOB, "version"], capture_output=True, text=True).stdout.strip()
    return dict(bob=BOB, version=v, cpu=cpu, logical_cpus=os.cpu_count(), ram_mb=mem, workspace=str(WORKSPACE),
                limits=asdict(Limits()))


# --------------------------------------------------------------------------- CLI
def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("check", "preview", "render", "export", "bench"):
        sp = sub.add_parser(name)
        sp.add_argument("script")
        sp.add_argument("-o", "--out")
        sp.add_argument("--size")
        sp.add_argument("--spp", type=int)
        sp.add_argument("--glb")
        sp.add_argument("--stl")
        sp.add_argument("--obj")
        sp.add_argument("--scene", action="store_true")
        sp.add_argument("--frames", type=int)
        sp.add_argument("--fps", type=float)
        sp.add_argument("--timeout", type=float, default=300)
        sp.add_argument("--mem-mb", type=int, default=6144)
    sub.add_parser("caps")
    sub.add_parser("_child")            # internal: runs bob in a fresh process to get per-run peak RSS
    a = ap.parse_args(argv)
    if a.cmd == "_child":
        d = json.load(sys.stdin)
        print(json.dumps(_run(d["args"], d["stdin"], Path(d["cwd"]), Limits(**d["limits"]))))
        return 0
    if a.cmd == "caps":
        print(json.dumps(caps(), indent=2))
        return 0
    L = Limits(timeout_s=a.timeout, mem_mb=a.mem_mb)
    outs = [x for x in (a.glb, a.stl, a.obj) if x]
    if a.cmd == "check":
        r = run_script(a.script, limits=L)
    elif a.cmd == "preview":
        r = run_script(a.script, render=a.out, preview=True, outputs=outs or None, scene=a.scene, limits=L)
    elif a.cmd == "render":
        r = run_script(a.script, render=a.out, size=a.size, spp=a.spp, outputs=outs or None, scene=a.scene,
                       frames=a.frames, fps=a.fps, limits=L)
    elif a.cmd == "export":
        r = run_script(a.script, outputs=outs, scene=a.scene, limits=L)
    else:
        r = bench(a.script, size=a.size or "640x480", limits=L)
    r.pop("raw", None)
    print(json.dumps(r, indent=2))
    return 0 if r.get("ok") else 1


if __name__ == "__main__":
    sys.exit(main())
