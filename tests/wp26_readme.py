#!/usr/bin/env python3
"""WP-GPU-26: the program in the README does what it says, and every name in its tables is there."""

import os
from pathlib import Path
import re
import shutil
import subprocess

import suite
from player import build_driver, lavapipe

text = (suite.ROOT / "README.md").read_text()
[source] = re.findall(r"```nitpick\n(.*?)```", text, re.S)
# It is beside this repository, as somebody's own would be; only the names of what can go wrong are written out, as the compiler asks for them
folder = suite.CACHE / "readme"
shutil.rmtree(folder, ignore_errors=True)
(folder / "npkrender-gpu").parent.mkdir(parents=True)
(folder / "own/src").mkdir(parents=True)
for name in suite.ROOT.name, "npkvulkan", "nitpick":
    (folder / ("npkrender-gpu" if name == suite.ROOT.name else name)).symlink_to(suite.ROOT.parent / name)
(folder / "own/src/card.npk").write_text(source)
done = subprocess.run([suite.SCRIPTS / "build.sh", "-o", folder / "out", folder / "own/src/card.npk"], capture_output=True, text=True)
assert done.returncode == 0, (done.stdout + done.stderr)[-1500:]
env = os.environ | {"VK_DRIVER_FILES": lavapipe(), "LP_NUM_THREADS": "2"}
for level in suite.LEVELS:
    assert subprocess.run([folder / f"out/card.{level}", build_driver()], env=env, timeout=120).returncode == 0, level
code = "".join(p.read_text() for part in ("api", "contracts", "plan") for p in (suite.ROOT / "src" / part).glob("*.npk"))
names = {n for row in re.findall(r"^\| .*\|$", text, re.M) for n in re.findall(r"`((?:gpu_|Gpu|EGpu|set_|add_)\w+)`", row)}
gone = [n for n in names if not re.search(rf"^pub (?:async )?(?:func|struct|enum|error|fixed \w+):{n}\b", code, re.M)]
assert not gone and len(names) > 35, (gone, len(names))
for link in re.findall(r"\]\((?!http)([^)#]+)\)", text):
    assert (suite.ROOT / link).exists(), link
print(f"WP-26 PASS: the README's program does what it says, and the {len(names)} names of its tables are there")
