#!/usr/bin/env python3
"""The blueprint against itself and against the code: every file is in the file tree and belongs to a work package, no file has two of them, each gate belongs to one and has a result, every port has what
it offers; nothing under src works with floating point, only src/vulkan imports npkvulkan, and nothing imports the renderers' users or the other renderer."""

from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[1]
TEXT = (ROOT / "research/NPKRENDER-GPU-MASTER-BLUEPRINT.md").read_text()


def rows(prefix: str, count: int) -> dict[str, list[str]]:
    """The cells of a table whose first one is `PREFIXnn`"""
    found = {}
    for line in TEXT.splitlines():
        if m := re.match(rf"\| \*\*`({prefix}\d\d)`\*\* \|", line):
            assert m[1] not in found, f"{m[1]} is there twice"
            found[m[1]] = [cell.strip() for cell in line.split(" | ")]
    want = {f"{prefix}{n:02}" for n in range(1, count + 1)}
    assert set(found) == want, f"rows of {prefix}: {sorted(want ^ set(found))}"
    return found


def spelled(name: str) -> list[str]:
    """a.{b,c} is a.b and a.c"""
    m = re.fullmatch(r"(.*)\{(.*)\}(.*)", name)
    return [m[1] + part + m[3] for part in m[2].split(",")] if m else [name]


# --- Work packages, their files and gates
owner, gated = {}, set()
for wp, cells in rows("WP-GPU-", 26).items():
    for name in re.findall(r"`([^`]+)`", re.sub(r"\([^)]*\)", "", cells[2])):
        for path in spelled(name):
            assert path not in owner, f"{path} belongs to {owner[path]} and {wp}"
            owner[path] = wp
    gates = {f"AT-GPU-{n:02}" for a, b in re.findall(r"`AT-GPU-(\d\d)(?:\.\.(\d\d))?`", cells[-1]) for n in range(int(a), int(b or a) + 1)}
    assert gates, f"{wp} names no gate"
    gated |= gates
gates = set(re.findall(r"^\d+\. \*\*`(AT-GPU-\d\d)`", TEXT, re.M))
assert gates == gated and len(gates) == 20, sorted(gates ^ gated)
for port, cells in rows("PORT-GPU-", 11).items():
    files = [p for name in re.findall(r"`([^`]+)`", cells[1]) for p in ([ROOT / name] if (ROOT / name).is_file() else sorted((ROOT / name).glob("*.npksl")))]
    code = "".join(p.read_text() for p in files)
    assert code, f"{port} has no files"
    names = [] if port == "PORT-GPU-05" else re.findall(r"`([A-Za-z_]\w*)`", re.sub(r"\([^)]*\)", "", cells[2]))
    gone = [name for name in names if not re.search(rf"^pub (?:async )?(?:func|struct|enum|trait|error|fixed \w+):{name}\b", code, re.M)]
    assert not gone, f"{port} doesn't have {gone}"

# --- The file tree
start = TEXT.index("```\nnpkrender-gpu/")
tree, folders = set(), []
for line in TEXT[start:TEXT.index("\n```", start + 5)].splitlines():
    if m := re.match(r"((?:│   |    )*)[├└]── ([\w./-]+)(?:\s+#.*)?$", line):
        folders[len(m[1]) // 4:] = [m[2].strip("/")]
        if not m[2].endswith("/"):
            tree.add("/".join(folders))
there = {str(p.relative_to(ROOT)) for folder in ("src", "tools", "scripts") for p in (ROOT / folder).rglob("*") if p.is_file() and "__pycache__" not in p.parts}
made = {p for p in there if p.startswith(("src/vulkan/shaders/", "src/vulkan/spirv/"))}
assert there - made <= tree, f"not in the file tree: {sorted(there - made - tree)}"
spirv = {p for p in made if "/spirv/" in p}
assert there - spirv <= set(owner), f"without a work package: {sorted(there - spirv - set(owner))}"
assert tree - there - {"LICENSE", "README.md", "nitpick.toml"} - {p for p in tree if p.startswith(("docs/", "research/", "roadmap/")) and (ROOT / p).exists()} == {"src/device/future_devices.npk"}
stages = {Path(p).stem for p in made - spirv if Path(p).stem.endswith(("_vertex", "_fragment"))}
assert {Path(p).stem.removesuffix("_spv") for p in spirv} == stages and len(stages) == 26, "scripts/shaders.sh has to run"
suites = {f"tests/{p.name}" for p in (ROOT / "tests").glob("wp*")}
assert suites <= set(owner), f"without a work package: {sorted(suites - set(owner))}"
milestones = (ROOT / "roadmap/MILESTONES.md").read_text()
said = {f"AT-GPU-{n:02}" for row in re.findall(r"^\| (`AT-GPU-.*?) \|", milestones, re.M) for a, b in re.findall(r"AT-GPU-(\d\d)`(?: to `AT-GPU-(\d\d))?", row) for n in range(int(a), int(b or a) + 1)}
assert said == gates, sorted(said ^ gates)

# --- What the library may not have
for path in (ROOT / "src").rglob("*.npk"):
    text = re.sub(r"//.*", "", path.read_text())
    where = path.relative_to(ROOT / "src").parts[0]
    assert not re.search(r"\bflt(32|64)\b", text), f"{path} has floating point"
    assert not re.search(r'use "[^"]*npkrender-(fb|scene)|use "[^"]*/npkgui/', text), f"{path} imports what is above it, or beside it"
    for names in re.findall(r'use "[^"]*npkvulkan[^"]*"\.(\*|\{[^}]*\})', text):
        assert where == "vulkan" or where == "api" and all(n.strip().startswith("E") for n in names.strip("{}").split(",")), f"{path} imports npkvulkan"
unknown = set(re.findall(r"AT-GPU-\d\d", (ROOT / "scripts/ci.sh").read_text())) - gates
assert not unknown, f"scripts/ci.sh names {sorted(unknown)}"
print(f"plan PASS: 26 work packages, 11 ports and 20 gates fit together; {len(there)} files are there, without floating point, and only src/vulkan draws with npkvulkan")
