NPKRender-GPU -- GPU Rendering Library in Nitpick

The GPU twin of `npkrender-fb`: it draws flat lists of 2D instance records (rectangles, rounded rectangles, shadows, glyph
quads, Slug curves, sprites, layers) on a GPU. The first device is Vulkan, through `npkvulkan`'s supervised driver process.
`npkrender-scene`, the scene layer, sits above this library and `npkrender-fb` and switches between them.

Nothing is implemented yet. The plan is `research/NPKRENDER-GPU-MASTER-BLUEPRINT.md`; `roadmap/PHASE0-CHECKLIST.md` says
where to start; `scripts/verify_seed.sh` checks the Phase-0 seed.
