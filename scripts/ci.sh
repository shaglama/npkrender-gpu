#!/usr/bin/env bash
# scripts/ci.sh [--part K/N]
#
# Every gate of npkrender-gpu: the Phase-0 seed, the proof gate, and one suite for each work package. What a suite checks is
# written at its top. --part 2/4 runs every fourth step, beginning with the second: several machines share the work.
#
# nitpick, npkvulkan, npkshader and npkrender-fb have to be checked out next to this repository. NIKOS is needed too: where it is
# not installed, as on hosted runners, NPKRENDER_GPU_ALLOW_NO_NIKOS=1 leaves the proofs out and says so; everything else runs.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."

part=1 parts=1
if (( $# > 0 )); then
    [[ $# == 2 && "$1" == --part && "$2" =~ ^([1-9])/([1-9])$ ]] && (( BASH_REMATCH[1] <= BASH_REMATCH[2] )) || {
        echo "usage: scripts/ci.sh [--part K/N]" >&2
        exit 2
    }
    part="${BASH_REMATCH[1]}" parts="${BASH_REMATCH[2]}"
fi

for sibling in alternative-intelligence-cp/nitpick shaglama/npkvulkan shaglama/npkshader shaglama/npkrender-fb; do
    [[ -d "../${sibling#*/}" ]] || {
        echo "[ci] FAIL: ../${sibling#*/} is missing: git clone https://github.com/$sibling next to this repository" >&2
        exit 1
    }
done

has_nikos=0
if command -v "${IKOS_PP:-ikos-pp}" >/dev/null 2>&1 && command -v "${IKOS_ANALYZER:-ikos-analyzer}" >/dev/null 2>&1; then
    has_nikos=1
elif [[ "${NPKRENDER_GPU_ALLOW_NO_NIKOS:-0}" != "1" ]]; then
    echo "[ci] FAIL: ikos-pp / ikos-analyzer not found (set NPKRENDER_GPU_ALLOW_NO_NIKOS=1 to do without the proofs)" >&2
    exit 1
fi

count=0 ran=0
step() { # label, command...
    count=$((count + 1))
    (( (count - 1) % parts == part - 1 )) || return 0
    echo "=== [$count] $1 ==="
    shift
    "$@"
    ran=$((ran + 1))
}

if (( has_nikos )); then
    step "Phase-0 seed (AT-GPU-01, 02)" bash scripts/verify_seed.sh --require-nikos
    step "the proof gate finds planted faults" python3 -B tests/nikos_gate.py
else
    step "Phase-0 seed (AT-GPU-01), without NIKOS" bash scripts/verify_seed.sh
fi
step "the blueprint and the code agree (AT-GPU-19)" python3 -B tests/check_npkrender_gpu_plan.py
step "WP-01 to 05 descriptions and plans (AT-GPU-02, 05, 06)" python3 -B tests/wp05_plan.py
step "WP-06 to 10 the shaders (AT-GPU-03, 04)" python3 -B tests/wp10_shaders.py
step "WP-22 random frames against a model (AT-GPU-10 to 12, 18)" python3 -B tests/wp22_pictures.py
step "WP-13, 16, 19 widgets, video, blurs, and frames that make nothing (AT-GPU-07, 08, 12, 13, 16)" python3 -B tests/wp16_widgets.py
step "WP-14, 15, 17 pages, and frames that draw only a part (AT-GPU-05, 09, 15)" python3 -B tests/wp15_pages.py
step "WP-20, 23 lost devices, and windows (AT-GPU-14, 17)" python3 -B tests/wp23_loss.py
step "WP-24 what a frame costs (AT-GPU-20)" python3 -B tests/wp24_bench.py
step "WP-26 the program of the README" python3 -B tests/wp26_readme.py

echo "[ci] $ran of $count steps passed (part $part/$parts)$( (( has_nikos )) || echo ', without the proofs')"
