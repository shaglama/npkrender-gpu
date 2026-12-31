"""What a frame (tests/frames.py) looks like by the formulas, in floating point and pixel by pixel. Those of rectangles, shadows, gradients and blending are the ones that npkrender-fb is tested with
(npkrender-fb/tests/reference.py): both renderers draw the same."""

import math
import sys

import suite            # says where numpy is
import numpy as np

sys.path.append(str(suite.ROOT.parent / "npkrender-fb/tests"))
from reference import blend, code, coverage, distance, gradient, inside_border, light, shaped, split      # noqa: E402

from frames import Batch, Frame, Paint, Slot        # noqa: E402

rint = lambda v: np.rint(np.clip(v, 0, 255))
colour = lambda word: split(np.array(word, np.uint32)).astype(float)              # alpha, red, green, blue
joined = lambda v: (v[..., 0] * 2**24 + v[..., 1] * 2**16 + v[..., 2] * 2**8 + v[..., 3]).astype(np.uint32)


def shadow(px, py, box: tuple, radii: tuple, sigma: float) -> np.ndarray:
    """The formula of npkrender-fb's reference, but with Raph Levien's erf, which the shader has"""
    def erf(x):
        y = x / sigma * math.sqrt(2 / math.pi)
        yy = y * y
        v = y + (0.24295 + (0.03395 + 0.0104 * yy) * yy) * (y * yy)
        return v / np.sqrt(1 + v * v)
    (x0, y0, x1, y1), radii = shaped(box, radii)
    if x0 >= x1 or y0 >= y1:
        return np.zeros_like(px)
    low, high = y0 - py, y1 - py
    a, b = np.clip(-15 / 8 * sigma, low, high), np.clip(15 / 8 * sigma, low, high)
    total = 0
    for k in range(4):
        e0, e1 = a + (b - a) * k / 4, a + (b - a) * (k + 1) / 4
        weight = erf(high if k == 3 else e1) - erf(low if k == 0 else e0)
        y = py + (e0 + e1) / 2
        def taken(top, bottom):
            out = 0
            for r, zone in (top, y0 + top - y), (bottom, y - y1 + bottom):
                out = np.maximum(out, r - np.sqrt(np.maximum(r * r - np.clip(zone, 0, r) ** 2, 0)))
            return out
        total = total + weight * (erf(x1 - taken(radii[1], radii[2]) - px) - erf(x0 + taken(radii[0], radii[3]) - px)) / 4
    return np.clip(total, 0, 1)


def slug(px, py, back: tuple, curves: np.ndarray, even_odd: bool) -> np.ndarray:
    """How much of each pixel an outline covers: from the places where all of its curves cross the lines through the pixel. `curves` are three points each, `back` the way from a pixel to the outline"""
    per_x, per_y = 1 / (abs(back[0]) + abs(back[2])), 1 / (abs(back[1]) + abs(back[3]))
    sums, sure = [np.zeros_like(px), np.zeros_like(px)], [np.zeros_like(px), np.zeros_like(px)]
    for points in curves.astype(float):
        p = [(x - px, y - py) for x, y in points]
        for way, (u, v, per, sign) in enumerate([(0, 1, per_x, 1), (1, 0, per_y, -1)]):
            shift = sum((p[i][v] < 0).astype(int) << i for i in range(3))
            roots = 0x2E74 >> shift & 0x101
            a = points[0] - 2 * points[1] + points[2]
            b = points[0] - points[1]
            d = np.sqrt(np.maximum(b[v] ** 2 - a[v] * p[0][v], 0))
            with np.errstate(divide="ignore", invalid="ignore"):
                t = [np.where(a[v] == 0, p[0][v] / (2 * b[v]), (b[v] + s * d) / (a[v] or 1)) for s in (-1, 1)]
            for bit, k, s in (1, 0, 1), (0x100, 1, -1):
                at = np.where(roots & bit, ((a[u] * t[k] - 2 * b[u]) * t[k] + p[0][u]) * per, -9)
                sums[way] += sign * s * np.clip(at + 0.5, 0, 1)
                sure[way] = np.maximum(sure[way], np.clip(1 - 2 * np.abs(at), 0, 1))
    both = np.abs(sums[0] * sure[0] + sums[1] * sure[1]) / np.maximum(sure[0] + sure[1], 1 / 65536)
    cover = np.maximum(both, np.minimum(np.abs(sums[0]), np.abs(sums[1])))
    return 1 - np.abs(1 - cover / 2 % 1 * 2) if even_odd else np.clip(cover, 0, 1)


# --- The blur, with numbers of any size instead of eight bits
def blur_plan(sigma: float) -> tuple:
    s = round(64 * sigma)
    cell = 1 if s < 256 else 4 if s < 3072 else 16
    v = max({1: s * s, 4: s * s // 16 - 1984, 16: s * s // 256 - 2044}[cell], 0)
    return cell, min(math.ceil(math.sqrt(9 * v) / 64 - 1e-12), 48), v / 4096


TEN = np.convolve([1, 0, 3, 0, 3, 0, 1], [1, 3, 3, 1]) / 64


def blurred(d: np.ndarray, sigma: float) -> np.ndarray:
    """All of a picture, with its mirror image beyond every edge"""
    cell, taps, variance = blur_plan(sigma)
    h, w = d.shape[:2]
    more = cell * (taps + 8) + 80 if cell > 1 else taps
    more += -more % 16
    mirror = lambda n: np.array([(lambda m: m if m < n else 2 * n - 1 - m)(i % (2 * n)) for i in range(-more, n + more + 32)])
    p = d[mirror(h)][:, mirror(w)].astype(float)
    curve = np.exp(-np.arange(-taps, taps + 1) ** 2 / (2 * variance)) if taps else np.ones(1)
    along = lambda f, a, k: np.apply_along_axis(lambda v: np.convolve(v, k, "same"), a, f)
    size = 1
    while size < cell:                  # cell i is made of the pixels 4 i - 3 to 4 i + 6
        for axis in 0, 1:
            q = np.moveaxis(p, axis, 0)
            n = len(q) // 4
            q = np.pad(q, [(3, 6)] + [(0, 0)] * (q.ndim - 1), mode="edge")
            p = np.moveaxis(sum(TEN[j] * q[j:j + 4 * n:4][:n] for j in range(10)), 0, axis)
        size *= 4
    p = along(along(p, 0, curve / curve.sum()), 1, curve / curve.sum())
    if cell > 1:
        for axis, n in (0, h), (1, w):
            q = np.moveaxis(p, axis, 0)
            at = (np.arange(n) + 0.5 + more) / cell - 0.5
            near = np.floor(at + 0.5).astype(int)
            e = (at - near).reshape(-1, *[1] * (q.ndim - 1))
            p = np.moveaxis(q[near - 1] * (0.5 - e) ** 2 / 2 + q[near] * (0.75 - e * e) + q[near + 1] * (0.5 + e) ** 2 / 2, 0, axis)
        return p
    return p[more:more + h, more:more + w]


# --- Video
def video_colours(y: np.ndarray, tones: np.ndarray, matrix: str, full: bool, ten: bool) -> np.ndarray:
    """Red, green and blue from 0 to 1 by ITU's formulas, for numbers of 8 or of 10 bits"""
    kr, kb = {"Bt601": (0.299, 0.114), "Bt709": (0.2126, 0.0722), "Bt2020": (0.2627, 0.0593)}[matrix]
    times, most = (4, 1023) if ten else (1, 255)
    a = y / most if full else (y - 16 * times) / (219 * times)
    cb, cr = [(tones[..., i] - 128 * times) / (most if full else 224 * times) for i in (0, 1)]
    r, b = a + 2 * (1 - kr) * cr, a + 2 * (1 - kb) * cb
    return np.clip(np.stack([r, (a - kr * r - kb * b) / (1 - kr - kb), b], -1), 0, 1)


class Picture:
    """`pages` are pairs of a format and texels, from 1 on as the frame counts them; those of outlines have a list of curves for each outline, by its `curves_at`. `externals` are pages, or functions that
    give colours for points from 0 to 1."""

    def __init__(self, frame: Frame, w: int, h: int, pages: list = [], externals: list = [], blurs: bool = True, dual: bool = True, before: np.ndarray | None = None,
                 nudge: tuple = (0, 0)):
        self.nudge = nudge              # how far beside the middle of a pixel outlines are looked at
        self.f, self.w, self.h, self.pages, self.externals, self.blurs, self.dual = frame, w, h, pages, externals, blurs, dual
        self.px, self.py = np.meshgrid(np.arange(w) + 0.5, np.arange(h) + 0.5)
        self.put = {b.child for b in frame.batches if b.kind in ("Layer", "LayerMask")}
        self.out = self.layer(0)
        if before is not None:
            here = self.box(frame.repaint)
            self.out = np.where(here[..., None], self.out, split(before))

    def pixels(self) -> np.ndarray:
        return joined(self.out)

    def box(self, b: tuple) -> np.ndarray:
        return (self.px > b[0]) & (self.px < b[2]) & (self.py > b[1]) & (self.py < b[3])

    def layer(self, i: int) -> np.ndarray:
        d = np.zeros((self.h, self.w, 4))
        if i == 0:
            d[:] = colour(self.f.clear)
        z = np.full((self.h, self.w), -1)
        bounds = np.ones((self.h, self.w), bool) if i == 0 else self.box(self.f.layers[i].bounds)
        mine = [b for b in self.f.batches if b.layer == i]
        for b in sorted(mine, key=lambda b: b.kind != "Opaque"):
            seen = self.box(b.scissor) & bounds
            cut = np.ones((self.h, self.w))
            if b.clip:
                box, radii = shaped(*b.clip)
                cut = coverage(distance(self.px, self.py, box, radii, radii)) / 255
            if b.kind == "Layer":
                d = self.composite(d, z, b, seen, cut)
            elif b.kind == "LayerMask":
                m = self.layer(b.child) / 255 * self.box(self.f.layers[b.child].bounds)[..., None]
                kept = (m[..., 1:] @ [0.2126, 0.7152, 0.0722] if b.luminance else m[..., 0]) * self.f.layers[b.child].opacity / 255
                d = np.where(bounds[..., None], rint(d * (kept * cut * self.box(b.scissor))[..., None]), d)
            else:
                for r in self.records(b):
                    d, z = self.one(d, z, b, r, seen, cut, bounds)
        return d

    def records(self, b: Batch) -> list:
        from frames import KIND_OF
        return self.f.records.get(KIND_OF[b.kind], [])[b.first:b.first + b.count]

    def composite(self, d, z, b: Batch, seen, cut) -> np.ndarray:
        l = self.f.layers[b.child]
        s = self.layer(b.child)
        seen = seen & self.box(l.bounds) & (b.z >= z)
        part = lambda new: np.where(seen[..., None], rint(new), d)
        k = (cut * l.opacity / 255)[..., None]
        if l.sigma > 0:
            d = part(d * (1 - k) + blurred(d, l.sigma) * k) if self.blurs else part(d * (1 - k * colour(l.tint)[0] / 255) + colour(l.tint) * k)
        if l.blend == "SrcOver":
            return part(d * (1 - s[..., :1] / 255 * k) + s * k)
        s = s * l.opacity / 255
        ab, a_s, cb, cs = d[..., :1] / 255, s[..., :1] / 255, d[..., 1:] / 255, s[..., 1:] / 255
        straight = lambda v, a: np.where(a > 0, v / np.where(a > 0, a, 1), 0)
        if l.blend == "Plus":
            new = np.minimum(np.concatenate([ab + a_s, cb + cs], axis=-1), 1)
        else:
            new = np.concatenate([a_s + ab - a_s * ab, cs * (1 - ab) + cb * (1 - a_s) + a_s * ab * blend(l.blend, straight(cb, ab), straight(cs, a_s))], axis=-1)
        return part(d * (1 - cut[..., None]) + np.clip(new, 0, 1) * 255 * cut[..., None])

    def paint(self, p: Paint, b: Batch, x, y) -> np.ndarray:
        if p.kind == 0:
            return np.broadcast_to(colour(p.color), (self.h, self.w, 4))
        xx, yx, dx, xy, yy, dy = (v / 2**32 for v in p.matrix)
        t = gradient(p.kind - 1, xx * x + yx * y + dx, xy * x + yy * y + dy, *(v / 65536 for v in p.focal))
        none = np.isnan(t)
        t = np.where(none, 0, t)
        u = np.clip(t, 0, 1) if p.extend == 0 else t % 1 if p.extend == 1 else 1 - np.abs(t % 2 - 1)
        ramp = self.pages[b.page_a - 1][1][p.ramp[1], p.ramp[0]:p.ramp[0] + 1024]
        return np.where(none[..., None], 0, colour(ramp)[np.minimum(np.floor(u * 1024), 1023).astype(int)])

    def texels(self, page: np.ndarray, x, y, r, whole: bool) -> np.ndarray:
        """A part of a page, pixel by pixel, or between four of its texels"""
        def at(i, j):
            there = (i >= 0) & (j >= 0) & (i < r.size[0]) & (j < r.size[1])
            v = page[np.where(there, j + r.texel[1], 0), np.where(there, i + r.texel[0], 0)]
            v = v.astype(float)[..., None] if page.dtype == np.uint8 else colour(v)
            return np.where(there[..., None], v, 0)
        if whole:
            return at(np.floor(x - r.at[0]).astype(int), np.floor(y - r.at[1]).astype(int))
        u, v = x - r.at[0] - 0.5, y - r.at[1] - 0.5
        i, j, fu, fv = np.floor(u).astype(int), np.floor(v).astype(int), (u % 1)[..., None], (v % 1)[..., None]
        return (at(i, j) * (1 - fu) + at(i + 1, j) * fu) * (1 - fv) + (at(i, j + 1) * (1 - fu) + at(i + 1, j + 1) * fu) * fv

    def one(self, d, z, b: Batch, r, seen, cut, bounds) -> tuple:
        s: Slot = self.f.slots[r.slot]
        xx, yx, xy, yy = s.matrix
        det = xx * yy - xy * yx
        gx, gy = self.px - s.move[0], self.py - s.move[1]
        if b.kind == "Slug":            # first its own matrix, and then the slot's
            a, c, e, g = r.matrix
            m = (xx * a + yx * e, xx * c + yx * g, xy * a + yy * e, xy * c + yy * g)
            t = (xx * r.move[0] + yx * r.move[1], xy * r.move[0] + yy * r.move[1])
            det = m[0] * m[3] - m[2] * m[1]
            back = (m[3] / det, -m[2] / det, -m[1] / det, m[0] / det)
            gx, gy = gx - t[0] + self.nudge[0], gy - t[1] + self.nudge[1]
        else:
            back = (yy / det, -xy / det, -yx / det, xx / det)
        x, y = back[0] * gx + back[2] * gy, back[1] * gx + back[3] * gy
        scale = math.sqrt(abs(det))
        whole = s.matrix == (1, 0, 0, 1) and all(v == int(v) for v in s.move)
        cover = lambda box, radii: np.clip(0.5 - distance(x, y, *(lambda q: (q[0], q[1], q[1]))(shaped(box, radii))) * scale, 0, 1)
        k = cut * s.opacity / 255
        if b.kind == "PathMask":
            kept = self.texels(self.pages[b.page_b - 1][1], x, y, r, whole)[..., 0] / 255 * k * self.box(b.scissor)
            return np.where(bounds[..., None], rint(d * kept[..., None]), d), z
        seen = seen & (r.z >= z)
        if b.kind == "Opaque":
            box = tuple(v + s.move[i & 1] for i, v in enumerate(r.box))
            on = seen & self.box(box)
            return np.where(on[..., None], colour(r.color), d), np.where(on, r.z, z)
        if b.kind in ("Glyph", "Slug"):
            ink = colour(r.color)
            alpha = ink[0] / 255 * k
            if b.kind == "Slug":
                taken = slug(x, y, back, self.pages[b.page_a - 1][1][r.curves_at], r.even_odd)[..., None] * 255
            else:
                taken = self.texels(self.pages[b.page_a - 1][1], x, y, r, whole)
            if taken.shape[-1] == 4:                # three stripes
                taken = taken[..., 1:]
                if not b.linear:
                    taken = taken[..., 1:2]
                elif not self.dual:
                    taken = taken.mean(-1, keepdims=True)
            part = taken / 255 * alpha[..., None]
            green = part[..., part.shape[-1] // 2:][..., :1]
            if b.linear:
                new = np.concatenate([d[..., :1] * (1 - green) + 255 * green, code(light(d[..., 1:]) * (1 - part) + light(ink[1:]) * part)], -1)
            else:
                new = d * (1 - green) + np.append(255, ink[1:]) * green
            return np.where(seen[..., None], rint(new), d), z
        if b.kind == "RRect":
            c = self.paint(r.paint, b, x, y)
            if r.border_color and any(v > 0 for v in r.border):
                line = colour(r.border_color)
                box, radii = shaped(r.box, r.radii)
                inside = inside_border(x, y, r.box, r.radii, r.border) / 255 if scale == 1 else self.inner(x, y, r, scale)
                c = (line + c * (1 - line[0] / 255)) * (1 - inside[..., None]) + c * inside[..., None]
            k = k * cover(r.box, r.radii)
        elif b.kind == "Shadow":
            c = colour(r.color)
            more = -r.spread if r.inset else r.spread
            box = r.box[0] + r.move[0] - more, r.box[1] + r.move[1] - more, r.box[2] + r.move[0] + more, r.box[3] + r.move[1] + more
            radii = tuple(v + more if v > 0 else 0 for v in r.radii)
            some = box[0] < box[2] and box[1] < box[3]
            v = np.zeros_like(k) if not some else cover(box, radii) if r.sigma < 20 / 64 else shadow(x, y, box, radii, r.sigma)
            k = k * ((1 - v) * cover(r.box, r.radii) if r.inset else v)
        elif b.kind == "Path":
            c = self.paint(r.paint, b, x, y)
            k = k * self.texels(self.pages[b.page_b - 1][1], x, y, r, whole)[..., 0] / 255
        else:
            page = self.pages[b.page_a - 1][1] if b.kind == "Sprite" else self.externals[b.external - 1]
            if page is None:
                return d, z
            u = (x - r.box[0]) / max(r.box[2] - r.box[0], 1e-6), (y - r.box[1]) / max(r.box[3] - r.box[1], 1e-6)
            c = self.sprite(page, r, u, b.kind == "External") * colour(r.tint) / 255
            k = k * cover(r.box, r.radii)
        k = k[..., None]
        return np.where(seen[..., None], rint(d * (1 - c[..., :1] / 255 * k) + c * k), d), z

    def inner(self, x, y, r, scale: float) -> np.ndarray:
        (x0, y0, x1, y1), radii = shaped(r.box, r.radii)
        t, a, b, l = (max(v, 0) for v in r.border)
        box = x0 + l, y0 + t, x1 - a, y1 - b
        if box[0] >= box[2] or box[1] >= box[3]:
            return np.zeros_like(x)
        rx = [max(radii[i] - v, 0) for i, v in enumerate((l, a, a, l))]
        ry = [max(radii[i] - v, 0) for i, v in enumerate((t, t, b, b))]
        return np.clip(0.5 - distance(x, y, box, rx, ry) * scale, 0, 1)

    def sprite(self, page, r, u: tuple, parts: bool) -> np.ndarray:
        """Colours of a picture at a part of it, which the record has in texels, or as parts of an external image"""
        if callable(page):
            return page(r, u)
        h, w = page.shape
        size = (w, h) if parts else (1, 1)
        t = [v * size[i & 1] for i, v in enumerate(r.texels)]
        at = [t[i] + (t[i + 2] - t[i]) * u[i] for i in (0, 1)]
        lows, highs = [min(t[i], t[i + 2]) for i in (0, 1)], [max(t[i], t[i + 2]) for i in (0, 1)]
        if not r.smooth:
            i, j = (np.clip(np.floor(at[n]), math.floor(lows[n]), max(math.ceil(highs[n]) - 1, math.floor(lows[n]))).astype(int) for n in (0, 1))
            return colour(page[np.clip(j, 0, h - 1), np.clip(i, 0, w - 1)])
        middle = [(lows[n] + highs[n]) / 2 for n in (0, 1)]
        x, y = (np.clip(at[n], min(lows[n] + 0.5, middle[n]), max(highs[n] - 0.5, middle[n])) - 0.5 for n in (0, 1))
        return between(page, x, y)


def between(page: np.ndarray, x: np.ndarray, y: np.ndarray) -> np.ndarray:
    """Between four texels, whose middles are whole numbers. The edge goes on"""
    h, w = page.shape[:2]
    at = lambda i, j: (lambda v: colour(v) if v.dtype == np.uint32 or v.dtype == np.dtype("<u4") else v.astype(float))(page[np.clip(j, 0, h - 1), np.clip(i, 0, w - 1)])
    i, j = np.floor(x).astype(int), np.floor(y).astype(int)
    fu, fv = (x % 1)[..., None], (y % 1)[..., None]
    return (at(i, j) * (1 - fu) + at(i + 1, j) * fu) * (1 - fv) + (at(i, j + 1) * (1 - fu) + at(i + 1, j + 1) * fu) * fv
