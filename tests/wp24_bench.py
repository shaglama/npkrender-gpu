#!/usr/bin/env python3
"""WP-GPU-24 (AT-GPU-20): what a frame costs on this side of the driver.

A window of an editor at 2560 x 1440: 3,500 glyphs, 240 rectangles with corners, 18 shadows and 32 pictures, drawn as a whole; one line of it after a key was pressed; and a caret that blinks. What
the device takes is not the point: here it is Mesa's lavapipe, on the CPU. With --record the numbers go into roadmap/PERF-BASELINE.md; without it they are held against four times those there, so that a
machine with other work to do doesn't fail."""

import json
import platform
import random
import re
import sys
import tempfile

import suite            # says where numpy is
import numpy as np

from frames import Frame, Glyph, Opaque, Paint, RRect, Shadow, Slot, Sprite
from player import Script, build_driver, play
from scenes import COLOURS, GREY, PAGES, script

program = suite.Program(suite.ROOT / "tests/player.npk")
build_driver()
W, H = 2560, 1440
rng = random.Random(24)
some = lambda w, h: (lambda x, y: (x, y, x + w, y + h))(rng.randint(0, W - w), rng.randint(0, H - h))


def editor(caret: int) -> Frame:
    f = Frame(clear=0xFF1E1E2E)
    f.slots.append(Slot(opacity=caret))
    f.add("Opaque", [Opaque(box=b, color=0xFF282838, z=i) for i, b in enumerate([(0, 0, 300, H), (300, 0, W, 40), (0, H - 30, W, H)])])
    f.add("Shadow", [Shadow(box=some(200, 120), radii=(8,) * 4, sigma=8, move=(0, 4), color=0x60000000, z=10) for _ in range(18)])
    f.add("RRect", [RRect(box=some(120, 28), radii=(6,) * 4, border=(1,) * 4, border_color=0xFF505060, paint=Paint(0xFF303040), z=20) for _ in range(240)])
    f.add("Sprite", [Sprite(box=some(24, 24), texels=(8 * i, 8, 8 * i + 24, 32), z=30) for i in range(32)], page_a=COLOURS)
    f.add("Glyph", [Glyph(at=(320 + i % 70 * 12, 60 + i // 70 * 26), texel=(i % 4 * 12, i % 3 * 18), size=(11, 18), color=0xFFD0D0E0, z=40) for i in range(3500)], page_a=GREY, linear=True)
    f.add("RRect", [RRect(box=(500, 60, 502, 80), paint=Paint(0xFFFFFFFF), z=50, slot=1)])
    return f


def script_of() -> tuple[Script, dict]:
    s = Script()
    s.headless(W, H)
    for i, (kind, texels) in enumerate(PAGES[:3], 1):
        s.picture(i, kind, texels)
    places = {}
    s.frame(1, editor(255))
    for name, repaint, n in ("the whole window", (0, 0, W, H), 60), ("a line, after a key", (300, 60, W, 86), 200), ("a caret", (500, 60, 502, 80), 200):
        places[name] = len(s.read), n
        for _ in range(n):
            s.again(1, repaint)
    s.counters()
    return s, places


s, places = script_of()
rows = {}
out = play(program, s, "O2", validation=False)[1:]
for name, (at, n) in places.items():
    shown = out[at:at + n]
    assert all(a.outcome == "Presented" for a in shown)
    middle = lambda key: float(np.median([key(a) for a in shown])) / 1000
    rows[name] = {"check": middle(lambda a: a.check_ns), "plan": middle(lambda a: a.plan_ns), "write": middle(lambda a: a.encode_ns), "all": middle(lambda a: a.check_ns + a.plan_ns + a.encode_ns),
                  "device": middle(lambda a: a.wire_ns), "draws": shown[0].draws, "bytes": shown[0].record_bytes}
# --- The beginning, without and with what was compiled before
one = Script()
one.counters()
with tempfile.TemporaryDirectory() as folder:
    # Mesa keeps compiled shaders of its own, too
    begins = {name: [play(program, one, "O2", validation=False, cache=cache, MESA_SHADER_CACHE_DIR=f"{folder}/{i if name.startswith('new') else 'kept'}")[0][4] for i in range(5)]
              for name, cache in (("new", ""), ("known", f"{folder}/pipelines"))}
middle = lambda v: sorted(v)[len(v) // 2] / 1e6
begin = {name: {"device": middle([b[0] for b in v]), "longest": middle([b[1] for b in v]), "steps": middle([b[2] for b in v]), "count": v[0][3]} for name, v in begins.items()}

table = "| | Check | Plan | Write | All of it | Hand over | Draws | Bytes |\n| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |\n"
table += "".join(f"| {name} | {r['check']:.0f} | {r['plan']:.0f} | {r['write']:.0f} | **{r['all']:.0f}** | {r['device']:.0f} | {r['draws']} | {r['bytes']:,} |\n" for name, r in rows.items())
second = "| | Driver and device | Longest step | All steps |\n| :--- | ---: | ---: | ---: |\n"
second += "".join(f"| {'Shaders that are new to the device' if name == 'new' else 'Shaders that it has compiled before'} | {r['device']:.0f} | {r['longest']:.1f} | {r['steps']:.0f} |\n" for name, r in begin.items())
record = suite.ROOT / "roadmap/PERF-BASELINE.md"
if "--record" in sys.argv:
    cpu = re.search(r"model name\s*: (.*)", open("/proc/cpuinfo").read())[1]
    record.write_text(f"""# What it costs

Written by `python3 tests/wp24_bench.py --record`, with the program at `-O2`, on one core of an {cpu} with Linux {platform.release()}. The device is Mesa's lavapipe, on the CPU: what it takes to draw
says nothing about a GPU, so it isn't here.

## Frames, in microseconds

A window of an editor, 2560 x 1440: 3,500 glyphs, 240 rectangles with corners and borders, 18 shadows and 32 pictures. The median of {min(n for _, n in places.values())} frames or more. *Hand over* is the call to the driver, which comes
back when the frame is on its way.

{table}
The budget for all of it is 300. Every record is looked at and staged again in each frame, which is most of the work when only a caret changes.

## The beginning, in milliseconds

{begin['new']['count']} steps between frames, after which nothing is compiled any more. The median of 5.

{second}
<!-- {json.dumps({name: r['all'] for name, r in rows.items()})} -->
""")
else:
    known = json.loads(re.search(r"<!-- (\{.*\}) -->", record.read_text())[1])
    for name, r in rows.items():
        assert r["all"] <= 4 * known[name], f"{name}: {r['all']:.0f} us, and it was {known[name]:.0f}"
print("WP-24 PASS: " + "; ".join(f"{name} {r['all']:.0f} us" for name, r in rows.items()) + "; " + ", ".join(f"{name} shaders: longest step {r['longest']:.1f} ms" for name, r in begin.items()))
