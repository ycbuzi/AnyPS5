"""Picks the GPU tests for the lavapipe job of fork-prtest.yml (2026-11-28). No AI calls.

    python3 gpu_select.py <configured, unbuilt build dir of main> <file with the PR's changed paths>

Prints JSON {"tests": [...], "targets": [...], "areas": [...]}: the existing tests of main that cover the GPU areas the PR
touches (the AGC, shader recompiler, VideoOut and Gnm smoke sets, plus tests named after the changed GPU files), at most
MAX_TESTS, and the CMake targets that build them (read from the add_test lines, because CTest only reports the commands
of tests that are already built). Tests must exist on main so both sides of vulkan_validation_gate.py select the same set.
"""
import json
import re
import subprocess
import sys
from pathlib import Path

AREAS = [("AGC", r"libSceAgcDriver|libSceAgc\b|libSceAgc/",
          r"^agc_driver$|^agc_driver_(draw|frame)_|^agc_(initialization|commands|screenshot|draw_setup|create_shader)$"),
         ("shader recompiler", r"ShaderRecompiler|core/shader", r"^agc_shader|^shader|^agc_spirv|^agc_structurizer|^agc_gcn|^agc_(vop|mubuf|wave)"),
         ("VideoOut", r"libSceVideoOut", r"video_?out"),
         ("Gnm", r"libSceGnm", r"gnm"),
         ("Vulkan", r"[Vv]ulkan", r"vulkan|^agc_driver$")]
GPU_TEST = re.compile(r"(agc|video_?out|gnm|shader|vulkan)", re.I)
MAX_TESTS = 60
# Tests that run without creating a Vulkan instance, learned from gate runs (forkci.py adds new ones to this file).
_nv = Path(__file__).with_name("not_vulkan.txt")
NOT_VULKAN = set(_nv.read_text(encoding="utf-8").split()) if _nv.exists() else set()
# Variables vulkan_validation_gate.py sets itself (its FORCED and PUBLIC_ENV); tests may not change them.
GATE_ENV = re.compile(r'ENVIRONMENT(?:_MODIFICATION)? "[^"]*\b(?:ANYPS5_REQUIRE_VULKAN|ANYPS5_NO_SHADER_CACHE|VK_INSTANCE_LAYERS'
                      r'|VK_LOADER_DEBUG|ANYPS5_GPU|VK_ICD_FILENAMES|VK_DRIVER_FILES|VK_LAYER_PATH)=')


def tests_and_targets(build):
    out = subprocess.run(["ninja", "-C", str(build), "-t", "targets", "all"], capture_output=True, text=True).stdout
    phony = {line.split(":")[0] for line in out.splitlines() if line.endswith(": phony")}
    root = build.resolve().as_posix()
    tests, slow = {}, set()
    for f in build.rglob("CTestTestfile.cmake"):
        text = f.read_text(encoding="utf-8", errors="replace")
        # Skip tests vulkan_validation_gate.py refuses: TIMEOUT over 30 s, TIMEOUT_AFTER_MATCH, or an
        # ENVIRONMENT(_MODIFICATION) property that touches a variable the gate sets (e.g. unsetting VK_INSTANCE_LAYERS).
        for m in re.finditer(r"^set_tests_properties\(\[=\[(.+?)\]=\] PROPERTIES (.*)$", text, re.M):
            props = m.group(2)
            t = re.search(r'TIMEOUT "([0-9.]+)"', props)
            if (t and not 0 < float(t.group(1)) <= 30) or "TIMEOUT_AFTER_MATCH" in props or GATE_ENV.search(props):
                slow.add(m.group(1))
        for m in re.finditer(r"^add_test\(\[=\[(.+?)\]=\] (.*)$", text, re.M):
            name, rest = m.groups()
            if name.startswith("vulkan_validation_gate"):
                continue
            stems = set()
            for p in re.findall(rf"{re.escape(root)}/[^\"\s;]+", rest):
                stem = Path(p).name.split(".")[0]
                stems |= {stem, stem.removeprefix("lib")}
            tests[name] = sorted(s for s in stems if s in phony)
    return {n: t for n, t in tests.items() if n not in slow and n not in NOT_VULKAN}


def learn(report, selection):
    """python3 gpu_select.py learn <gate report.json> <selection.json>: the gate counts a test that never creates a
    Vulkan instance (no "Insert instance layer" line) as a problem. Prints the selection without the tests that, in
    every iteration on both sides, passed without opening Vulkan, plus "not_vulkan": those names. Exit 0 when they are
    the only problems (rerun the gate without them), 1 when something else is wrong too (keep the result)."""
    r, sel = json.loads(Path(report).read_text(encoding="utf-8")), json.loads(Path(selection).read_text(encoding="utf-8"))
    its, seen = r.get("iterations") or [], {}
    for it in its:
        for name, v in (it.get("tests") or {}).items():
            seen.setdefault(name, []).append(v)
    nv = sorted(n for n, vs in seen.items() if len(vs) == len(its) and
                all(not v.get("layer_inserted") and not v.get("failed_or_skipped") and not v.get("missing_layers") for v in vs))
    problems = r.get("problems") or []
    other = [p for it in problems for p in it.get("problems", []) if p not in nv]
    retry = bool(nv) and not other and not r.get("new_diagnostics") and not any(it.get("returncode") for it in problems)
    sel["tests"] = [t for t in sel["tests"] if t not in nv]
    sel["not_vulkan"] = nv
    print(json.dumps(sel))
    sys.exit(0 if retry else 1)


def main():
    build, changed = Path(sys.argv[1]), Path(sys.argv[2]).read_text(encoding="utf-8").split()
    tests = tests_and_targets(build)
    areas = [(name, smoke) for name, pattern, smoke in AREAS if any(re.search(pattern, f) for f in changed)]
    stems = {re.sub(r"(?<=[a-z0-9])(?=[A-Z])", "_", Path(f).stem).lower().removesuffix("_tests").removesuffix("_test")
             for f in changed if Path(f).suffix in (".cpp", ".c", ".h", ".hpp", ".inl") and any(re.search(p, f) for _, p, _ in AREAS)}
    stems = {s for s in stems if len(s) >= 5}
    gpu = [n for n in tests if GPU_TEST.match(n) and tests[n]]
    chosen = [n for n in gpu if any(re.search(smoke, n) for _, smoke in areas)]
    chosen += [n for n in gpu if n not in chosen and any(s in n for s in stems)]
    chosen = sorted(set(chosen))[:MAX_TESTS]
    print(json.dumps({"tests": chosen, "targets": sorted({t for n in chosen for t in tests[n]} | ({"libs"} if chosen else set())),
                      "areas": [name for name, _ in areas]}))


if __name__ == "__main__":
    learn(sys.argv[2], sys.argv[3]) if sys.argv[1] == "learn" else main()
