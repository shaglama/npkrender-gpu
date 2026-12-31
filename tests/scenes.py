"""The pages that the tests draw with, and random frames that need them."""

import random

import suite            # says where numpy is
import numpy as np

import frames
from frames import EVERYWHERE, Batch, Frame, Glyph, Layer, Opaque, Paint, RRect, Shadow, Slot, Slug, Sprite, q32
from outlines import Outlines, polygon, ring
from picture import joined
from player import Script

W, H = 256, 160
noise = np.random.default_rng(7)

# --- Pages: noise where texels are taken one by one, and smooth pictures where a rounding decides which of two it is
grey = noise.integers(0, 256, (64, 64), np.uint8)
three = noise.integers(0, 2**32, (64, 64), np.uint32)
ys, xs = np.mgrid[0:80, 0:2048]
colours = joined(np.stack([np.full(xs.shape, 255.0)] + [np.rint(127 + 120 * np.sin(xs / (150 + 20 * k) + ys * (k + 1) / 7)) for k in range(3)], -1))
colours[70:] = joined(np.rint((255 * (0.5 + 0.5 * np.sin(xs[70:] / 200)))[..., None] * [1, 0.3, 0.9, 0.6]))
alpha = noise.integers(0, 256, (40, 2048))
colours[:40] = joined(np.stack([alpha] + [noise.integers(0, 256, alpha.shape) * alpha // 255 for _ in range(3)], -1))
out = Outlines()
SHAPES = [out.add([polygon([(0, 0), (1000, 0), (1000, 1000), (0, 1000)])], (1, 1)),
          out.add([ring(500, 500, 500), ring(500, 500, 300, -1)], (8, 8)),
          out.add([polygon([(500, 0), (800, 950), (20, 350), (980, 350), (200, 950)])], (5, 9)),                       # a star, whose middle is outside by one of the rules
          out.add([ring(300, 300, 290), ring(650, 420, 340), polygon([(100, 700), (900, 720), (500, 990)])], (16, 3)),
          out.add([[(0, 700), (0, 0), (350, 0), (700, 0), (700, 700), (700, 760), (640, 760), (560, 760), (560, 690), (560, 140), (350, 140), (140, 140), (140, 700), (140, 760), (70, 760), (0, 760), (0, 700)]], (6, 6))]
curves, bands = out.pages()
PAGES = [("R8Unorm", grey), ("LcdBgra8", three), ("Bgra8Premul", colours), ("SlugCurveRgba16i", out.curves), ("SlugBandRg16u", None)]
GREY, THREE, COLOURS, CURVES, BANDS = range(1, 6)


class Maker:
    """Random frames"""

    def __init__(self, seed: int, exact: bool = False, slotted: bool = True):
        self.rng = random.Random(seed)
        self.slotted = slotted
        self.exact = exact                          # only whole pixels, one by one

    def premultiplied(self) -> int:
        r = self.rng
        a = r.choice([255, 255, r.randrange(256)])
        return a << 24 | r.randint(0, a) << 16 | r.randint(0, a) << 8 | r.randint(0, a)

    def box(self, whole: bool = False, most: int = 120) -> tuple:
        r = self.rng
        x, y = r.randint(-20, W), r.randint(-20, H)
        part = lambda v: v if whole or self.exact else v + r.randrange(64) / 64
        return part(x), part(y), part(x + r.randint(1, most)), part(y + r.randint(1, most))

    def radii(self) -> tuple:
        return tuple(self.rng.choice([0, 0, self.rng.randint(1, 2560) / 64]) for _ in range(4))

    def paint(self, b: tuple) -> Paint:
        r = self.rng
        kind = r.choice([0, 0, 1, 2, 3])
        m = [r.uniform(-2, 2) / 60 for _ in range(4)]
        cx, cy = b[0] + 20, b[1] + 20
        matrix = (*q32(m[:2]), round(-(m[0] * cx + m[1] * cy) * 2**32), *q32(m[2:]), round(-(m[2] * cx + m[3] * cy) * 2**32))
        focal = (r.choice([0, r.randint(-60000, 60000)]), r.choice([0, r.randint(0, 40000)])) if kind == 2 else (0, 0)
        return Paint(self.premultiplied(), kind, r.randint(0, 2), (r.randint(0, 1024), r.randrange(40, 80)), matrix, focal)

    def records(self, kind: str, z: int) -> tuple[list, dict]:
        r, how, out = self.rng, {}, []
        if kind == "Glyph":
            how = dict(page_a=r.choice([GREY, THREE]), linear=r.random() < 0.7)
        elif kind in ("RRect", "Sprite"):
            how = dict(page_a=COLOURS)
        elif kind == "Path":
            how = dict(page_a=COLOURS, page_b=GREY)
        elif kind == "Slug":
            how = dict(page_a=CURVES, page_b=BANDS, linear=r.random() < 0.7)
        for _ in range(r.randint(1, 3)):
            b = self.box()
            at = dict(z=z, slot=r.choice([0, 0, 1] if kind == "Opaque" or self.exact else [0, 0, 1, 2, 3]) * self.slotted)
            texel, size = (r.randint(0, 30), r.randint(0, 30)), (r.randint(1, 30), r.randint(1, 30))
            if kind == "Opaque":
                out.append(Opaque(box=tuple(map(int, b)), color=r.getrandbits(24) | 0xFF000000, **at))
            elif kind == "RRect":
                border = r.choice([(0,) * 4, self.radii(), (3,) * 4])
                out.append(RRect(box=b, radii=self.radii(), border=border, border_color=self.premultiplied(), paint=self.paint(b), **at))
            elif kind == "Shadow":
                out.append(Shadow(box=b, radii=self.radii(), move=(r.uniform(-9, 9), 3), spread=r.uniform(-6, 9), sigma=r.choice([0, 0.2, 1, 5, 20]), color=self.premultiplied(), inset=r.random() < 0.4, **at))
            elif kind == "Glyph":
                out.append(Glyph(at=(int(b[0]), int(b[1])), texel=texel, size=size, color=r.getrandbits(32), **at))
            elif kind == "Path":
                out.append(frames.Path(at=(int(b[0]), int(b[1])), texel=texel, size=size, paint=self.paint(b), **at))
            elif kind == "Sprite":
                if self.exact:          # one texel for each pixel, or one for three
                    n = r.choice([1, 3])
                    x, y, w, h = r.randint(0, 1900), r.randint(0, 9), r.randint(1, 40), r.randint(1, 30)
                    out.append(Sprite(box=(b[0], b[1], b[0] + n * w, b[1] + n * h), texels=r.choice([(x, y, x + w, y + h), (x + w, y, x, y + h)]), smooth=n == 1 and r.random() < 0.5, **at))
                else:
                    x, y = r.randint(0, 1900), r.randint(40, 50)
                    t = (x, y, x + r.randint(1, 100), y + r.randint(1, 19))
                    out.append(Sprite(box=b, texels=t if r.random() < 0.7 else (*t[2:], *t[:2]), radii=r.choice([(0,) * 4, self.radii()]), tint=r.choice([0xFFFFFFFF, 0x80808080, self.premultiplied()]),
                                      smooth=r.random() < 0.6, **at))
            else:
                a, k = r.uniform(0, 6.3) if r.random() < 0.5 else 0, r.choice([12, 40, 90, 200]) / 1000
                c, s = k * np.cos(a), k * np.sin(a)
                out.append(Slug(**r.choice(SHAPES), matrix=(c, -s, s, c), move=(b[0], b[1]), even_odd=r.random() < 0.4, color=r.getrandbits(32), **at))
        return out, how

    def frame(self, kinds: list[str], layers: int = 0, blurs: bool = True, blends: list[str] = ["SrcOver"], batches: int = 8) -> Frame:
        r = self.rng
        f = Frame(clear=self.premultiplied() | 0xFF000000)
        f.slots += [Slot((r.randint(-20, 20), r.randint(-20, 20)), opacity=r.choice([255, 100])), Slot((r.uniform(-9, 9), 3.3), (1.3, 0, 0, 1.3)), Slot((60, -20), (0.8, -0.6, 0.6, 0.8), 200)]
        for i in range(layers):
            bounds = r.choice([EVERYWHERE, self.box(True, 200), self.box(True, 200)])
            f.layers.append(Layer(r.randint(0, i), bounds, r.choice([255, 255, 150]), r.choice(blends), r.choice([0, 0, 1, 4, 9.5, 60]) if blurs else 0, self.premultiplied()))
        todo = [-i for i in range(1, layers + 1)] + [r.randint(0, layers) for _ in range(r.randint(1, batches) + 2 * layers)]
        r.shuffle(todo)
        for z, i in enumerate(todo, 1):
            how = dict(scissor=r.choice([EVERYWHERE, EVERYWHERE, tuple(map(int, self.box(True, 200)))]))
            if r.random() < 0.3:
                how["clip"] = (self.box(), self.radii())
            if i < 0:                   # what is in a mask comes from a layer, too
                l = f.layers[-i]
                if l.parent and r.random() < 0.3:
                    f.batches.append(Batch("LayerMask", l.parent, child=-i, luminance=r.random() < 0.5, **how))
                else:
                    f.put(-i, z=z, **how)
                continue
            kind = r.choice(kinds)
            if i and r.random() < 0.15:
                f.add("PathMask", [frames.Path(at=(r.randint(0, 200), r.randint(0, 100)), texel=(0, 0), size=(64, 64), slot=r.choice([0, 1]))], layer=i, page_b=GREY, **how)
                continue
            if kind == "Opaque":
                how.pop("clip", None)
            records, more = self.records(kind, z)
            if i:                       # light has no meaning where nothing is behind yet
                more.pop("linear", None)
            f.add(kind, records, layer=i, **how, **more)
        return f


def script(items: list[tuple[Frame, bool]]) -> Script:
    s = Script()
    s.headless(W, H)
    for i, (kind, texels) in enumerate(PAGES[:3], 1):
        s.picture(i, kind, texels)
    s.picture(CURVES, "SlugCurveRgba16i", curves)
    s.picture(BANDS, "SlugBandRg16u", bands)
    for f, blurred in items:
        s.quality(blurred)
        s.frame(1, f)
        s.pixels(1, W, H)
    s.counters()
    return s
