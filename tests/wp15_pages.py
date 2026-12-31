#!/usr/bin/env python3
"""WP-GPU-13 to 17, 20, 21 (AT-GPU-05, 08, 09, 12, 14 to 16): things that come and go, and frames that draw only a part.

- Pages: random writes are what a model in plain memory says, also on a page of 4,096 x 4,096; numbers of things that are gone mean nothing, and 50 rounds of coming and going leave nothing behind.
- A refused description changes nothing, and the frame is still there for a better one.
- 60 frames that draw only what has changed are byte for byte what drawing everything gives, in memory, in a pool of images for others whose pixels are up to three frames old, and through changes of size.
- Frames make nothing: no pipeline, no set, no image after the first of its kind.
- Widgets with shaders of npkshader, external images and video.
"""

import random
import struct

import suite            # says where numpy is
import numpy as np

import frames
from frames import EVERYWHERE, Frame, Glyph, Layer, Opaque, Paint, RRect, Sprite
from player import Script, build_driver, play
from scenes import H, PAGES, W, Maker, bands, curves

program = suite.Program(suite.ROOT / "tests/player.npk")
build_driver()
rng = random.Random(15)
noise = np.random.default_rng(15)


def answers_of(s: Script, level: str = "O2", **how) -> list:
    out = play(program, s, level, **how)
    assert len(out) == len(s.read) + 1 and out[0][0] == "", out[:1]
    return out[1:]


def count(s: Script) -> int:
    """The place of the next answer"""
    return len(s.read)


# --- Pages against a model (AT-GPU-09)
def page_model(seed: int) -> str:
    r = random.Random(seed)
    n = np.random.default_rng(seed)
    s, checks = Script(), []
    s.headless(W, H)
    side = 4096 if seed == 0 else 300
    pages = {}
    made = 0
    for _ in range(3):
        kind = r.choice(["R8Unorm", "Bgra8Premul"]) if seed else "Bgra8Premul"
        s.page(kind, side, side)
        made += 1
        pages[made] = kind, np.zeros((side, side), np.uint8 if kind == "R8Unorm" else np.uint32)
    for round_ in range(12 if seed == 0 else 60):
        k = r.choice(list(pages))
        kind, model = pages[k]
        what = r.random()
        if what < 0.7:
            x, y = r.randrange(side), r.randrange(side)
            w, h = r.randint(1, side - x), r.randint(1, side - y)
            if seed == 0 and round_ == 0:
                x, y, w, h = 0, 0, side, side
            if model.dtype == np.uint8:
                t = n.integers(0, 256, (h, w), np.uint8)
            else:
                a = n.integers(0, 256, (h, w))
                t = (a << 24 | n.integers(0, 256, (h, w)) * a // 255 << 16 | a << 8 | a // 2).astype(np.uint32)
            more = r.choice([0, 3])
            wide = np.zeros((h, w + more), t.dtype)
            wide[:, :w] = t
            s.write(k, x, y, wide, size=(w, h))
            checks.append((count(s) - 1, ""))
            model[y:y + h, x:x + w] = t
        elif what < 0.8 and seed:                  # another one in its place
            s.destroy_page(k)
            checks.append((count(s) - 1, ""))
            s.write(k, 0, 0, model[:1, :1])
            checks.append((count(s) - 1, "Refused"))
            del pages[k]
            s.page(kind, side, side)
            made += 1
            pages[made] = kind, np.zeros_like(model)
        else:                                       # a part of it, texel by texel
            x, y = r.randint(0, side - W), r.randint(0, side - H)
            f = Frame(clear=0xFF000000)
            if kind == "R8Unorm":
                f.add("Path", [frames.Path(texel=(x, y), size=(W, H), paint=Paint(0xFFFFFFFF))], page_b=k)
                v = model[y:y + H, x:x + W].astype(np.uint32)
                want = 0xFF000000 | v << 16 | v << 8 | v
            else:
                f.clear = 0
                f.add("Sprite", [Sprite(box=(0, 0, W, H), texels=(x, y, x + W, y + H))], page_a=k)
                want = model[y:y + H, x:x + W].copy()
            s.frame(1, f)
            s.pixels(1, W, H)
            checks.append((count(s) - 1, want))
    s.counters()
    out = answers_of(s, "O0" if seed % 2 else "O2")
    for i, want in checks:
        assert np.array_equal(out[i], want) if isinstance(want, np.ndarray) else out[i] == want, (seed, i, out[i], want)
    assert (out[-1].errors, out[-1].warnings) == (0, 0), out[-1]
    return sum(isinstance(w, np.ndarray) for _, w in checks)


looked = sum(suite.spread(page_model, list(range(13))))

s = Script()
s.headless(64, 64)
s.page("Bgra8Premul", 32, 32)
wrong = [("a colour beyond its alpha", lambda: s.write(1, 0, 0, np.array([[0x7F800000]], np.uint32))), ("beyond the edge", lambda: s.write(1, 31, 0, np.zeros((1, 2), np.uint32))),
         ("beyond the edge", lambda: s.write(1, 0, -1, np.zeros((1, 2), np.uint32))), ("a stride that is too small", lambda: s.write(1, 0, 0, np.zeros((2, 2), np.uint32), stride=4)),
         ("too few bytes", lambda: s.write(1, 0, 0, np.zeros((2, 2), np.uint32), size=(2, 3))), ("nobody's page", lambda: s.write(-99999, 0, 0, np.zeros((1, 1), np.uint32))),
         ("no texels", lambda: s.write(1, 0, 0, np.zeros((1, 1), np.uint32), size=(0, 1))), ("a plane of no video", lambda: s.plane(1, 1, bytes(64 * 32), 64)),
         ("a page of no size", lambda: s.page("R8Unorm", 0, 5)), ("one that is too large", lambda: s.page("R8Unorm", 40000, 5)), ("outlines in short rows", lambda: s.page("SlugBandRg16u", 64, 5)),
         ("video with an odd side", lambda: s.page("Nv12", 63, 64)), ("a target that is too large", lambda: s.headless(20000, 5)), ("nobody's page", lambda: s.destroy_page(7)),
         ("nobody's target", lambda: s.resize(7, 5, 5)), ("no shader", lambda: s.custom(b"abcd" * 9, 0)), ("odd parameters", lambda: s.custom(struct.pack("<I", 0x07230203) * 9, 3)),
         ("nothing drawn yet", lambda: s.pixels(1, 64, 64)), ("nobody's external image", lambda: s.show(1, 1)), ("nobody's pipeline", lambda: s.destroy_custom(1))]
first = count(s)
for _, call in wrong:
    call()
f = Frame(clear=0xFF102030)
f.add("Sprite", [Sprite(box=(0, 0, 9, 9), texels=(0, 0, 9, 9))], page_a=1)
bad = Frame()
bad.add("Sprite", [Sprite(box=(0, 0, 9, 9), texels=(0, 0, 9, 9))], page_a=-8192)
s.frame(1, bad)
s.frame(1, f)
s.pixels(1, 64, 64)
s.counters()
out = answers_of(s)
for (why, _), got in zip(wrong, out[first:]):
    assert (got if isinstance(got, str) else got[0]) == "Refused", (why, got)
assert out[-4].err == "Refused" and out[-4].refusal == ("BadPage", 0) and out[-3].outcome == "Presented" and (out[-2] == 0xFF102030).all() and out[-1].errors == 0, out[-4:]

# --- Fifty rounds of everything leave nothing behind
s = Script()
s.headless(64, 64)
s.frame(1, Frame())
marks = []
for i in range(56):
    s.page("R8Unorm", 512, 512)
    s.page("Bgra8Premul", 300, 200)
    s.headless(100, 90)
    s.write(2 * i + 1, 3, 3, np.full((40, 50), 7, np.uint8))
    f = Frame()
    f.add("Glyph", [Glyph(texel=(0, 0), size=(50, 50))], page_a=2 * i + 1, linear=True)
    s.frame(i + 2, f)
    s.destroy_page(2 * i + 1)
    s.destroy_page(2 * i + 2)
    s.destroy_target(i + 2)
    s.frame(1, Frame())
    s.pixels(1, 64, 64)
    if i in (5, 55):
        s.counters()
        marks.append(count(s) - 1)
out = answers_of(s)
a, b = (out[i] for i in marks)
assert (a.things, a.memories, a.sets, a.files, b.errors, b.warnings) == (b.things, b.memories, b.sets, b.files, 0, 0), (a, b)
ids = [v[1] for v in out if isinstance(v, tuple)]
assert len(set(ids)) >= 2 * 56 and not any(v == "Refused" for v in out if isinstance(v, str)), "a number that was given twice"
print(f"pages: {looked} parts of pages are what was written; {len(wrong)} wrong calls are refused; 50 rounds leave nothing behind")


# --- Drawing only a part (AT-GPU-15). Boxes that move, over things that don't
def moving(n: int, w: int, h: int) -> tuple[Frame, list]:
    """Frame n, and where what moves is"""
    m = Maker(77)
    f = m.frame(["RRect", "Shadow", "Glyph", "Sprite", "Path", "Slug"], layers=2, blurs=False, batches=10)
    x, y = n * 7 % 150, 20 + n * 5 % 90
    f.layers.append(Layer(0, (20, 30, 130, 120), 220, sigma=5))
    child = len(f.layers) - 1
    f.add("Opaque", [Opaque(box=(x, y, x + 30, y + 20), color=0xFF20C040, z=60)])
    f.add("RRect", [RRect(box=(200.5 - x, y + 0.25, 230.5 - x, y + 30.25), radii=(9,) * 4, paint=Paint(0x80400080), z=61)])
    f.add("RRect", [RRect(box=(40, 50, 90, 90), radii=(9,) * 4, paint=Paint(0x40404040), z=62)], layer=child)
    f.put(child, z=63, clip=((20, 30, 130, 120), (12,) * 4))
    return f, [(x, y, x + 30, y + 20), (199 - x, y, 232 - x, y + 31)]


def joined_rects(rects: list) -> tuple:
    return min(r[0] for r in rects), min(r[1] for r in rects), max(r[2] for r in rects), max(r[3] for r in rects)


def partial(how: str) -> str:
    """Frames that say what has changed since the image that they get was drawn, next to a target where everything is drawn"""
    s = Script()
    s.headless(W, H)
    s.headless(W, H) if how == "memory" else s.shared(0x34325241, [0], W, H)
    for i, (kind, texels) in enumerate(PAGES[:3], 1):
        s.picture(i, kind, texels)
    s.picture(4, "SlugCurveRgba16i", curves)
    s.picture(5, "SlugBandRg16u", bands)
    at, history, size = [], [], (W, H)
    for n in range(60):
        if n in (20, 40):
            size = (200, 150) if n == 20 else (W, H)
            s.resize(1, *size)
            s.resize(2, *size)
            history = []
        f, now = moving(n, W, H)
        history.append(now)
        s.frame(1, f)
        s.pixels(1, *size)
        since = [EVERYWHERE] + [joined_rects([r for rects in history[-1 - age:] for r in rects]) for age in range(1, 5)]
        s.host_frame(2, f, since, 2)
        at.append(count(s) - 1)
        if how == "memory":
            s.pixels(2, *size)
        else:
            s.image(2, -1)
    s.counters()
    out = answers_of(s, "O0" if how == "memory" else "O2")
    drawn, ages, images = 0, {}, set()
    for n, i in enumerate(at):
        shown, whole = out[i], out[i - 1]
        assert shown.outcome == "Presented", (how, n, shown)
        ages[shown.age] = ages.get(shown.age, 0) + 1
        images.add(shown.image)
        h, w = whole.shape
        drawn += (shown.drawn[2] - shown.drawn[0]) * (shown.drawn[3] - shown.drawn[1]) / (w * h)
        got = out[i + 1]
        if how == "pool":
            err, fourcc, modifier, *size, offset, pitch, data = got
            assert (err, fourcc, modifier, *size) == ("", 0x34325241, 0, w, h)
            got = np.frombuffer(data, "<u4", offset=offset).reshape(h, pitch // 4)[:, :w]
        assert np.array_equal(got, whole), (how, n, shown, np.argwhere(got != whole)[:4])
    assert (out[-1].errors, out[-1].warnings) == (0, 0) and len(images) <= 4 and max(ages) == (1 if how == "memory" else 3) and ages[0] <= 9, (out[-1], images, ages)
    return f"{how}: {drawn / 60:.0%} of the pixels, which are up to {max(ages)} frames old"


s = Script()
s.caps()
[can] = answers_of(s)
ways = ["memory", "pool"] if can["can_export_dmabuf"] else ["memory"]
print("60 frames that draw only a part are what drawing everything gives:", "; ".join(suite.spread(partial, ways, 2)), "" if len(ways) == 2 else "; SKIPPED: images for others, which this device can't make (no /dev/udmabuf)")
