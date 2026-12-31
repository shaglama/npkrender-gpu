"""Descriptions of frames for tests/desc.npk, made in Python: the fields of the library's structs with their names, in pixels where the library has 1/64 of them."""

from dataclasses import dataclass, field, fields
import struct

KINDS = ["Opaque", "RRect", "Shadow", "Glyph", "Sprite", "External", "Path", "Slug", "Custom", "Layer", "LayerMask", "PathMask"]
BLENDS = ["SrcOver", "Multiply", "Screen", "Overlay", "Darken", "Lighten", "ColorDodge", "ColorBurn", "HardLight", "SoftLight", "Difference", "Exclusion", "Hue", "Saturation", "Color",
          "Luminosity", "Plus"]
EVERYWHERE = -262144, -262144, 262144, 262144
ONE = 2**32
q6 = lambda values: [round(v * 64) for v in values]
q16 = lambda values: [round(v * 65536) for v in values]
q32 = lambda values: [round(v * ONE) for v in values]


@dataclass(frozen=True)
class Paint:
    color: int = 0
    kind: int = 0                       # solid, linear, radial, conic
    extend: int = 0                     # pad, repeat, reflect
    ramp: tuple = (0, 0)
    matrix: tuple = (0,) * 6            # xx, yx, dx, xy, yy, dy with 32 fractional bits, as whole numbers
    focal: tuple = (0, 0)               # x and radius with 16

    def packed(self) -> list:
        return [self.kind, self.extend, self.color, *self.ramp, *self.matrix, *self.focal]


@dataclass(frozen=True)
class Slot:
    move: tuple = (0, 0)
    matrix: tuple = (1, 0, 0, 1)        # xx, yx, xy, yy
    opacity: int = 255
    packed = lambda s: [4, *q32(s.matrix), *q16(s.move), s.opacity]


@dataclass(frozen=True)
class Record:
    z: int = 0
    slot: int = 0


@dataclass(frozen=True)
class Opaque(Record):
    box: tuple = (0, 0, 0, 0)
    color: int = 0xFF000000
    packed = lambda s: [5, *s.box, s.color, s.z, s.slot]


@dataclass(frozen=True)
class RRect(Record):
    box: tuple = (0, 0, 0, 0)
    radii: tuple = (0, 0, 0, 0)         # from the upper left one clockwise
    border: tuple = (0, 0, 0, 0)        # from the upper one clockwise
    border_color: int = 0
    paint: Paint = Paint()
    packed = lambda s: [6, *q6(s.box), *q6(s.radii), *q6(s.border), s.border_color, *s.paint.packed(), s.z, s.slot]


@dataclass(frozen=True)
class Shadow(Record):
    box: tuple = (0, 0, 0, 0)
    radii: tuple = (0, 0, 0, 0)
    move: tuple = (0, 0)
    spread: float = 0
    sigma: float = 0
    color: int = 0
    inset: bool = False
    packed = lambda s: [7, *q6(s.box), *q6(s.radii), *q6(s.move), *q6((s.spread, s.sigma)), s.color, s.inset, s.z, s.slot]


@dataclass(frozen=True)
class Glyph(Record):
    at: tuple = (0, 0)
    texel: tuple = (0, 0)
    size: tuple = (0, 0)
    color: int = 0xFF000000
    packed = lambda s: [8, *s.at, *s.texel, *s.size, s.color, s.z, s.slot]


@dataclass(frozen=True)
class Sprite(Record):
    box: tuple = (0, 0, 0, 0)
    texels: tuple = (0, 0, 0, 0)        # for an external image parts of it, from 0 to 1
    radii: tuple = (0, 0, 0, 0)
    tint: int = 0xFFFFFFFF
    smooth: bool = False
    packed = lambda s: [9, *q6(s.box), *q16(s.texels), *q6(s.radii), s.tint, s.smooth, s.z, s.slot]


@dataclass(frozen=True)
class Path(Record):
    at: tuple = (0, 0)
    texel: tuple = (0, 0)
    size: tuple = (0, 0)
    paint: Paint = Paint()
    packed = lambda s: [10, *s.at, *s.texel, *s.size, *s.paint.packed(), s.z, s.slot]


@dataclass(frozen=True)
class Slug(Record):
    box: tuple = (0, 0, 0, 0)           # in units of the outline
    matrix: tuple = (1, 0, 0, 1)        # xx, yx, xy, yy
    move: tuple = (0, 0)
    bands_at: int = 0
    bands: tuple = (1, 1)
    curves_at: int = 0
    even_odd: bool = False
    color: int = 0xFF000000
    packed = lambda s: [11, *s.box, *q32(s.matrix), *q16(s.move), s.bands_at, *s.bands, s.curves_at, s.even_odd, s.color, s.z, s.slot]


@dataclass(frozen=True)
class Custom(Record):
    box: tuple = (0, 0, 0, 0)
    params: tuple = (0, 0)              # where they begin, and how many bytes
    time_us: int = 0
    packed = lambda s: [12, *s.box, *s.params, s.time_us, s.z]


@dataclass(frozen=True)
class Layer:
    parent: int = 0
    bounds: tuple = EVERYWHERE
    opacity: int = 255
    blend: str = "SrcOver"
    sigma: float = 0
    tint: int = 0
    packed = lambda s: [2, s.parent, *s.bounds, s.opacity, BLENDS.index(s.blend), *q6((s.sigma,)), s.tint]


@dataclass(frozen=True)
class Batch:
    kind: str
    layer: int = 0
    first: int = 0
    count: int = 0
    scissor: tuple = EVERYWHERE
    clip: tuple | None = None           # a box and radii
    page_a: int = 0
    page_b: int = 0
    external: int = 0
    custom: int = 0
    child: int = 0
    z: int = 0
    linear: bool = False
    luminance: bool = False

    def packed(self) -> list:
        box, radii = self.clip or ((0,) * 4, (0,) * 4)
        return [3, KINDS.index(self.kind), self.layer, self.first, self.count, *self.scissor, self.clip is not None, *q6(box), *q6(radii), self.page_a, self.page_b, self.external, self.custom,
                self.child, self.z, self.linear, self.luminance]


KIND_OF = {"Opaque": Opaque, "RRect": RRect, "Shadow": Shadow, "Glyph": Glyph, "Sprite": Sprite, "External": Sprite, "Path": Path, "PathMask": Path, "Slug": Slug, "Custom": Custom}


@dataclass
class Frame:
    repaint: tuple = EVERYWHERE
    clear: int = 0
    layers: list = field(default_factory=lambda: [Layer()])
    batches: list = field(default_factory=list)
    slots: list = field(default_factory=lambda: [Slot()])
    records: dict = field(default_factory=dict)         # by their class
    params: bytes = b""
    spoiled: list = field(default_factory=list)         # words behind a list: 14 for slots to 21 for outlines

    def add(self, kind: str, records: list, **how) -> int:
        """A batch with new records"""
        of = self.records.setdefault(KIND_OF[kind], [])
        self.batches.append(Batch(kind, first=len(of), count=len(records), **how))
        of += records
        return len(self.batches) - 1

    def put(self, child: int, **how) -> None:
        self.batches.append(Batch("Layer", layer=self.layers[child].parent, child=child, **how))

    def packed(self) -> bytes:
        words = [1, *self.repaint, self.clear]
        for thing in [*self.layers, *self.slots, *(r for of in self.records.values() for r in of), *self.batches]:
            words += thing.packed()
        for op, w in self.spoiled:
            words += [op, w]
        out = struct.pack(f"<{len(words)}q", *map(int, words))
        if self.params:
            out += struct.pack("<2q", 13, len(self.params)) + self.params + bytes(-len(self.params) % 8)
        return out + bytes(8)
