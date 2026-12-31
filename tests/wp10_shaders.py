#!/usr/bin/env python3
"""WP-GPU-06 to 10, 12 (AT-GPU-03, 04, 10): the shaders that the library has, as SPIR-V.

- src/vulkan/spirv is what npkshader makes of src/vulkan/shaders, byte for byte, and spirv-val finds every module good for Vulkan 1.3.
- Every number of a record is where the shaders read it: the offsets and strides in the modules are those of src/contracts/gpu_records.npk. No stage writes to a buffer, and none reads more push
  constants than the 128 bytes that every device has.
- What a pipeline pushes is what its shaders declare: no binding more, and none less.
- The rule for the roots of a curve is the same in the shader and in slug_calc_root_code.
"""

import re
import struct
import subprocess
import tempfile
from pathlib import Path

import suite

program = suite.Program(suite.ROOT / "tests/wp05_plan.npk")
subprocess.run([suite.SCRIPTS / "shaders.sh", "--check"], check=True)
modules = {}
for path in sorted((suite.ROOT / "src/vulkan/spirv").glob("*_spv.npk")):
    words = [int(w) for w in re.findall(r"(\d+)u32", path.read_text().split("= [", 1)[1])]
    modules[path.name[:-8]] = words
with tempfile.TemporaryDirectory() as folder:
    for name, words in modules.items():
        file = Path(folder) / f"{name}.spv"
        file.write_bytes(struct.pack(f"<{len(words)}I", *words))
        done = subprocess.run(["spirv-val", "--target-env", "vulkan1.3", "--scalar-block-layout", file], capture_output=True, text=True)
        assert done.returncode == 0, (name, done.stdout + done.stderr)

DECORATE, MEMBER, POINTER, VARIABLE, STRUCT, RUNTIME, INT, FLOAT, VECTOR, MATRIX, ARRAY, CONSTANT = 71, 72, 32, 59, 30, 29, 21, 22, 23, 24, 28, 43
STRIDE, NON_WRITABLE, BINDING, SET, OFFSET = 6, 24, 33, 34, 35


class Module:
    def __init__(self, words: list[int]):
        self.types, self.of, self.members, self.variables, at = {}, {}, {}, {}, 5
        while at < len(words):
            size, op = words[at] >> 16, words[at] & 0xFFFF
            f = words[at + 1:at + size]
            if op == DECORATE:
                self.of.setdefault(f[0], {})[f[1]] = f[2] if len(f) > 2 else 1
            elif op == MEMBER:
                self.members.setdefault(f[0], {}).setdefault(f[1], {})[f[2]] = f[3] if len(f) > 3 else 1
            elif op == VARIABLE:
                self.variables[f[1]] = f[0], f[2]           # its pointer type and class
            elif op in (INT, FLOAT, VECTOR, MATRIX, ARRAY, RUNTIME, STRUCT, POINTER):
                self.types[f[0]] = op, f[1:]
            elif op == CONSTANT:
                self.types[f[1]] = op, f[2:]
            at += size

    def words(self, t: int, at: int = 0) -> list[int]:
        """Where every number of a type is, in words"""
        op, f = self.types[t]
        if op in (INT, FLOAT):
            return [at // 4]
        if op == VECTOR:
            return [w for i in range(f[1]) for w in self.words(f[0], at + 4 * i)]
        assert op == STRUCT, op
        return [w for i, m in enumerate(f) for w in self.words(m, at + self.members[t][i][OFFSET])]

    def bindings(self) -> dict:
        return {self.of[v][BINDING]: (self.of[v][SET], t, storage) for v, (t, storage) in self.variables.items() if BINDING in self.of.get(v, {})}

    def block(self, binding: int) -> int:
        """The struct of a buffer that is pushed"""
        return self.types[self.bindings()[binding][1]][1][1]


# --- Records
source = (suite.ROOT / "src/contracts/gpu_records.npk").read_text()
sizes = {name: int(n) for name, n in re.findall(r"pub fixed int64:(\w+)_WORDS = (\d+)i64;", source)}
OF = {"opaque": "OPAQUE", "rrect": "RRECT", "shadow": "SHADOW", "glyph": "GLYPH", "glyph_three": "GLYPH", "sprite": "SPRITE", "video": "SPRITE", "path": "PATH", "path_mask": "PATH", "slug": "SLUG"}
seen = set()
for name, words in modules.items():
    m = Module(words)
    for binding, (group, t, storage) in m.bindings().items():
        assert (group == 2 or name == "custom_vertex") and binding <= 4, (name, group, binding)
    kind = OF.get(name.rsplit("_", 1)[0])
    for binding, record in ((0, kind), (1, "SLOT")):
        if binding not in m.bindings():
            continue
        t = m.block(binding)
        [array] = m.types[t][1]
        assert m.members[t][0].get(NON_WRITABLE) or m.of[next(v for v in m.variables if m.of.get(v, {}).get(BINDING) == binding)].get(NON_WRITABLE), f"{name} could write to a buffer"
        op, f = m.types[array]
        assert op == RUNTIME and m.of[array][STRIDE] == 4 * sizes[record] and sorted(m.words(f[0])) == list(range(sizes[record])), (name, record, m.of[array][STRIDE], m.words(f[0]))
        seen.add(record)
    for v, (t, storage) in m.variables.items():
        if storage == 9:                                    # push constants
            assert max(m.words(m.types[t][1][1])) < 32, name
assert seen == {*OF.values(), "SLOT"}, seen
# Which word is which: those that the check of descriptions reads, and those that tests/wp05_plan.py compares one by one, are the shaders' own names
for kind, field_words in {"rrect": 14, "shadow": 13, "glyph": 5, "sprite": 13, "path": 5, "slug": 14, "opaque": 5}.items():
    text = "".join(p.read_text() for p in (suite.ROOT / "src/vulkan/shaders").glob(f"{kind}_*.npksl"))
    [body] = {b for b in re.findall(r"struct \w+ \{ (.*?), \};", text) if " z: u32" in b}
    at, places = 0, {}
    for field, of in re.findall(r"(\w+): ([\w<>]+)", body):
        places[field] = at
        at += {"i32": 1, "u32": 1, "f32": 1, "vec2<i32>": 2, "vec2<f32>": 2, "vec4<i32>": 4, "vec4<f32>": 4, "Matrix": 6}[of]
    assert places["z"] == field_words and (places.get("bits") or places.get("slot")) == field_words + 1, (kind, places)

# --- What is pushed
pipes = (suite.ROOT / "src/vulkan/pipelines.npk").read_text()
needs = {}
for names, bits in re.findall(r"\(((?:GpuPipe\.\w+(?:, )?)+)\) \{ pass (\d+)i64; \}", pipes[pipes.index("pub func:pipe_needs"):pipes.index("struct:CustomPipeline")]):
    needs |= {n: int(bits) for n in re.findall(r"GpuPipe\.(\w+)", names)}
stages = {n: (a.lower(), b.lower()) for n, a, b in re.findall(r"\(GpuPipe\.(\w+)\) \{\s*pass raw quad_pipeline\(layout, raw words\((\w+)_SPV.*?raw words\((\w+)_SPV", pipes)}
assert len(needs) == len(stages) == 19, (len(needs), len(stages))
for name, (vertex, fragment) in stages.items():
    used = sum(1 << b for b in {*Module(modules[vertex]).bindings(), *Module(modules[fragment]).bindings()})
    assert used == needs[name], (name, bin(used), bin(needs[name]))
assert {s for pair in stages.values() for s in pair} | {"custom_vertex"} == set(modules)

# --- The eight signs of three points
shader = (suite.ROOT / "src/vulkan/shaders/slug_fragment.npksl").read_text()
assert "return (11892u >> shift) & 257u;" in shader and "select(0u, 1u, y1 < 0) | select(0u, 2u, y2 < 0) | select(0u, 4u, y3 < 0)" in shader
signs = [(a, b, c) for a in (-1, 1) for b in (-1, 1) for c in (-1, 1)]
for (a, b, c), (code, *_) in zip(signs, program.batch("4", [(*s, b"") for s in signs], both=True)):
    # The first root is a way in: it counts when the curve comes from above. With both ends on one side there are both roots or none
    want = {(1, 1, 1): 0, (-1, -1, -1): 0}.get((a, b, c), 0x2E74 >> ((a < 0) | (b < 0) << 1 | (c < 0) << 2) & 0x101)
    assert code == want, (a, b, c, hex(code))
print(f"WP-10 PASS: {len(modules)} shaders are what npkshader makes of their sources, good for Vulkan 1.3, and read every number of {len(seen)} kinds of records where it is")
