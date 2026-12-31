#!/usr/bin/env python3
"""WP-GPU-01, 03, 04, 05 (AT-GPU-02, 05, 06): descriptions without a GPU.

- The words of every kind of record are those that Python writes for the same numbers, and numbers in floating point are the nearest there are.
- 51 descriptions with one mistake each are refused with the right reason and place; the same ones without it are taken.
- Plans of random descriptions are played through by a model: every batch is drawn once, at its place in the order, in its scissor; a layer is finished before it is put onto its parent; blending
  changes only where it has to; what is copied for a blur is all that it reaches, and all of that belongs to this frame. The same plans at -O0 and -O2.
- NIKOS proves the check of records for any numbers in them.
"""

from dataclasses import replace
from fractions import Fraction
import math
import random
import struct

import suite
from frames import Batch, Custom, Frame, Glyph, Layer, Opaque, Paint, Path, RRect, Shadow, Slot, Slug, Sprite, q6

program = suite.Program(suite.ROOT / "tests/wp05_plan.npk")
rng = random.Random(5)

FORMATS = ["R8Unorm", "LcdBgra8", "Bgra8Premul", "SlugCurveRgba16i", "SlugBandRg16u", "Nv12", "P010"]
REASONS = suite.enum("GpuRefusal", "plan/frame_validate.npk")
STEPS = suite.enum("PlanStepKind", "plan/frame_plan.npk")
an_id = lambda slot, turn=1: turn << 12 | slot
PAGES = [(an_id(i), i, 2048 if i == 2 else 64, 64) for i in range(7)]
GREY, LCD, COLOR, CURVES, BANDS, VIDEO = (an_id(i) for i in range(6))
EXTERNAL, CUSTOM = an_id(0), an_id(1)
tables = struct.pack("<29q", 7, *(v for p in PAGES for v in p)) + struct.pack("<2q", 1, EXTERNAL) + struct.pack("<5q", 2, 0, 0, CUSTOM, 8)


# --- Numbers in floating point
def nearest(v: int, behind: int) -> int:
    """The bits of the number of 32 bits that is nearest to v / 2^behind, by exact arithmetic"""
    if v == 0:
        return 0
    x = abs(Fraction(v, 1 << behind))
    e = abs(v).bit_length() - 1 - behind
    m = round(x / Fraction(2) ** (e - 23))              # to the even one of two
    if m == 1 << 24:
        m, e = m >> 1, e + 1
    return (v < 0) << 31 | e + 127 << 23 | m - (1 << 23)


for behind in 0, 6, 16, 32, 40:
    values = [0, 1, -1, 2**63 - 1, -2**63, 2**24, 2**24 + 1, 2**24 + 3, 2**25 - 1, 2**53 - 1] + [rng.getrandbits(rng.randint(1, 63)) * rng.choice((1, -1)) for _ in range(20000)]
    [(*_, got)] = program.batch("2", [(behind, struct.pack(f"<{len(values)}q", *values))], both=behind == 32)
    assert list(struct.unpack(f"<{len(values)}I", got)) == [nearest(v, behind) for v in values], behind

# --- Words
F = lambda x: struct.unpack("<I", struct.pack("<f", x))[0]
W = lambda *v: [int(x) & 0xFFFFFFFF for x in v]
two = lambda a, b: a | b << 16
some = lambda n, most=4000: tuple(rng.randint(-most * 64, most * 64) / 64 for _ in range(n))


def paint_words(p: Paint) -> tuple:
    g = [nearest(p.matrix[i], 32) for i in (0, 3, 1, 4, 2, 5)] + [nearest(v, 16) for v in p.focal]
    return p.kind << 10 | p.extend << 12, two(*p.ramp), g


def words_of(r) -> list:
    match r:
        case Slot():
            whole = r.matrix == (1, 0, 0, 1) and all(v == int(v) for v in r.move)
            xx, yx, xy, yy = (F(v) for v in r.matrix)
            return [xx, xy, yx, yy, *map(F, r.move), F(r.opacity / 255), whole]
        case Opaque():
            return W(*r.box, r.color, r.z, r.slot)
        case RRect():
            bits, ramp, g = paint_words(r.paint)
            return W(*q6(r.box), *q6(r.radii), *q6(r.border), r.paint.color, r.border_color, r.z, r.slot | bits, ramp, *g)
        case Shadow():
            return W(*q6(r.box), *q6(r.radii), *q6(r.move), *q6((r.spread, r.sigma)), r.color, r.z, r.slot | r.inset << 14)
        case Glyph():
            return W(*r.at, two(*r.texel), two(*r.size), r.color, r.z, r.slot)
        case Sprite():
            return W(*q6(r.box), *(round(v * 65536) for v in r.texels), *q6(r.radii), r.tint, r.z, r.slot | r.smooth << 14)
        case Path():
            bits, ramp, g = paint_words(r.paint)
            return W(*r.at, two(*r.texel), two(*r.size), r.paint.color, r.z, r.slot | bits, ramp, *g)
        case Slug():
            xx, yx, xy, yy = (F(v) for v in r.matrix)
            return W(*r.box, xx, xy, yx, yy, *map(F, r.move), r.bands_at, two(*r.bands), r.curves_at, r.color, r.z, r.slot | r.even_odd << 14)


color = lambda: rng.getrandbits(32)
corner = lambda: tuple(rng.randint(0, 6400) / 64 for _ in range(4))
place = lambda: dict(z=rng.randint(0, 2**24 - 2), slot=rng.randint(0, 1023))
number = lambda: rng.randint(0, 65535)


def a_paint() -> Paint:
    return Paint(color(), rng.randint(0, 3), rng.randint(0, 2), (number(), number()), tuple(rng.getrandbits(rng.randint(1, 60)) * rng.choice((1, -1)) for _ in range(6)),
                 (rng.randint(-2**22, 2**22), rng.randint(0, 65536)))


MAKERS = {Opaque: lambda: Opaque(box=tuple(map(int, some(4))), color=color(), **place()),
          RRect: lambda: RRect(box=some(4), radii=corner(), border=corner(), border_color=color(), paint=a_paint(), **place()),
          Shadow: lambda: Shadow(box=some(4), radii=corner(), move=some(2), spread=some(1)[0], sigma=corner()[0], color=color(), inset=rng.random() < 0.5, **place()),
          Glyph: lambda: Glyph(at=tuple(map(int, some(2))), texel=(number(), number()), size=(number(), number()), color=color(), **place()),
          Sprite: lambda: Sprite(box=some(4), texels=tuple(rng.randint(-2**31, 2**31 - 1) / 65536 for _ in range(4)), radii=corner(), tint=color(), smooth=rng.random() < 0.5, **place()),
          Path: lambda: Path(at=tuple(map(int, some(2))), texel=(number(), number()), size=(number(), number()), paint=a_paint(), **place()),
          Slug: lambda: Slug(box=tuple(map(int, some(4, 30000))), matrix=tuple(rng.randint(-2**20, 2**20) / 2**16 for _ in range(4)), move=some(2), bands_at=color(), bands=(number(), number()),
                             curves_at=color(), even_odd=rng.random() < 0.5, color=color(), **place())}
records = {of: [make() for _ in range(300)] for of, make in MAKERS.items()}
slots = [Slot()] + [Slot((rng.randint(-2**20, 2**20) / rng.choice((1, 2**16)), rng.randint(-99, 99)), rng.choice([(1, 0, 0, 1), some(4, 3)]), rng.randint(0, 255)) for _ in range(300)]
[(*_, got)] = program.batch("1", [(tables + Frame(slots=slots, records=records).packed(),)], both=True)
at = 0
for of in [None, *MAKERS]:
    want = [w for r in (records[of] if of else slots) for w in words_of(r)]
    [n] = struct.unpack_from("<q", got, at)
    found = list(struct.unpack_from(f"<{n}I", got, at + 8))
    assert found == want, (of, next((i, a, b) for i, (a, b) in enumerate(zip(found, want)) if a != b) if n == len(want) else (n, len(want)))
    at += 8 + 4 * n
assert at == len(got)


# --- Mistakes
def scene() -> Frame:
    f = Frame(layers=[Layer(), Layer(0, (4, 4, 60, 60)), Layer(1, (8, 8, 40, 40), sigma=4), Layer(1, (8, 8, 40, 40))], params=bytes(range(16)))
    f.add("Opaque", [Opaque(box=(0, 0, 64, 64))] * 2)
    f.add("RRect", [RRect(box=(1, 1, 9, 9), paint=Paint(kind=1, ramp=(1024, 63))), RRect(box=(1, 1, 9, 9))], page_a=COLOR)
    f.add("Shadow", [Shadow(box=(1, 1, 9, 9), sigma=2)])
    f.add("Glyph", [Glyph(at=(5, 5), texel=(60, 1), size=(4, 8))] * 3, page_a=GREY)
    f.add("Glyph", [Glyph(at=(5, 5), texel=(1, 1), size=(4, 8))] * 3, page_a=LCD)
    f.add("Sprite", [Sprite(box=(0, 0, 9, 9), texels=(0, 64, 2048, 0))], page_a=COLOR, layer=1)
    f.add("External", [Sprite(box=(0, 0, 9, 9), texels=(0, 0, 1, 1))], external=EXTERNAL)
    f.add("Path", [Path(size=(64, 64), paint=Paint(kind=2, ramp=(0, 5)))], page_a=COLOR, page_b=GREY, layer=2)
    f.add("Slug", [Slug(box=(0, 0, 9, 9), bands=(4, 4), bands_at=4000, curves_at=4095)], page_a=CURVES, page_b=BANDS)
    f.add("Custom", [Custom(box=(0, 0, 9, 9), params=(8, 8))], custom=CUSTOM)
    f.add("PathMask", [Path(size=(2, 2))], page_b=GREY, layer=1)
    f.put(2, z=3)
    f.batches.append(Batch("LayerMask", layer=1, child=3))
    f.put(1)
    return f


OPAQUE, RRECT, SHADOW, GLYPH, LCDS, SPRITE, OUTSIDE, PATH, SLUG, OWN, MASK, PUT2, MASK3, PUT1 = range(14)
cases = []


def wrong(reason: str, index: int | None, change) -> None:
    f = scene()
    change(f)
    cases.append((reason, index, f))


def batch(i: int, **how):
    return lambda f: f.batches.__setitem__(i, replace(f.batches[i], **how))


def record(of: type, i: int, **how):
    return lambda f: f.records[of].__setitem__(i, replace(f.records[of][i], **how))


def layer(i: int, **how):
    return lambda f: f.layers.__setitem__(i, replace(f.layers[i], **how))


wrong("NoLayer", 0, lambda f: f.layers.clear())
wrong("TooManyLayers", 65, lambda f: f.layers.extend([Layer()] * 61))
wrong("TooManyBatches", 4097, lambda f: f.batches.extend([f.batches[0]] * 4083))
wrong("TooManySlots", 1025, lambda f: f.slots.extend([Slot()] * 1024))
wrong("TooManyRecords", None, lambda f: f.records[Glyph].extend([Glyph(size=(1, 1))] * 20000))
wrong("TooManyBytes", None, lambda f: setattr(f, "params", bytes(1048576)))
wrong("BadRect", 0, lambda f: setattr(f, "repaint", (0, 0, 262145, 1)))
wrong("BadParent", 2, layer(2, parent=2))
wrong("BadParent", 1, layer(1, parent=-1))
wrong("BadParent", 1, layer(1, parent=3))
wrong("TooDeep", 10, lambda f: f.layers.extend([Layer(3 + i) for i in range(9)]))
wrong("BadOpacity", 3, layer(3, opacity=256))
wrong("BadOpacity", 1, layer(1, opacity=-1))
wrong("BadSigma", 2, layer(2, sigma=257))
wrong("BadSigma", 2, layer(2, sigma=-1))
wrong("BadRect", 1, layer(1, bounds=(0, -300000, 5, 5)))
wrong("BadLayer", SHADOW, batch(SHADOW, layer=4))
wrong("BadLayer", SHADOW, batch(SHADOW, layer=-1))
wrong("BadRect", GLYPH, batch(GLYPH, scissor=(0, 0, 2**40, 5)))
wrong("BadRange", GLYPH, batch(GLYPH, count=7))
wrong("BadRange", GLYPH, batch(GLYPH, first=-1))
wrong("BadRange", GLYPH, batch(GLYPH, first=2**62, count=2**62))
wrong("BadRange", MASK, batch(MASK, count=0))
wrong("BadRange", OWN, batch(OWN, count=2))
wrong("BadSlot", 1, record(Opaque, 1, slot=1))
wrong("BadSlot", 0, record(Sprite, 0, slot=1023))
wrong("BadDepth", 2, record(Glyph, 2, z=2**24 - 1))
wrong("BadDepth", 0, record(Slug, 0, z=-1))
wrong("BadDepth", PUT2, batch(PUT2, z=2**24 - 1))
wrong("BadDepth", 0, record(Custom, 0, z=-1))
wrong("BadPage", GLYPH, batch(GLYPH, page_a=an_id(0, 2)))
wrong("BadPage", GLYPH, batch(GLYPH, page_a=0))
wrong("BadPage", SPRITE, batch(SPRITE, page_a=an_id(7)))
wrong("BadPage", PATH, batch(PATH, page_b=an_id(4095)))
wrong("BadPage", SLUG, batch(SLUG, page_b=-4096))
wrong("WrongFormat", GLYPH, batch(GLYPH, page_a=COLOR))
wrong("WrongFormat", SPRITE, batch(SPRITE, page_a=LCD))
wrong("WrongFormat", SPRITE, batch(SPRITE, page_a=VIDEO))
wrong("WrongFormat", SLUG, batch(SLUG, page_a=BANDS))
wrong("WrongFormat", MASK, batch(MASK, page_b=LCD))
wrong("OutsidePage", 1, record(Glyph, 1, texel=(61, 0)))
wrong("OutsidePage", 0, record(Sprite, 0, texels=(0, 0, 2048 + 1 / 65536, 9)))
wrong("OutsidePage", 0, record(Path, 0, size=(64, 65)))
wrong("BadPaint", 0, record(RRect, 0, paint=Paint(kind=3, ramp=(1025, 0))))
wrong("BadPaint", 0, batch(RRECT, page_a=GREY))
wrong("BadPaint", 0, batch(PATH, page_a=0))
wrong("BadOutline", 0, record(Slug, 0, bands=(65, 1)))
wrong("BadOutline", 0, record(Slug, 0, bands_at=4089))
wrong("BadOutline", 0, record(Slug, 0, curves_at=4096))
wrong("BadExternal", OUTSIDE, batch(OUTSIDE, external=an_id(0, 3)))
wrong("BadCustom", OWN, batch(OWN, custom=an_id(1, 2)))
wrong("BadCustom", OWN, batch(OWN, clip=((0, 0, 5, 5), (1,) * 4)))
wrong("BadRect", 0, record(Custom, 0, box=(5, 5, 5, 9)))
wrong("BadParams", 0, record(Custom, 0, params=(12, 8)))
wrong("BadParams", 0, record(Custom, 0, params=(0, 12)))
wrong("BadChild", PUT1, batch(PUT1, child=0))
wrong("BadChild", PUT1, batch(PUT1, child=2))
wrong("BadChild", MASK3, batch(MASK3, child=2))
wrong("MaskOfTarget", MASK, batch(MASK, layer=0))
wrong("BadList", None, lambda f: f.spoiled.append((18, 5)))
wrong("BadList", None, lambda f: f.spoiled.append((14, 5)))
answers = program.batch("0", [(64, 64, 0, 0, tables + scene().packed())] + [(64, 64, 0, 0, tables + f.packed()) for *_, f in cases], both=True)
assert REASONS[answers[0][0]] == "None" and answers[0][4], REASONS[answers[0][0]]
for (reason, index, _), (why, where, _, _, plan) in zip(cases, answers[1:]):
    assert REASONS[why] == reason and index in (None, where) and not plan, (reason, index, REASONS[why], where)


# --- Plans
def blur_plan(sigma: int) -> tuple:
    cell = 1 if sigma < 256 else 4 if sigma < 3072 else 16
    v = max({1: sigma * sigma, 4: sigma * sigma // 16 - 1984, 16: sigma * sigma // 256 - 2044}[cell], 0)
    taps = min(-(-(math.isqrt(max(9 * v - 1, 0)) + (v > 0)) // 64), 48)
    return cell, taps, v, {1: taps, 4: 4 * taps + 16, 16: 16 * taps + 80}[cell]


sigmas = list(range(0, 16385, 7)) + [255, 256, 3071, 3072, 16384]
for s, got in zip(sigmas, program.batch("3", [(s, b"") for s in sigmas])):
    assert got[:4] == blur_plan(s), (s, got, blur_plan(s))

cut = lambda a, b: (max(a[0], b[0]), max(a[1], b[1]), min(a[2], b[2]), min(a[3], b[3]))
empty = lambda r: r[0] >= r[2] or r[1] >= r[3]
same = lambda a, b: a == b or empty(a) and empty(b)
within = lambda a, b: empty(a) or (a[0] >= b[0] and a[1] >= b[1] and a[2] <= b[2] and a[3] <= b[3])
grown = lambda r, n: (r[0] - n, r[1] - n, r[2] + n, r[3] + n)
SIDE = 400


def a_rect(small: bool = False) -> tuple:
    x, y = rng.randint(-40, SIDE), rng.randint(-40, SIDE)
    return x, y, x + rng.randint(0, 60 if small else SIDE), y + rng.randint(0, 60 if small else SIDE)


def random_frame() -> Frame:
    f = Frame(repaint=rng.choice([a_rect(True), a_rect(True), a_rect()]))
    for i in range(1, rng.randint(1, 8)):
        f.layers.append(Layer(rng.randint(0, i - 1) if i < 9 else 0, a_rect(), rng.randint(0, 255), rng.choice(["SrcOver", "SrcOver", "Multiply"]), rng.choice([0, 0, 1, 5, 30])))
    todo = [("child", i) for i in range(1, len(f.layers)) if rng.random() < 0.9] + [("some", rng.randrange(len(f.layers))) for _ in range(rng.randint(0, 20))]
    rng.shuffle(todo)
    for what, i in todo:
        scissor = rng.choice([a_rect(), (-262144, -262144, 262144, 262144)])
        if what == "child":
            parent = f.layers[i].parent
            f.batches.append(Batch("LayerMask" if parent and rng.random() < 0.2 else "Layer", parent, child=i, scissor=scissor, z=5))
        else:
            kind = rng.choice(["Opaque", "RRect", "Shadow", "Glyph", "Slug", "PathMask"])
            how = dict(layer=i, scissor=scissor)
            if kind == "PathMask" and i == 0:
                continue
            if kind == "Glyph":
                f.add(kind, [Glyph(size=(1, 1))], page_a=GREY, linear=rng.random() < 0.7, **how)
            elif kind == "Slug":
                f.add(kind, [Slug(box=(0, 0, 1, 1))], page_a=CURVES, page_b=BANDS, linear=rng.random() < 0.7, **how)
            elif kind == "PathMask":
                f.add(kind, [Path(size=(1, 1))], page_b=GREY, **how)
            else:
                f.add(kind, [{"Opaque": Opaque, "RRect": RRect, "Shadow": Shadow}[kind]()], **how)
    return f


def play(f: Frame, age: int, blurred: bool, out: bytes) -> tuple[int, int, int]:
    """Goes through the steps and looks whether each may be there"""
    values = struct.unpack(f"<{len(out) // 8}q", out)
    area, keeps, draws, scopes, n = values[:4], values[4], *values[5:8]
    steps = [(STEPS[k], layer, i, tuple(r), bits & 1, bits >> 1 & 1, bits >> 2) for k, layer, i, *r, bits in (values[8 + 8 * j:16 + 8 * j] for j in range(n))]
    whole = (0, 0, SIDE, SIDE)
    asked = whole if age < 1 else cut(f.repaint, whole)
    if empty(asked):
        assert empty(area) and n == 0
        return 0, 0, 0
    assert within(asked, area) and within(area, whole) and keeps == (age > 0 and area != whole)
    by = {b.child: i for i, b in enumerate(f.batches) if b.kind in ("Layer", "LayerMask")}
    bounds = [whole] + [cut(l.bounds, whole) for l in f.layers[1:]]
    has_blur = [False] * len(f.layers)
    blurs = lambda i: blurred and i in by and f.layers[i].sigma > 0 and f.batches[by[i]].kind == "Layer"
    for i in range(len(f.layers) - 1, 0, -1):
        if has_blur[i] or blurs(i):
            has_blur[f.layers[i].parent] = True
    areas = {0: area}
    for i in range(1, len(f.layers)):
        seen = areas[f.layers[i].parent]
        if i in by:
            seen = cut(cut(bounds[i], seen), f.batches[by[i]].scissor if f.batches[by[i]].kind == "Layer" else whole)
        if i not in by or empty(seen):
            seen = (0, 0, 0, 0)
        elif has_blur[i]:
            seen = bounds[i]
        areas[i] = seen
    # A blur whose reach meets what is drawn is drawn again as a whole
    reach = lambda i: blur_plan(round(64 * f.layers[i].sigma))[3]
    for i in range(1, len(f.layers)):
        if blurs(i):
            seen, p = cut(bounds[i], f.batches[by[i]].scissor), f.layers[i].parent
            while p:
                seen = cut(cut(seen, bounds[p]), f.batches[by[p]].scissor) if p in by else (0, 0, 0, 0)
                p = f.layers[p].parent
            near = cut(grown(seen, reach(i)), whole)
            assert empty(seen) or empty(cut(near, area)) or within(near, area), "a blur that is not all from this frame"
    done, is_open, copied, blur, count, ends, begun = set(), None, None, None, 0, 0, set()
    drawn = {i: [] for i in areas}
    for kind, layer, i, r, second, first, last in steps:
        if kind == "Begin":
            assert is_open is None and layer not in done and r == areas[layer] and first == (layer not in begun)
            begun.add(layer)
            is_open, count, ends = (layer, second), count + 1, last
        elif kind == "Close":
            assert is_open == (layer, second)
            is_open = None
            assert last == ends
            if last:
                done.add(layer)
        elif kind == "Copy":
            assert is_open is None and layer in begun and within(r, areas[layer])
            copied = layer, i, r
        elif kind == "Blur":
            child = f.batches[i].child
            near = cut(grown(r, reach(child)), whole)
            assert copied[:2] == (layer, i) and same(copied[2], cut(near, bounds[layer])), "a blur sees pixels of another frame"
            blur = i
        else:
            b = f.batches[i]
            linear = b.kind in ("Glyph", "Slug") and b.linear
            assert is_open == (layer, linear) and b.layer == layer and not empty(r)
            if kind == "Draw":
                want = areas[layer] if b.kind.endswith("Mask") else cut(b.scissor, areas[layer])
                if b.child:
                    assert empty(areas[b.child]) or b.child in done
                    if b.kind == "Layer":
                        want = cut(want, bounds[b.child])
                        l = f.layers[b.child]
                        assert l.blend == "SrcOver" or copied == (layer, i, r)
                        assert l.sigma == 0 or drawn[layer][-1] == ("Backdrop" if blurred else "Tint", i)
                assert r == want
            else:
                assert (kind == "Backdrop") == blurred and (kind == "Tint" or blur == i)
            drawn[layer].append((kind, i))
    assert is_open is None and done == {i for i, r in areas.items() if not empty(r)}
    for layer in done:
        want = []
        for part in True, False:
            for i, b in enumerate(f.batches):
                if b.layer == layer and (b.kind == "Opaque") == part:
                    r = areas[layer] if b.kind.endswith("Mask") else cut(b.scissor, areas[layer])
                    if b.kind == "Layer":
                        r = cut(r, bounds[b.child]) if not empty(areas[b.child]) else (0, 0, 0, 0)
                    if not empty(r):
                        want.append(i)
        assert [i for kind, i in drawn[layer] if kind == "Draw"] == want, (layer, drawn[layer], want)
    assert draws == sum(map(len, drawn.values())) and scopes == count
    return draws, scopes, sum(kind == "Blur" for kind, *_ in steps)


frames = [(random_frame(), rng.choice([0, 1, 2]), rng.random() < 0.8) for _ in range(6000)]
answers = program.batch("0", [(SIDE, SIDE, age, not blurred, tables + f.packed()) for f, age, blurred in frames], both=True)
total = [0, 0, 0]
for (f, age, blurred), (why, where, *_, plan) in zip(frames, answers):
    assert why == 0, (REASONS[why], where)
    total = [a + b for a, b in zip(total, play(f, age, blurred, plan))]

# The rule for scopes and draws, on fixed scenes without layers
for kinds in ["OORSGgGGROG", "", "G", "gRrG", "OOO"]:
    f = Frame()
    for k in kinds:
        if k in "Gg":
            f.add("Glyph", [Glyph(size=(1, 1))], page_a=GREY, linear=k == "G")
        else:
            f.add({"O": "Opaque", "R": "RRect", "r": "RRect", "S": "Shadow"}[k], [{"O": Opaque, "R": RRect, "r": RRect, "S": Shadow}[k]()], scissor=(0, 0, 0, 0) if k == "r" else (0, 0, 9, 9))
    [(*_, plan)] = program.batch("0", [(SIDE, SIDE, 0, 0, tables + f.packed())])
    ways = ["G" == k for k in sorted(kinds.replace("r", ""), key=lambda k: k != "O")]
    assert struct.unpack_from("<2q", plan, 40) == (len(ways), max(1, len([1 for a, b in zip([None, *ways], ways) if a != b])))

program.no_floats()
for level in suite.LEVELS:
    program.run(level=level)
program.prove("prove_records", "prove_numbers")
print(f"WP-05 PASS: {sum(map(len, records.values())) + len(slots)} records have the words that Python gives them, and 100050 numbers are the nearest there are; {len(cases)} descriptions with one mistake are refused; "
      f"plans of {len(frames)} random frames with {total[0]} draws, {total[1]} passes and {total[2]} blurs have everything once and in its order")
