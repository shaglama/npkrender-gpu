Model: Fable 5.2
Date: 2026-12-27

# `shaglama/npkrender-gpu` Phase-0 Bootstrap Checklist

- **Upstream Repository**: `https://github.com/shaglama/npkrender-gpu` (skeleton commit `3b3d9c0777f4ed105acc4bc93fadd30941bb1994`)
- **Ecosystem Build Tier**: `Tier 1`, after `npkvulkan` (Linux-only)
- **Scope**: `26` Work Packages | `11` Frozen Interface Ports | `20` Acceptance Gates

## Included Blueprints
- `research/NPKRENDER-GPU-MASTER-BLUEPRINT.md`

## Phase-0 Seeds

Each seed compiles with `npkc --extra-picky=no-wildx`, links and exits `0` at `-O0` and `-O2`. A NIKOS pass covers the calls the seed's harness makes with its fixed arguments; it does not cover every input or Nitpick's own traps (`IntOverflow`, `ShiftRange`, ...). See the header of `scripts/verify_seed.sh`.

- `src/seed/npkrender_gpu_seed.npk`: NIKOS `0` errors, `0` warnings (`105` checks: `72` `Ok`, `33` `Unreachable`)

## Where This Repository Came From

It was created on 2026-12-27, after the third review pass, as the GPU twin of `npkrender-fb`. Section 2 of the blueprint lists the work that moved here from `npkvulkan` (`PORT-VK-06`, `WP-VK-13`, `WP-VK-27`, the built-in pipeline set of `WP-VK-19`) and from `npkrender-scene` (the record layouts of `WP-RGUI-09`, the pass graph of `WP-RGUI-10`, `WP-RGUI-14`, `WP-RGUI-35`, `AT-RGUI-10`). Those ids keep their rows where they were, marked moved.

## What Can Start Before `npkvulkan` Is Built

Phase 0 (`WP-GPU-01..02`) and Track A (`WP-GPU-03..05`: validation and the frame planner) import nothing from `npkvulkan`. The shader modules (`WP-GPU-06..09`) need only `npkvulkan`'s `SpirvBuilder` and validator (`WP-VK-11`, `WP-VK-12`).

## Open Requests to Nitpick

The plan works without these; each one removes a limit named in the blueprint.

- A library cannot start a thread: a thread is started by the scope that owns it (`D-181`). Bring-up is therefore stepwise on the caller's thread (blueprint section 3.9).
- `nbridge`'s bridge has one owner and one call in flight, so decode work for `npkvideo` is relayed through this library between frames (blueprint section 3.8).

## Quick Verification Command
```bash
./scripts/verify_seed.sh                  # skips NIKOS, out loud, when it is not installed
./scripts/verify_seed.sh --require-nikos  # CI and before landing
```
