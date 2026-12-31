"""Outlines in the two pages that the renderer draws them from (src/contracts/slug_blob.npk), made in Python."""

import math

import suite            # says where numpy is
import numpy as np

ROW = 4096


class Outlines:
    """Outlines one behind the other. `curves` has the three points of each curve, by where its outline begins in the page of curves"""

    def __init__(self):
        self.points, self.bands, self.curves = [], [], {}

    def add(self, contours: list, bands: tuple) -> dict:
        """Contours are lists of points: a start, and then two for each curve, the last of which is the start again. What a record of this outline needs"""
        curves_at, bands_at = len(self.points), len(self.bands)
        curves = []
        for c in contours:
            assert len(c) % 2 == 1 and c[0] == c[-1]
            for i in range(0, len(c) - 1, 2):
                curves.append((len(self.points) - curves_at, c[i:i + 3]))
                self.points.append((*c[i], *c[i + 1]))
            self.points.append((*c[-1], 0, 0))
        every = [p for _, c in curves for p in c]
        x0, y0, x1, y1 = (f(p[i] for p in every) for f, i in ((min, 0), (min, 1), (max, 0), (max, 1)))
        upright, lying = bands
        heads, lists = [], []
        for way, n, low, size in (1, lying, y0, y1 - y0), (0, upright, x0, x1 - x0):
            for i in range(n):
                a, b = low + size * i / n, low + size * (i + 1) / n
                here = [(at, c) for at, c in curves if max(p[way] for p in c) >= a and min(p[way] for p in c) <= b and not all(p[way] == c[0][way] for p in c)]
                here.sort(key=lambda v: -max(p[1 - way] for p in v[1]))
                heads.append((len(here), upright + lying + len(lists)))
                lists += [(at, 0) for at, _ in here]
        self.bands += heads + lists
        self.curves[curves_at] = np.array([c for _, c in curves])
        return dict(box=(x0, y0, x1, y1), bands_at=bands_at, bands=bands, curves_at=curves_at)

    def pages(self) -> tuple[np.ndarray, np.ndarray]:
        full = lambda v, n, kind: np.array(v + [(0,) * n] * (-len(v) % ROW), kind).reshape(-1, ROW, n)
        return full(self.points, 4, "<i2"), full(self.bands, 2, "<u2")


def polygon(points: list) -> list:
    """Lines: the second point of each is its first one"""
    out = [points[0]]
    for p in [*points[1:], points[0]]:
        out += [out[-1], p]
    return out


def ring(cx: int, cy: int, r: int, turn: int = 1, parts: int = 8) -> list:
    """Circles, nearly, from curves"""
    at = lambda i, r: (round(cx + r * math.cos(turn * math.pi * i / parts)), round(cy + r * math.sin(turn * math.pi * i / parts)))
    out = [at(0, r)]
    for i in range(parts):
        out += [at(2 * i + 1, r / math.cos(math.pi / parts)), at(2 * i + 2, r) if i < parts - 1 else out[0]]
    return out
