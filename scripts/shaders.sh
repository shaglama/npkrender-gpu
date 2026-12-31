#!/usr/bin/env bash
# scripts/shaders.sh [--check]
# Compiles src/vulkan/shaders to src/vulkan/spirv: a Nitpick module with the SPIR-V for each shader. With --check nothing is written, and every file has to be there as it would be made.
#
# npkshader has to be checked out next to this repository. Its compiler is built from there unless NPKSHADERC names one.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."
compiler="$(python3 -B tests/shaders_tool.py)"
mkdir -p src/vulkan/spirv
"$compiler" --target=npk-spv --layout=scalar --vulkan-version=1.3 -o src/vulkan/spirv "$@" src/vulkan/shaders/*_vertex.npksl src/vulkan/shaders/*_fragment.npksl
if [[ "${1:-}" == --check ]]; then
    [[ $(ls src/vulkan/spirv | wc -l) == $(ls src/vulkan/shaders/*_vertex.npksl src/vulkan/shaders/*_fragment.npksl | wc -l) ]] || { echo "[shaders] FAIL: src/vulkan/spirv has files of shaders that are gone" >&2; exit 1; }
    echo "[shaders] src/vulkan/spirv is what the shaders give"
fi
