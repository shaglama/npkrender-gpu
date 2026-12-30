# npkrender-gpu

A 2D renderer for GPUs for the [npkgui](https://github.com/shaglama/npkgui) stack, in [Nitpick](https://github.com/alternative-intelligence-cp/nitpick), without C libraries. It will draw flat lists of 2D primitives, the same that its twin on the CPU draws: rectangles, rounded corners, shadows, glyphs, pictures, blurs and layers.

**Planned.** Nothing here can be used yet. The [execution order](https://github.com/shaglama/npkgui/blob/main/roadmap/EXECUTION-ORDER.md) shows what comes before it.

## What it will do

- Instanced draws of fixed-layout records with a closed set of pipelines, so that nothing is compiled while a frame waits.
- Glyph outlines drawn straight from their curves, sharp at every size.
- Custom shaders of widgets, with a way back to the CPU when the GPU is gone.
- Vulkan first. Other GPU interfaces can become further devices inside this library.

It stands on [npkvulkan](https://github.com/shaglama/npkvulkan) and [npkshader](https://github.com/shaglama/npkshader). [npkrender-scene](https://github.com/shaglama/npkrender-scene) sits above it and [npkrender-fb](https://github.com/shaglama/npkrender-fb), and switches between them.

## What's here

| | |
|---|---|
| [Blueprint](research/NPKRENDER-GPU-MASTER-BLUEPRINT.md) | The design, the interfaces that others rely on, the work packages and their acceptance tests |
| [Phase 0](roadmap/PHASE0-CHECKLIST.md) | Where to begin |
| `src/seed` | Small programs that pin down the riskiest arithmetic of the plan |

`scripts/verify_seed.sh` builds the seed with `npkc`, runs it at `-O0` and `-O2`, and has NIKOS check it where that is installed. It
needs Linux on x86-64 and LLVM 20.1.8.

## License

Apache-2.0. See [LICENSE](LICENSE).
