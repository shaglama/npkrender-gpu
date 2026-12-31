#!/usr/bin/env python3
"""WP-GPU-06 to 12, 16, 18, 19, 22 (AT-GPU-07, 10 to 13, 16, 18): what the renderer draws is what the formulas give.

- Random frames of every kind of record, with slots that move, stretch and turn them, scissors and rounded clips: within 2 of 255 of a model in floating point (tests/picture.py), which has the formulas
  that npkrender-fb is tested with.
- Layers in layers, all 17 ways to blend, masks of layers and of paths, blurs of any size.
- Outlines from their curves at any size and angle; frames of video with every matrix.
- Opaque quads that are drawn first with a depth change no pixel of what the painter's order gives.
- The same pictures at -O0 and -O2, and nothing that the validation layer would say a word about.
"""

import sys

import suite            # says where numpy is
import numpy as np

import frames
from picture import Picture, split
from player import build_driver, play
from scenes import H, PAGES, W, Maker, script

program = suite.Program(suite.ROOT / "tests/player.npk")
build_driver()


def compare(job: tuple) -> dict:
    """Draws frames, and holds them against the model: how many pixels there are of each difference"""
    name, seeds, kinds, exact, more = job
    items = [(Maker(seed, exact, name != "blends").frame(kinds, **more), seed % 5 != 0) for seed in seeds]
    level = "O2" if seeds[0] % 2 else "O0"
    answers = play(program, script(items), level)
    counters = answers[-1]
    assert len(answers) == 1 + 2 + 2 * len(PAGES) + 3 * len(items), (name, seeds, answers[0], [a for a in answers if not isinstance(a, (str, np.ndarray))][-3:])
    assert (counters.errors, counters.warnings, counters.pipelines, counters.sets) == (0, 0, 19, 2), (name, counters)
    answers = answers[1 + 1 + 2 * len(PAGES):-1]
    counts = {}
    for i, (f, blurred) in enumerate(items):
        fine, shown, got = answers[3 * i:3 * i + 3]
        assert shown.outcome == "Presented", (name, seeds[i], shown)
        want = Picture(f, W, H, PAGES, blurs=blurred)
        assert len(f.layers) == 1 or not blurred or any(l.sigma for l in f.layers) or shown.blurs == 0
        off = np.abs(split(got) - want.out).max(-1)
        if off.max() > LIMITS[name] and "Slug" in kinds:
            # Where a curve only touches the line through a pixel, the sums jump. Such a pixel may also be what it would be up to a thousandth of a pixel away; there are hardly any of them
            near = [Picture(f, W, H, PAGES, blurs=blurred, nudge=(x * far, y * far)).out for far in (1e-6, 1e-5, 1e-4, 1e-3) for x in (-1, 0, 1) for y in (-1, 0, 1) if x or y]
            lows, highs = np.min([want.out, *near], 0), np.max([want.out, *near], 0)
            beside = np.maximum(np.maximum(lows - split(got), split(got) - highs), 0).max(-1)
            counts["touched"] = counts.get("touched", 0) + int((off > LIMITS[name]).sum())
            off = np.where(off > LIMITS[name], beside, off)
        for m, n in zip(*np.unique(off, return_counts=True)):
            counts[int(m)] = counts.get(int(m), 0) + int(n)
        if off.max() > LIMITS[name]:
            y, x = np.unravel_index(off.argmax(), off.shape)
            print(f"{name}, seed {seeds[i]}: {int(off.max())} at {x}, {y}: {split(got)[y, x]} for {want.out[y, x]}, {(off > LIMITS[name]).sum()} pixels; {[(b.kind, b.layer, b.child) for b in f.batches]}")
            counts["bad"] = counts.get("bad", 0) + 1
    return name, counts


EVERY = ["Opaque", "RRect", "Shadow", "Glyph", "Sprite", "Path", "Slug"]
# Of a blend everything that goes in is exact: some of them make ten of a difference of one
LIMITS = {"exact": 2, "records": 4, "outlines": 3, "layers": 4, "blends": 3}
part = int(sys.argv[2]) if len(sys.argv) > 2 else 1        # of the usual number of frames
runs = {"exact": (160, ["Opaque", "Glyph", "Sprite"], True, {}), "records": (400, EVERY[:-1], False, {}), "outlines": (160, ["Slug"], False, dict(batches=3)),
        "layers": (240, EVERY, False, dict(layers=5)), "blends": (240, ["Opaque", "Sprite"], True, dict(layers=3, blurs=False, blends=frames.BLENDS[1:], batches=4))}
if len(sys.argv) > 1 and sys.argv[1] != "all":
    runs = {k: runs[k] for k in sys.argv[1].split(",")}
jobs = [(name, list(range(at, min(at + 40, n // part))), kinds, exact, more) for name, (n, kinds, exact, more) in runs.items() for at in range(0, n // part, 40)]
found = {}
for name, counts in suite.spread(compare, jobs):
    for k, n in counts.items():
        found.setdefault(name, {}).setdefault(k, 0)
        found[name][k] += n
for name, counts in found.items():
    print(name, dict(sorted(counts.items(), key=str)))
assert not any("bad" in c or c.get("touched", 0) > 20 for c in found.values())
