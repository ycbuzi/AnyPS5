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


def tests_and_targets(build):
    out = subprocess.run(["ninja", "-C", str(build), "-t", "targets", "all"], capture_output=True, text=True).stdout
    phony = {line.split(":")[0] for line in out.splitlines() if line.endswith(": phony")}
    root = build.resolve().as_posix()
    tests, slow = {}, set()
    for f in build.rglob("CTestTestfile.cmake"):
        text = f.read_text(encoding="utf-8", errors="replace")
        # vulkan_validation_gate.py rejects tests whose TIMEOUT property is over 30 seconds.
        for m in re.finditer(r"^set_tests_properties\(\[=\[(.+?)\]=\] PROPERTIES (.*)$", text, re.M):
            t = re.search(r'TIMEOUT "([0-9.]+)"', m.group(2))
            if t and not 0 < float(t.group(1)) <= 30:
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
    return {n: t for n, t in tests.items() if n not in slow}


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
    main()
