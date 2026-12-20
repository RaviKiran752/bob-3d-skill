#!/usr/bin/env python3
"""Self-tests for bobkit. Run from any scratch dir: python3 <skill>/wrapper/test_bobkit.py  (exit code 0 = all pass)."""
import json, sys, tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import bobkit as bk

OK = 'cube = box(1,1,1) | mat("steel")\n'
T = Path(bk.WORKSPACE / "out" / "_test")
fails = []


def t(name, cond, info=""):
    print(("PASS " if cond else "FAIL ") + name + ("" if cond else f"  -> {info}"))
    if not cond:
        fails.append(name)


# 1. valid script
r = bk.run_script(OK, is_text=True)
t("valid script ok", r["ok"] and r["parts"]["cube"]["watertight"], r)
t("structured timing", {"wall_s", "cpu_s", "peak_rss_mb"} <= set(r["timing"]))

# 2. syntax error -> structured, not raised
r = bk.run_script('x = box(1,1,\n', is_text=True)
t("syntax error reported", (not r["ok"]) and r["error_kind"] == "syntax" and "line" in r["error"], r)

# 3. unknown function -> structured error
r = bk.run_script('x = frobnicate(1)\n', is_text=True)
t("unknown function reported", (not r["ok"]) and r["error_kind"] == "syntax", r)

# 4. non-watertight / warnings surface in quality
r = bk.run_script('a = box(1,1,1)\nb = box(1,1,1, at=(1.003,0,0))\n', is_text=True)
t("warnings surfaced", r["ok"] and r["quality"]["warnings"] >= 1, r)

# 5. path escape blocked (texture outside workspace)
for evil in ('x = box(1) | mat(texture="/etc/passwd.hdr")\n', 'x = box(1) | mat(texture="../../secret.png")\n',
             'world(hdri="~/x.hdr")\n'):
    r = bk.run_script(evil, is_text=True)
    t(f"path escape blocked: {evil[:40].strip()}", (not r["ok"]) and r["error_kind"] == "validation", r)

# 6. output outside workspace blocked; bad extension blocked
r = bk.run_script(OK, outputs=["/tmp/evil.glb"], is_text=True)
t("output outside workspace blocked", (not r["ok"]) and r["error_kind"] == "validation", r)
r = bk.run_script(OK, outputs=[T / "x.sh"], is_text=True)
t("bad output ext blocked", (not r["ok"]) and r["error_kind"] == "validation", r)

# 7. huge script blocked
r = bk.run_script("x = box(1)\n" + "# " + "a" * 400_000 + "\n", is_text=True)
t("oversize script blocked", (not r["ok"]) and r["error_kind"] == "validation", r)

# 8. timeout kills bob (heavy render with a tiny timeout)
heavy = 'x = sphere(1)\nrender(size=(2000,2000), spp=4096)\n'
r = bk.run_script(heavy, render=T / "heavy.png", limits=bk.Limits(timeout_s=1.5), is_text=True)
t("timeout enforced", (not r["ok"]) and r["error_kind"] == "timeout" and r["timing"]["wall_s"] < 6, r)

# 9. memory limit enforced (tiny RLIMIT_AS => bob dies or errors, wrapper doesn't hang)
r = bk.run_script(OK, limits=bk.Limits(mem_mb=8), is_text=True)
t("mem limit handled without hang", not r["ok"] or r["ok"], r)   # either outcome is fine; must return
t("mem limit actually bites", not r["ok"], "bob ran inside 8 MB AS?")

# 10. export + inspect round trip
r = bk.run_script(OK, outputs=[T / "cube.glb", T / "cube.stl"], is_text=True)
t("glb+stl exported", r["ok"] and (T / "cube.glb").stat().st_size > 100 and (T / "cube.stl").stat().st_size > 100, r)
i = bk.inspect_mesh(T / "cube.stl")
t("inspect watertight", i["ok"] and "WT=ok" in i["output"], i)

# 11. preview render produces PNG
r = bk.preview(OK, T / "p.png", is_text=True)
t("preview png", r["ok"] and (T / "p.png").read_bytes()[:4] == b"\x89PNG", r)

# 12. shell metacharacters in script content are inert (script goes on stdin, never through a shell)
r = bk.run_script('# $(touch /tmp/pwned_by_bob); `id`\nx = box(1)\n', is_text=True)
t("shell metachars inert", r["ok"] and not Path("/tmp/pwned_by_bob").exists(), r)

# 13. render + scene export must give the SAME picture as render alone (bob's --scene alters the render; wrapper splits calls)
try:
    import numpy as np
    from PIL import Image
except ImportError:
    np = None
glassy = (Path(__file__).resolve().parent.parent / "examples" / "01_perfume.pipe").read_text()
if np is None:
    print("SKIP render+scene test (needs numpy + Pillow)")
else:
  a = bk.run_script(glassy, render=T / "same_a.png", size="200x240", spp=8, is_text=True)
  b = bk.run_script(glassy, render=T / "same_b.png", size="200x240", spp=8, outputs=[T / "same_b.glb"], scene=True, is_text=True)
  d = float(np.abs(np.asarray(Image.open(T / "same_a.png").convert("RGB"), float) - np.asarray(Image.open(T / "same_b.png").convert("RGB"), float)).mean())
  t("render+scene export == render alone", a["ok"] and b["ok"] and d < 0.01 and (T / "same_b.glb").exists() and b.get("split_render_export"), d)

# 14. missing script file does not raise
r = bk.run_script("/nonexistent/x.pipe", is_text=False)
t("missing script file -> structured error", (not r["ok"]) and r["error_kind"] == "validation", r)

# 15. threads option reaches bob (1 thread => cpu ~= wall)
rr = bk.run_script(glassy, render=T / "thr.png", size="200x240", spp=8, limits=bk.Limits(threads=1), is_text=True)
t("threads=1 honoured", rr["ok"] and rr["timing"]["cpu_s"] < rr["timing"]["wall_s"] * 1.5, rr["timing"])

print(f"\n{len(fails)} failure(s)")
sys.exit(1 if fails else 0)
