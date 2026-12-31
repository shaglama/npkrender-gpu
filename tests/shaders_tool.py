"""npkshader's compiler, built from the checkout next to this one and kept in ~/.cache/npkrender-gpu until its sources change."""

import hashlib
import os
from pathlib import Path
import subprocess
import sys
import tempfile

import suite

SOURCES = suite.ROOT.parent / "npkshader"


def compiler() -> Path:
    if named := os.environ.get("NPKSHADERC"):
        return Path(named)
    total = hashlib.sha256()
    for path in sorted((SOURCES / "src").rglob("*.npk")):
        total.update(path.read_bytes())
    kept = suite.CACHE / f"npkshaderc-{total.hexdigest()[:20]}"
    if not kept.exists():
        suite.CACHE.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory() as folder:
            subprocess.run([SOURCES / "scripts/build.sh", "-o", folder, SOURCES / "src/api_cli/npkshaderc_main.npk"], check=True, stdout=subprocess.DEVNULL)
            half = kept.with_suffix(".half")
            half.write_bytes((Path(folder) / "npkshaderc_main.O2").read_bytes())
            half.chmod(0o755)
            half.rename(kept)
        for old in suite.CACHE.glob("npkshaderc-*"):
            if old != kept:
                old.unlink()
    return kept


def widget(name: str, source: str) -> bytes:
    """The SPIR-V of a `@gui_fragment`"""
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / f"{name}.npksl"
        path.write_text(source)
        subprocess.run([compiler(), "--target=spirv16", "--vulkan-version=1.3", "-o", folder, path], check=True)
        return (Path(folder) / f"{name}.{name}.spv").read_bytes()


if __name__ == "__main__":          # for scripts/shaders.sh
    print(compiler())
    sys.exit(0)
