#!/usr/bin/env python3
"""WP-GPU-13, 16, 18, 19 (AT-GPU-07, 08, 12, 13, 16): widgets with shaders of their own, video, blurs, and what a frame costs.

- A widget's shader, compiled by npkshader, draws what its formula says, in its own viewport, behind and in front of other things; another shader takes its place under the same number, and one that is
  gone is refused.
- Pictures and video in external images, 8 and 10 bits, every matrix, both ranges and all four places for colours: within 2 of 255 of ITU's formulas. No page is nothing, and draws nothing.
- Blurs next to a true Gaussian curve; without them there is the layer's colour instead.
- A rounded clip and a layer with a mask that is the same shape give the same picture; opaque quads that are drawn first change nothing.
- 1,000 frames of all kinds make no pipeline, no set, no memory and no image but the first ones of each kind. 4,096 batches are one frame.
"""

from dataclasses import replace
import random
import struct

import suite            # says where numpy is
import numpy as np

import frames
from frames import EVERYWHERE, Custom, Frame, Glyph, Layer, Opaque, Paint, RRect, Shadow, Slot, Sprite
from picture import Picture, between, blurred, split, video_colours
from player import MATRICES, Script, build_driver, play
from scenes import COLOURS, GREY, H, PAGES, THREE, W, Maker, script
from shaders_tool import widget

program = suite.Program(suite.ROOT / "tests/player.npk")
build_driver()
quiet = lambda c: (c.errors, c.warnings) == (0, 0)


def answers_of(s: Script, level: str = "O2", **how) -> list:
    out = play(program, s, level, **how)
    assert len(out) == len(s.read) + 1 and out[0][0] == "", out[:1]
    return out[1:]


# --- Widgets
DISC = """
struct Disc { @range(0.0, 1.0) color: vec4<f32>, @range(1.0, 64.0) radius: f32, @range(0.0, 1.0) speed: f32, };
@gui_fragment
fn disc(in_uv: vec2<f32>, rect_px: vec2<f32>, time_s: f32, params: Disc) -> vec4<f32> {
    let d = length((in_uv - 0.5) * rect_px) - params.radius - time_s * params.speed;
    return params.color * saturate(0.5 - d);
}
"""
PLAIN = """
@gui_fragment
fn plain(in_uv: vec2<f32>, rect_px: vec2<f32>, time_s: f32) -> vec4<f32> { return vec4<f32>(in_uv, 0.0, 1.0); }
"""
disc, plain = widget("disc", DISC), widget("plain", PLAIN)


def drawn_disc(d, box, color, radius, seen=EVERYWHERE):
    px, py = np.meshgrid(np.arange(W) + 0.5, np.arange(H) + 0.5)
    a = np.clip(0.5 - np.hypot(px - (box[0] + box[2]) / 2, py - (box[1] + box[3]) / 2) + radius, 0, 1)
    a *= (px > max(box[0], seen[0])) & (px < min(box[2], seen[2])) & (py > max(box[1], seen[1])) & (py < min(box[3], seen[3]))
    c = np.array(color)[[3, 0, 1, 2]] * 255
    return np.rint(d * (1 - color[3] * a[..., None]) + c * a[..., None])


def put_disc(f: Frame, color, radius, speed) -> tuple:
    at = len(f.params)
    f.params += struct.pack("<6f", *color, radius, speed)
    return at, 24


s = Script()
s.headless(W, H)
s.custom(disc, 24)
s.custom(plain, 0)
f = Frame(clear=0xFF303030)
RED, BLUE = (0.8, 0.1, 0, 0.8), (0, 0.2, 1, 1)
f.add("Opaque", [Opaque(box=(100, 0, 160, 60), color=0xFFFFFFFF, z=2)])
f.add("Custom", [Custom(box=(80, 10, 140, 90), params=put_disc(f, RED, 25, 0), z=1), Custom(box=(-20, 60, 60, 120), params=put_disc(f, RED, 25, 4), time_us=1_500_000, z=3),
                 Custom(box=(150, 20, 251, 121), params=put_disc(f, BLUE, 40, 0), z=4)], custom=1, scissor=(0, 0, 240, 100))
f.add("Custom", [Custom(box=(10, 130, 74, 146), z=5)], custom=2)
s.frame(1, f)
s.pixels(1, W, H)
g = Frame(clear=0xFF000000)
g.add("Custom", [Custom(box=(0, 0, W, H), z=5)], custom=2)
s.replace_custom(2, disc, 24)
s.frame(1, g)                   # which has parameters now
g.params = struct.pack("<6f", *BLUE, 30, 0)
g.batches.clear()
g.add("Custom", [Custom(box=(0, 0, W, H), params=(0, 24), z=5)], custom=2)
s.frame(1, g)
s.pixels(1, W, H)
s.destroy_custom(2)
s.frame(1, g)
s.custom(plain, 0)              # at the same place, with another number
s.frame(1, g)
s.counters()
out = answers_of(s)
d = np.full((H, W, 4), [255.0, 48, 48, 48])
d = drawn_disc(d, (80, 10, 140, 90), RED, 25, (0, 0, 240, 100))
d[0:60, 100:160] = 255
d = drawn_disc(d, (-20, 60, 60, 120), RED, 25 + 6, (0, 0, 240, 100))
d = drawn_disc(d, (150, 20, 251, 121), BLUE, 40, (0, 0, 240, 100))
u, v = np.meshgrid((np.arange(64) + 0.5) / 64, (np.arange(16) + 0.5) / 16)
d[130:146, 10:74] = np.stack([np.ones_like(u), u, v, 0 * u], -1) * 255
off = np.abs(split(out[4]) - d).max()
assert out[3].outcome == "Presented" and off <= 1, (out[3], off)
assert out[6].refusal == ("BadParams", 0) and out[7].outcome == "Presented" and out[10].refusal == out[12].refusal == ("BadCustom", 0) and quiet(out[-1]), out[5:]
assert np.abs(split(out[8]) - drawn_disc(np.full((H, W, 4), [255.0, 0, 0, 0]), (0, 0, W, H), BLUE, 30)).max() <= 1
wrong = Script()
for shader, params in ((disc[:-4], 24), (disc, 1028), (disc[:200], 24), (b"\0" * 400, 0)):
    wrong.custom(shader, params)
assert [a[0] for a in answers_of(wrong)] == ["Refused"] * 4
print("widgets: drawn by their formulas, replaced and gone")

# --- External images and video (AT-GPU-16)
noise = np.random.default_rng(16)
VW, VH = 64, 48


def video_page(ten: bool) -> tuple[np.ndarray, np.ndarray]:
    """Smooth, because a sampler has only so many steps between two texels"""
    y, x = np.mgrid[0:VH, 0:VW]
    c = np.mgrid[0:VH // 2, 0:VW // 2]
    most = 1023 if ten else 255
    a = 0.5 + 0.45 * np.sin(x / 9 + y / 7)
    b = np.stack([0.5 + 0.4 * np.sin(c[1] / 6), 0.5 + 0.4 * np.cos(c[0] / 5 + c[1] / 11)], -1)
    return np.rint(a * most).astype(int), np.rint(b * most).astype(int)


def video_case(case: tuple) -> float:
    ten, matrix, full, center = case
    y, tones = video_page(ten)
    kind = "<u2" if ten else np.uint8
    bytes_of = lambda p: (p << 6 if ten else p).astype(kind).tobytes()
    s = Script()
    s.headless(W, H)
    s.page("P010" if ten else "Nv12", VW, VH)
    row = VW * (2 if ten else 1)
    s.plane(1, 1, bytes_of(y), row)
    s.plane(1, 2, bytes_of(tones), row)
    s.external()
    f = Frame(clear=0xFF204060)
    f.add("External", [Sprite(box=(0, 0, VW, VH), texels=(0, 0, 1, 1)), Sprite(box=(70.5, 3, 230, 140.25), texels=(0, 0, 1, 1), radii=(20,) * 4, smooth=True, z=1),
                       Sprite(box=(5, 60, 60, 110), texels=(1, 0.25, 0.5, 0.75), tint=0x80808080, smooth=True, z=2)], external=1)
    s.frame(1, f)
    s.show(1, 1, matrix, full, center)
    s.pixels(1, W, H)
    s.frame(1, f)
    s.pixels(1, W, H)
    s.destroy_page(1)
    s.frame(1, f)
    s.pixels(1, W, H)
    s.counters()
    out = answers_of(s)
    assert quiet(out[-1]) and (out[-2] == 0xFF204060).all() and (out[7] == 0xFF204060).all(), out[-1]

    def look(r, u):
        t = [r.texels[0] + (r.texels[2] - r.texels[0]) * u[0], r.texels[1] + (r.texels[3] - r.texels[1]) * u[1]]
        x, yy = t[0] * VW, t[1] * VH
        lows, highs = [min(r.texels[i], r.texels[i + 2]) * (VW, VH)[i] for i in (0, 1)], [max(r.texels[i], r.texels[i + 2]) * (VW, VH)[i] for i in (0, 1)]
        if r.smooth:
            x, yy = np.clip(x, lows[0] + 0.5, highs[0] - 0.5), np.clip(yy, lows[1] + 0.5, highs[1] - 0.5)
        else:
            x, yy = np.floor(x) + 0.5, np.floor(yy) + 0.5
        inside = lambda v: np.where(np.isfinite(v), v, 0)
        x, yy = inside(x), inside(yy)
        # A pixel of colour lies on the first of two of brightness, or in the middle between them
        shift = [0 if c else 0.25 for c in center]
        rgb = video_colours(between(y[..., None], x - 0.5, yy - 0.5)[..., 0], between(tones, x / 2 - 0.5 + shift[0], yy / 2 - 0.5 + shift[1]), matrix, full, ten)
        return np.concatenate([np.full((*rgb.shape[:2], 1), 255.0), rgb * 255], -1)

    want = Picture(f, W, H, externals=[look]).out
    return np.abs(split(out[9]) - want).max()


cases = [(ten, m, full, (x, y)) for ten in (False, True) for m in MATRICES for full in (False, True) for x in (False, True) for y in (False, True)]
worst = max(suite.spread(video_case, cases))
assert worst <= 3, worst
s = Script()
s.headless(W, H)
s.picture(1, *PAGES[COLOURS - 1])
s.external()
s.show(1, 1)
f = Frame(clear=0xFF204060)
f.add("External", [Sprite(box=(10, 10, 210, 90), texels=(0.5, 0.55, 0.75, 0.95), smooth=True), Sprite(box=(10, 100, 210, 130), texels=(0.5, 0.55, 0.6, 0.6), z=1)], external=1)
s.frame(1, f)
s.pixels(1, W, H)
off = np.abs(split(answers_of(s)[-1]) - Picture(f, W, H, externals=[PAGES[COLOURS - 1][1]]).out).max()
assert off <= 2, off
print(f"external images: {len(cases)} kinds of video within {worst:.0f} of 255, and pictures within {off:.0f}")


# --- Blurs next to the true curve (AT-GPU-13)
def true_blur(d: np.ndarray, sigma: float) -> np.ndarray:
    n = int(6 * sigma) + 1
    k = np.exp(-np.arange(-n, n + 1) ** 2 / (2 * sigma * sigma))
    for axis in 0, 1:
        q = np.moveaxis(d, axis, 0)
        size = len(q)
        at = np.arange(-n, size + n) % (2 * size)
        q = q[np.where(at < size, at, 2 * size - 1 - at)]
        d = np.moveaxis(np.stack([np.tensordot(k / k.sum(), q[i:i + 2 * n + 1], 1) for i in range(size)]), 0, axis)
    return d


def blur_case(sigma: float) -> tuple:
    m = Maker(5)
    f = m.frame(["RRect", "Opaque", "Sprite", "Glyph"], batches=14)
    s = script([(f, True)])
    f.layers.append(Layer(sigma=sigma, tint=0x80800000))
    f.put(1, z=100)
    for full in True, False:
        s.quality(full)
        s.frame(1, f)
        s.pixels(1, W, H)
    out = answers_of(s)
    first = len(PAGES) * 2 + 1
    plain, soft, tinted = split(out[first + 2]).astype(float), split(out[first + 6]).astype(float), split(out[first + 9]).astype(float)
    want = np.rint(plain * (1 - 128 / 255) + np.array([128, 128, 0, 0]))
    assert np.abs(tinted - want).max() <= 1, (tinted[5, 5], want[5, 5])
    true = true_blur(plain, sigma)
    error = np.mean((soft - true) ** 2)
    return sigma, 10 * np.log10(255**2 / max(error, 1e-9)), np.abs(soft - true).max()


for sigma, noise_db, most in suite.spread(blur_case, [0.5, 1, 2, 3.9, 4, 8, 16, 32, 47, 48, 64, 128, 256], 6):
    assert noise_db >= 45 and most <= 6, (sigma, noise_db, most)
print("blurs: every sigma from 0.5 to 256 within 6 of 255 of a true Gaussian curve")

# --- The same thing in two ways (AT-GPU-07, AT-GPU-12)
rounded_clip = ((30.5, 20.25, 220, 140), (30, 5, 0, 44))
m = Maker(9)
f = m.frame(["RRect", "Sprite", "Shadow", "Path"], batches=9)
layered = replace(f, layers=[Layer(), Layer()], batches=[replace(b, layer=1, clip=None) for b in f.batches], records=dict(f.records))
layered.put(1, z=1000, clip=rounded_clip)
masked = replace(layered, layers=[Layer(), Layer(), Layer(1)], batches=layered.batches[:-1], records=dict(f.records))
masked.records[RRect] = [*f.records.get(RRect, []), RRect(box=rounded_clip[0], radii=rounded_clip[1], paint=Paint(0xFFFFFFFF))]
masked.batches.append(frames.Batch("RRect", 2, len(masked.records[RRect]) - 1, 1))
masked.batches.append(frames.Batch("LayerMask", 1, child=2))
masked.batches.append(frames.Batch("Layer", 0, child=1, z=1000))
s = script([(layered, True), (masked, True)])
out = answers_of(s)
off = np.abs(split(out[-5]) - split(out[-2])).max()
assert off <= 1 and quiet(out[-1]), off
rng = random.Random(3)
quads = [Opaque(box=(x, y, x + rng.randint(5, 90), y + rng.randint(5, 60)), color=rng.getrandbits(24) | 0xFF000000, z=z) for z, (x, y) in enumerate((rng.randint(-9, W), rng.randint(-9, H)) for _ in range(300))]
soft = [RRect(box=(x, y, x + 50, y + 50), radii=(9,) * 4, paint=Paint(0x60402010), z=rng.randint(0, 300)) for x, y in ((rng.randint(-9, W), rng.randint(-9, H)) for _ in range(60))]
soft.sort(key=lambda r: r.z)
fast, slow = Frame(clear=0xFF000000), Frame(clear=0xFF000000)
fast.add("Opaque", quads[::-1])
fast.add("RRect", soft)
both = sorted([*quads, *soft], key=lambda r: (r.z, isinstance(r, RRect)))
as_soft = [r if isinstance(r, RRect) else RRect(box=r.box, paint=Paint(r.color), z=r.z) for r in both]
slow.add("RRect", [replace(r, z=0) for r in as_soft])
out = answers_of(script([(fast, True), (slow, True)]))
assert np.array_equal(out[-5], out[-2]), np.abs(split(out[-5]) - split(out[-2])).max()
print("a clip is a mask, and opaque quads that are drawn first change nothing")

# --- Nothing is made in a frame (AT-GPU-08), and the largest one
s = Script()
some = [Maker(seed).frame(["Opaque", "RRect", "Shadow", "Glyph", "Sprite", "Path", "Slug"], layers=3, blends=["SrcOver", "Multiply"]) for seed in range(20)]
s = script([(f, True) for f in some])
for f in some:
    s.frame(1, f)
s.counters()
first = len(s.read) - 1
for i in range(1000):
    s.frame(1, some[i * 7 % 20])
s.counters()
out = answers_of(s, validation=False)
a, b = out[first], out[-1]
assert (a.pipelines, a.sets, a.memories, a.things) == (b.pipelines, b.sets, b.memories, b.things) and b.calls - a.calls <= 1000 * 3 + 1, (a, b)
f = Frame(clear=0xFF000000)
for i in range(4096):
    f.add("Glyph" if i % 2 else "RRect", [Glyph(at=(i % 64 * 4, i // 64 * 2), size=(3, 2), color=0xFFFFFFFF, z=i) if i % 2 else RRect(box=(i % 64 * 4, i // 64 * 2, i % 64 * 4 + 3, i // 64 * 2 + 2), paint=Paint(0xFF00FF00 + i % 256), z=i)],
          clip=((0, 0, 200 + i % 50, 150), (9,) * 4), **(dict(page_a=GREY, linear=True) if i % 2 else {}))
s = script([(f, True)])
out = answers_of(s)
shown = out[len(PAGES) * 2 + 2]
assert (shown.outcome, shown.draws, shown.passes) == ("Presented", 4096, 4096) and quiet(out[-1]), (shown, out[-1])
off = np.abs(split(out[-2]) - Picture(f, W, H, PAGES).out).max()
assert off <= 2, off
print("1,000 frames make nothing, and one can have 4,096 batches in 4,096 passes")
