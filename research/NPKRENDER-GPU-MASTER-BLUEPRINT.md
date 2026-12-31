Model: Fable 5.2 (plan), Opus 5.6 (sections 3 to 7, 2026-12-31)
Date: 2026-12-27
Project: `npkrender-gpu` (GPU 2D Rendering Library in Nitpick: instanced UI primitives drawn on Vulkan through `npkvulkan`, with a seam for later GPU APIs)
Target Repository: `https://github.com/shaglama/npkrender-gpu` (initial commit `3b3d9c0777f4ed105acc4bc93fadd30941bb1994`, `Apache-2.0`)
Companion Repositories: `npkvulkan` (the binding it draws through), `npkrender-fb` (its CPU twin), `npkrender-scene` (the scene layer above both), `npkshader`, `npkvideo`
Mandate: `safety > correctness > performance > all else` (`100% --extra-picky=no-wildx`, no C in this repository, every frame description validated before a byte reaches the driver process, a closed pipeline set with no compile inside a frame, loss reported as a value and never handled here, Z3/`npkprove` + NIKOS `SAFE`)
Scope: `26` Work Packages (`WP-GPU-01..26`), `11` Ports (`PORT-GPU-01..11`), `20` Acceptance Gates (`AT-GPU-01..20`)

# `npkrender-gpu` Master Architecture & Parallel Implementation Blueprint

## 1. Role

**`shaglama/npkrender-gpu`** (`NPKRender-GPU -- GPU Rendering Library in Nitpick`) is the GPU twin of `npkrender-fb`. Each of the two takes a flat, pointer-free list of 2D primitives in physical pixels and produces a frame in a target the display server can show. `npkrender-fb` does it with SIMD tiles on the CPU, in process. This library does it with instanced draws on a GPU, through the supervised driver process of `npkvulkan`.

What this library is:

1. **A renderer of instance records.** Its input is a `GpuFrameDesc` (section 3.1): batches of fixed-layout records (`GpuOpaque`, `GpuRRect`, `GpuShadow`, `GpuGlyph`, `GpuSprite`, `GpuPath`, `GpuSlug`, `GpuCustom`), a layer tree, and a small table of transforms. It owns the shaders that draw them, the closed set of pipelines, the frame's pass order, and the texel pages those draws sample.
2. **The owner of the GPU device for the UI.** One `GpuRenderer` holds one `npkvulkan::VulkanContext`, so one driver process, however many windows and popups it draws. It will lend that context to `npkvideo` for decode batches (section 3.8), because the bridge to the driver has one owner.
3. **The place a second GPU API goes.** Everything that names Vulkan lives under `src/vulkan/`. The public ports name no Vulkan type. A later Metal, Direct3D 12, OpenGL or WebGPU device is a second implementation of the same ports inside this repository (section 3.10), not a new backend of `npkrender-scene`.

What it is not:

- It knows nothing of `SceneIR`, widgets, fonts, glyph caches or damage diffing. `npkrender-scene` lowers its `BatchPlan` to instance records (`WP-RGUI-09`), exactly as it lowers to `FbPrimCmd` for `npkrender-fb` (`WP-RGUI-11`).
- It does not decide which glyph or image sits where in a page, or when a slot may be reused. It stores texels at the coordinates it is given (section 3.5), as `npkrender-fb`'s page store does.
- It never fails over and never retries. A lost device is the error `EGpuLost`; an unusable one is `EGpuUnsupported`. `npkrender-scene`'s `BackendSupervisor` decides what happens next.
- It speaks to no display server. A finished frame is the number of an image in a pool, or already in its window; `npkrender-scene` turns that into its own `PresentBuffer` for the host's `SurfaceTransport`.

---

## 2. Where the Lines Are

The repository was created on 2026-12-27, after the first three review passes, to give the rendering stack the shape its names suggest: two renderers side by side and one scene layer over both.

| Repository | Tier | Owns | Does not own |
| :--- | :---: | :--- | :--- |
| `npkvulkan` | 1 | The binding: the `NPKDRV03` wire and the C driver, handles, TLSF memory, the SPIR-V builder and validator, the hazard tracker and render graph, the command encoder, pipeline and descriptor objects and the pipeline cache file, swapchain and DMA-BUF pool, Vulkan Video. | Any shader, any pipeline set, any notion of a rounded rectangle or a glyph. |
| `npkrender-fb` | 1 | CPU rendering of `FbPrimCmd` and its targets (`wl_shm`, `MIT-SHM`, DRM/KMS, `fbdev`, headless). | Scene structure, caches, failover. |
| `npkrender-gpu` (this) | 1, after `npkvulkan` | GPU rendering of instance records: built-in shaders, the closed pipeline set and its warm-up, the frame's passes, pages, layers and blur, external images, GPU targets. | Scene structure, caches, failover. |
| `npkrender-scene` | 2 | The scene layer: `SceneIR`, `SceneBuilder`, the R-tree batcher, `AssetLedger`, glyph rasterization and the glyph cache, lowering to both renderers, `BackendSupervisor`, `SurfaceTransport`, `GuiRenderer`. | Any pixel kernel, any shader, any Vulkan call. |

Work that the earlier plans placed elsewhere and that is this repository's now. The old ids keep their rows in their own blueprints, marked moved, and are not reused:

| Was | Is | What |
| :--- | :--- | :--- |
| `npkvulkan` `PORT-VK-06`, `WP-VK-13` (`src/spirv/builtin_shaders.npk`) | `PORT-GPU-05`, `WP-GPU-06..09` | The built-in shaders: Slug, SDF rounded rectangle with border and gradient, `erf7` shadow, glyph and sprite quads, blur. |
| `npkvulkan` `WP-VK-27` (`src/encode/dual_source_lcd.npk`) | `WP-GPU-12` | The LCD text blend state and its fallback. The `dualSrcBlend` probe stays in `npkvulkan`'s `DeviceCaps`. |
| `npkvulkan` `WP-VK-19`, the closed built-in pipeline set and its warm-up | `PORT-GPU-06`, `WP-GPU-11` | `npkvulkan` keeps the generic call (`vk_warm_pipelines`); the set is defined here. |
| `npkrender-scene` `WP-RGUI-09` (`vulkan_instancing.npk`), record layouts | `PORT-GPU-02`, `WP-GPU-01` | The instance records. `WP-RGUI-09` remains as the lowering pass that fills them (`gpu_lowering.npk`). |
| `npkrender-scene` `WP-RGUI-10` (`vulkan_backend.npk`), the two-pass graph and blur | `PORT-GPU-08`, `WP-GPU-18`, `WP-GPU-19` | `WP-RGUI-10` remains as a thin `GpuBackend` adapter (`gpu_backend.npk`). |
| `npkrender-scene` `WP-RGUI-35` (Slug dilation and shader sources) | `WP-GPU-09` | The Slug vertex and fragment shaders. The packer (`WP-RGUI-34`) stays with the glyph modules and writes the layout of `PORT-GPU-03`. |
| `npkrender-scene` `WP-RGUI-14` (`future_slots.npk`, deferred) | `WP-GPU-25` (deferred) | Slots for other GPU APIs. |
| `npkrender-scene` `AT-RGUI-10` | `AT-GPU-03` | Record layouts equal the shaders' `Offset` decorations. |

---

## 3. Technical Specification

This section describes what is built. Where the plan of 2026-12-27 said something else, 3.11 says what and why.

### 3.1 Input: `GpuFrameDesc` (`PORT-GPU-02`)

One call draws one frame of one target from one description. The description is plain data; every cross-reference in it is a number.

```text
GpuFrameDesc {
    repaint       RectPx                 what has to be drawn again. The description says what the whole picture is, wherever that is
    clear_color   uint32                 premultiplied, encoded sRGB, 0xAARRGGBB
    layers[]      GpuLayer               layers[0] is the target itself; a child names its parent, and parents come first
    batches[]     GpuBatch               in painter's order within each layer
    slots[] opaques[] rrects[] shadows[] glyphs[] sprites[] paths[] slugs[]      the words of the records, one list for each kind
    customs[]     GpuCustom              widgets with shaders of their own
    params[]      uint8                  their parameters
}

GpuBatch { kind, layer, first, count, scissor, clipped + clip + clip_radii (one rectangle with corners), page_a, page_b, external, custom, child, z, linear, luminance }
GpuLayer { parent, bounds, opacity, blend (17 modes), sigma (backdrop blur, Q26.6), tint }
```

- **Units.** Whole pixels where the scene layer has snapped an edge (`RectPx`), 1/64 pixel (`RectQ6`) elsewhere, both clamped to 262,144 pixels. This library never rounds a position. Matrices are given in fixed point and become `float32` bits in `f32_bits`, which rounds to the nearest: no module here calculates with floating point.
- **Order.** Within a layer `Opaque` batches are drawn first, and hide by depth what is behind them; all others follow in list order. Each record has a `z`, its place in the layer's order, and depth is `(z + 1) / 2^24`.
- **All or nothing** (`WP-GPU-03`). `validate_frame_desc` checks counts, ranges, slots, `z`, the layer tree (parents first, 8 deep at most, each put somewhere once), pages with their formats and the texels each record takes, ramps, outlines, external images, custom pipelines and their parameters, before anything else happens. The first mistake is a `GpuVerdict { why, index }`, the call fails `EGpuRefused`, and the frame stays open for a better description. That is a bug of the caller and no fault of the device.
- **Limits** (`GpuLimits`): 1,048,576 records, 4,096 batches, 64 layers, 1,024 slots, 1,024 pages, 16 targets, 64 custom pipelines, 24 MiB of records and parameters for a frame; 256 widgets with parameters.

### 3.2 Records (`PORT-GPU-02`)

Records are 32-bit words in storage buffers that vertex and fragment shaders read by the instance's number; a quad is four vertices made from `vertex_index`. The callers fill structs with `int64` fields, and `add_opaque`, `add_rrect` and so on write the words.

| Record | Words | What it is |
| :--- | :---: | :--- |
| `GpuOpaque` | 7 | whole pixels, a colour, `z`, slot |
| `GpuRRect` | 25 | box, four radii, four border widths, fill, border colour, `z`, bits (slot, paint, extend), the first texel of the ramp, the gradient's matrix, its focal circle |
| `GpuShadow` | 15 | box, radii, move, spread, sigma, colour, `z`, bits (slot, inset) |
| `GpuGlyph` | 7 | place, texel, size, colour (not premultiplied), `z`, slot |
| `GpuSprite` | 15 | box, part of the picture (16.16 texels, or parts of an external image), radii, tint, `z`, bits (slot, smooth) |
| `GpuPath` | 16 | place, texel and size of coverage in `page_b`, paint, `z`, bits |
| `GpuSlug` | 16 | the outline's box, matrix and move, where its bands and curves are, colour, `z`, bits (slot, even-odd) |
| `GpuSlot` | 8 | a 2 x 2 matrix, a move, an opacity, and whether it only moves by whole pixels |

- **Slots** are applied in the vertex shader; the fragment shader goes back from the pixel to the record's own space with the inverse matrix, which is exact for moves. Edges stay one pixel wide under any scale. Glyphs and coverage are taken texel by texel when the slot moves by whole pixels, and between four texels otherwise.
- **Gradients.** A ramp is 1,024 texels in a row of a `Bgra8Premul` page, the same bytes as `npkrender-fb`'s, and the colour is texel `min(1023, floor(1024 t))` without filtering.
- **Borders** are the ring between the edge and a smaller rectangle, whose corners are ellipses where neighbouring sides differ in width.

`AT-GPU-03` reads the offsets and strides back from the built modules and compares them with these.

### 3.3 Shaders and pipelines (`PORT-GPU-05`, `PORT-GPU-06`)

The shaders are NpkSL (`npkshader`'s language) in `src/vulkan/shaders`: 26 stages and the modules they share. `scripts/shaders.sh` compiles them to `src/vulkan/spirv`, one Nitpick module of SPIR-V words each, which is committed; `--check` proves that both belong together.

| Pipeline | Draws | How it blends |
| :--- | :--- | :--- |
| `Opaque` | `GpuOpaque` | replaces, writes depth |
| `RRect`, `Shadow`, `Sprite`, `Path`, `Video` | the records of these names; `Video` reads the two planes and has the matrix as push constants | over, encoded |
| `Glyph`, `GlyphLight`, `GlyphThree` | glyphs in encoded space, in linear light with one number for each pixel, and with one for each stripe | over; over in light; two sources in light |
| `Slug`, `SlugLight` | outlines from their curves | over, encoded or in light |
| `Layer`, `Blend` | a layer onto its parent; `Blend` computes the 16 other modes from a copy of what is behind | over; replaces |
| `Mask`, `PathMask` | how much is left of a layer: another layer's alpha or luminance, or coverage | takes away |
| `Backdrop`, `Tint`, `Reduce`, `Curve` | the blur behind a layer, the colour instead of it, and the steps of the blur | replaces; over; replaces |

- The set is closed: 19 pipelines, made one for each `gpu_init_step`, and none in a frame. `pipe_needs` says which of five bindings a pipeline pushes: records, slots, two pictures, a sampler. Everything else of a draw is 128 bytes of push constants, the least that every device has.
- Each batch names its pages. There is no table of all images in these shaders, because NpkSL has none; a page is a change of descriptors, not of pipeline.
- **Shaders of widgets** (`WP-GPU-13`): SPIR-V of a `@gui_fragment` becomes a pipeline between frames. Its rectangle is the viewport, its parameters are a block of the frame. `gpu_custom_pipeline_replace` keeps the number, so that descriptions stay good.

### 3.4 Colour, depth and clips

- A target or layer is `B8G8R8A8_UNORM` with a second, `_SRGB` view. Everything but text blends premultiplied, encoded colours through the first one, as `npkrender-fb` does. Text and outlines with `linear` set leave the shader as light and blend through the second view, which decodes and encodes. That is right where what is behind is opaque; elsewhere `linear` stays off, and coverage blends encoded colours, with the green number of the three.
- A change of view ends a pass and begins another on the same image. The planner makes as few as the order allows, and `GpuFrameStats.passes` counts them.
- Without two colours for blending (`GpuCaps.lcd_dual_source`) a page for three stripes gives their mean.
- Depth is `D32_SFLOAT`, cleared to 0 and compared `GREATER_OR_EQUAL`. Only opaque quads write it. Each layer has its own.
- A batch has a scissor and at most one rectangle with corners. Any other clip is a layer with a mask, whose coverage the scene layer has made with the same rasterizer that it uses for `npkrender-fb`. A mask leaves nothing of the layer outside of its scissor.

### 3.5 Pages (`PORT-GPU-07`)

```text
GpuPageFormat   R8Unorm | LcdBgra8 | Bgra8Premul | SlugCurveRgba16i | SlugBandRg16u | Nv12 | P010
gpu_page_create(r, format, width, height)                    -> GpuPageId     nothing is in it
gpu_page_write_rect(r, page, x, y, w, h, bytes, stride)                       there for the next frame that is drawn, also when one has begun
gpu_page_write_plane(r, page, plane, bytes, stride)                           of video
gpu_page_destroy(r, page)                                    -> bool
```

- A photograph is a page like any other. Sides go up to what the device can hold; outlines need rows of 4,096 texels.
- Writes are checked: the rectangle lies in the page, the bytes suffice, and no colour is larger than its alpha.
- A number is a place in a table and how often it was used. What is destroyed is gone for the next description at once, and for the device when no frame needs it. After a loss nothing of the old renderer means anything to the new one, because it counts from `restart_seed`.

### 3.6 One frame (`PORT-GPU-08`)

```text
gpu_begin_frame(r, target)     -> GpuTargetFrame { outcome, age, width, height }
gpu_render_frame(r, desc)      -> GpuFrameResult { outcome, image, drawn, stats }
gpu_cancel_frame(r)
```

1. `gpu_begin_frame` gets an image. `outcome` is `Ready`, or why there is none: `NoFreeImage`, `TimedOut`, `Skipped`, `NeedsResize`, `SurfaceLost`. None of these is an error. `age` counts as `EGL_EXT_buffer_age` does.
2. The caller works out `repaint` from its damage and `age`.
3. `gpu_render_frame` checks the description, plans it (`plan_frame`: the last layer first, one step for each pass, draw and copy), stages the records, and encodes one batch for `npkvulkan`.

**Only a part.** With an aged image, only `repaint` is cleared and drawn. A blur makes that part larger when its reach meets it, because it must not see pixels of an earlier frame that have other things on them; `GpuFrameResult.drawn` is what has changed. `AT-GPU-15` holds every such frame against a full one, byte for byte.

**Layers** are drawn into images of the frame, whose sides are rounded up to 64 pixels, so that a layer that grows a little keeps its image. `npkvulkan`'s graph lets images that don't live at the same time share memory.

**Blur** (`blur_plan.npk`). From a sigma of 4 pixels on it is done with a picture 4 times smaller, from 48 on 16 times: cells of 10 x 10 pixels, a Gaussian curve in each direction with at most 48 taps to a side, and a quadratic B-spline back. Cells lie on the same pixels of the target always, and beyond its edges there is the mirror image. `npkrender-fb` uses three boxes in place of the curve. `GpuQuality.NoBlur` draws `tint` instead; the caller sets it.

**Outlines** follow Lengyel's method. Where a curve only just touches the line through a pixel's middle, the method itself jumps, and one pixel can be some 25 of 255 off; that is known and rare (one pixel in 9 million of the tests).

### 3.7 Targets (`PORT-GPU-10`)

`gpu_target_window` (X11), `gpu_target_dmabuf` (up to four images for Wayland or a screen, with ages, `gpu_target_image`, `gpu_target_submitted`, `gpu_target_released`), `gpu_target_headless`; `gpu_target_resize`, `gpu_target_destroy`, `gpu_target_is_transparent`, `gpu_readback`.

- A window keeps one picture of its own, into which only what has changed is drawn, and which is copied to the image that the X server gives, because those come back empty. `age` is 1 after the first frame.
- `gpu_readback` works for windows and for memory. The images of a pool are the host's to read.
- `GpuCaps.is_software` and `present_is_copy` are for `npkrender-scene`, which then prefers `npkrender-fb`.

### 3.8 External images and the decode relay (`PORT-GPU-09`)

`gpu_external_create`, `gpu_external_set_frame(id, page, color)`, `gpu_external_destroy`. A batch of kind `External` draws what the number shows now: a page of colours, a page of video with its matrix, range and place of colours, or nothing. Its records give parts of the picture instead of texels, so that a frame of another size needs no new description.

**Still to come, with `npkvideo`**: the relay for decoding on the GPU (`gpu_relay_submit`, `gpu_relay_poll`, `gpu_relay_readback_planes`), which lends the one bridge to the driver between frames. It needs `npkvulkan` `WP-VK-31`.

### 3.9 The beginning, loss, and what comes after (`PORT-GPU-11`)

- `gpu_init_begin(desc)` starts the driver and finds a device; `gpu_init_step` makes one thing at a time and says how far it is; `gpu_init` does it all at once.
- Every error of the bridge, a lost device, an answer that can't be true, and any failure in the middle of a frame mean that the renderer is lost: that call and every later one fail `EGpuLost`, without asking the driver. `gpu_fault` and `gpu_fault_text` say why. Only `gpu_shutdown` still does something. Nothing is tried again here.
- Out of memory for one page, target or pipeline is `EGpuOutOfMemory`, and costs only that.
- `GpuInitDesc`: `driver_path`, `cache_dir`, `env` (lines `NAME=value`, or those of this program that matter), `display_dev`, `x11_visual`, `restart_seed`, `limits`, `deadlines` (10 s to start, 30 s for a pipeline, 2 s for any other call, 100 ms for the GPU before it is `TimedOut`).

### 3.10 The device seam (`PORT-GPU-04`)

`trait:GpuDevice` has the granularity of the ports above: pages, pipelines, targets, whole frames from a plan. `VulkanDevice` is its one implementation. Only `src/vulkan` imports `npkvulkan`, but for the names of its errors, which `src/api` passes on because a program's `failsafe` has to name them. The trait will change when a second device arrives (`WP-GPU-25`, parked with Windows and macOS).

### 3.11 What is different from the plan

| Planned | Built | Why |
| :--- | :--- | :--- |
| Shaders assembled by `SpirvBuilder` first, NpkSL later | NpkSL from the start | `npkshader` was done first |
| A table of all images, with a page's number in each record | A batch names its pages, and they are pushed | NpkSL has no arrays of images. A frame has a few dozen batches, and records are shorter |
| A record for external quads; ids of their own for images | Sprites; every picture is a page | Rounded corners and tints for video come for free |
| No record for coverage with a paint | `GpuPath` | A path with a gradient would have needed a layer |
| Masks as fields of a layer | `LayerMask` and `PathMask` batches | More than one, luminance, and the same meaning as `npkrender-fb`'s `PushMask` |
| Dual-Kawase blur, fitted to a sigma | Cells, a Gaussian curve, a B-spline | Any sigma, a true curve, and the same picture as `npkrender-fb` |
| YCbCr samplers | Both planes and a matrix in the shader | One pipeline for every kind of video, on every device |
| Pipelines named by packed keys, one set for each target format | An enum of 19; `B8G8R8A8` only | Nothing else has a use yet |

---

## 4. Repository Layout & Frozen 11-Port Contract (`PORT-GPU-01..11`)

```
npkrender-gpu/
├── LICENSE                                  # Apache-2.0
├── README.md                                # WP-GPU-26: the manual
├── nitpick.toml
├── docs/
│   └── picture.png                          # one frame of this library
├── research/
│   └── NPKRENDER-GPU-MASTER-BLUEPRINT.md    # this blueprint
├── roadmap/
│   ├── PHASE0-CHECKLIST.md
│   ├── MILESTONES.md                        # WP-GPU-26: what each gate has shown
│   └── PERF-BASELINE.md                     # WP-GPU-24: written by tests/wp24_bench.py
├── scripts/
│   ├── build.sh                             # a program at -O0 and -O2, with --extra-picky=no-wildx
│   ├── ci.sh                                # every gate, in parts
│   ├── nikos_gate.py                        # prepares IR for NIKOS and counts what it can't prove
│   ├── shaders.sh                           # src/vulkan/shaders to src/vulkan/spirv
│   ├── verify_nikos.sh                      # one proof
│   └── verify_seed.sh                       # the Phase-0 seed
├── tools/
│   └── files.npk                            # files and arguments, for the test programs
└── src/
    ├── api/
    │   └── gpu_renderer.npk                 # PORT-GPU-11: the file to import
    ├── contracts/
    │   ├── gpu_types.npk                    # PORT-GPU-01: numbers of things, limits, what a device can do, errors, outcomes
    │   ├── gpu_records.npk                  # PORT-GPU-02: the description, its records and their words
    │   └── slug_blob.npk                    # PORT-GPU-03: how outlines lie in their two pages
    ├── device/
    │   ├── future_devices.npk               # WP-GPU-25: deferred
    │   └── gpu_device.npk                   # PORT-GPU-04: trait:GpuDevice
    ├── plan/
    │   ├── blur_plan.npk                    # WP-GPU-19: a blur in numbers
    │   ├── frame_plan.npk                   # WP-GPU-04: the steps of a frame
    │   └── frame_validate.npk               # WP-GPU-03: the check of a description
    ├── seed/
    │   └── npkrender_gpu_seed.npk           # Phase 0
    └── vulkan/                              # the only directory that draws with npkvulkan
        ├── frame_encode.npk                 # PORT-GPU-08: a plan as passes and commands, with layers and blurs
        ├── pages.npk                        # PORT-GPU-07, PORT-GPU-09: pages and external images
        ├── pipelines.npk                    # PORT-GPU-06: the closed set, and shaders of widgets
        ├── targets.npk                      # PORT-GPU-10: windows, pools of images, memory
        ├── vulkan_device.npk                # WP-GPU-20: impl GpuDevice, and what an error means
        ├── shaders/                         # PORT-GPU-05: *_vertex.npksl and *_fragment.npksl, and what they share
        └── spirv/                           # made of them by scripts/shaders.sh
```

| Port ID | Module Path | Exported Contracts | Consumers |
| :--- | :--- | :--- | :--- |
| **`PORT-GPU-01`** | `src/contracts/gpu_types.npk` | `GpuTargetId`, `GpuPageId`, `GpuExternalId`, `GpuCustomId`, `GpuCaps`, `GpuLimits`, `GpuDeadlines`, `GpuQuality`, `GpuApiKind`, `GpuPageFormat`, `GpuVideoColor`, `GpuInitDesc`, `GpuProgress`, `GpuFaultKind`, `GpuCounters`, `RectPx`, `RectQ6`, `GpuDmaBufConstraints`, `GpuDmaBufImage`, `GpuOutcome`, `GpuTargetFrame`, `GpuFrameResult`, `GpuFrameStats`, `EGpuUnsupported`, `EGpuLost`, `EGpuRefused`, `EGpuOutOfMemory` | Every module here, `npkrender-scene` |
| **`PORT-GPU-02`** | `src/contracts/gpu_records.npk` | `GpuFrameDesc`, `GpuBatch`, `GpuLayer`, `GpuBlend`, `GpuSlot`, `GpuPaint`, `GpuOpaque`, `GpuRRect`, `GpuShadow`, `GpuGlyph`, `GpuSprite`, `GpuPath`, `GpuSlug`, `GpuCustom`, `frame_desc`, `clear_desc`, `add_slot`, `set_slot`, `add_opaque`, `add_rrect`, `add_shadow`, `add_glyph`, `add_sprite`, `add_path`, `add_slug`, `add_custom`, `add_params`, `add_layer`, `add_batch`, `f32_bits` | `PORT-GPU-05`, `PORT-GPU-08`, `npkrender-scene` (`WP-RGUI-09`) |
| **`PORT-GPU-03`** | `src/contracts/slug_blob.npk` | `SLUG_ROW_TEXELS`, `SLUG_MOST_BANDS`, `SLUG_MOST_CURVES`, `slug_calc_root_code` | `PORT-GPU-05`, `npkrender-scene` (`WP-RGUI-34` writes this layout) |
| **`PORT-GPU-04`** | `src/device/gpu_device.npk`, `src/plan/frame_validate.npk`, `src/plan/frame_plan.npk` | `GpuDevice`, `validate_frame_desc`, `GpuVerdict`, `GpuRefusal`, `refusal_text`, `FramePlan`, `plan_frame` | `PORT-GPU-11`, `src/vulkan` |
| **`PORT-GPU-05`** | `src/vulkan/shaders`, `src/vulkan/spirv` | 26 stages with an entry called main; their records are those of `PORT-GPU-02` | `PORT-GPU-06`, the tests |
| **`PORT-GPU-06`** | `src/vulkan/pipelines.npk` | `GpuPipe`, `pipe_needs`, `make_next_pipeline`, `glyph_pipe`, `create_custom`, `replace_custom`, `destroy_custom` | `PORT-GPU-08`, `PORT-GPU-11` |
| **`PORT-GPU-07`** | `src/vulkan/pages.npk` | `create_page`, `write_page`, `write_plane`, `destroy_page` | `PORT-GPU-08`, `PORT-GPU-11` |
| **`PORT-GPU-08`** | `src/vulkan/frame_encode.npk` | `encode_frame` | `PORT-GPU-11` |
| **`PORT-GPU-09`** | `src/vulkan/pages.npk` | `create_external`, `set_external`, `destroy_external` | `PORT-GPU-11`; the relay for `npkvideo` is still to come |
| **`PORT-GPU-10`** | `src/vulkan/targets.npk` | `target_for_window`, `target_for_others`, `target_in_memory`, `resize_target`, `destroy_target`, `begin_target`, `present_target`, `read_target` | `PORT-GPU-08`, `PORT-GPU-11` |
| **`PORT-GPU-11`** | `src/api/gpu_renderer.npk` | `GpuRenderer`, `gpu_init`, `gpu_init_begin`, `gpu_init_step`, `gpu_shutdown`, `gpu_caps`, `gpu_set_quality`, `gpu_counters`, `gpu_is_lost`, `gpu_fault`, `gpu_fault_text`, `gpu_next_seed`, `gpu_driver_pid`, `gpu_page_create`, `gpu_page_write_rect`, `gpu_page_write_plane`, `gpu_page_destroy`, `gpu_external_create`, `gpu_external_set_frame`, `gpu_external_destroy`, `gpu_custom_pipeline_create`, `gpu_custom_pipeline_replace`, `gpu_custom_pipeline_destroy`, `gpu_target_window`, `gpu_target_dmabuf`, `gpu_target_headless`, `gpu_target_resize`, `gpu_target_destroy`, `gpu_target_image`, `gpu_target_submitted`, `gpu_target_released`, `gpu_target_is_transparent`, `gpu_begin_frame`, `gpu_render_frame`, `gpu_refusal`, `gpu_cancel_frame`, `gpu_readback` | `npkrender-scene` (`GpuBackend`), tools |

---

## 5. Work Packages (`26`)

| WP ID | Track | Files | What it delivers | Depends On | Gate(s) |
| :--- | :---: | :--- | :--- | :--- | :--- |
| **`WP-GPU-01`** | **Phase 0** | `nitpick.toml`, `src/contracts/gpu_types.npk`, `src/contracts/gpu_records.npk`, `src/contracts/slug_blob.npk` | Types, records and their words, the layout of outlines | — | `AT-GPU-01`, `AT-GPU-02` |
| **`WP-GPU-02`** | **Phase 0** | `scripts/build.sh`, `scripts/verify_seed.sh`, `scripts/verify_nikos.sh`, `scripts/nikos_gate.py`, `scripts/ci.sh`, `tools/files.npk`, `src/seed/npkrender_gpu_seed.npk`, `src/device/gpu_device.npk` | Building, proving, the seed, and the seam | `WP-GPU-01` | `AT-GPU-02`, `AT-GPU-19` |
| **`WP-GPU-03`** | **Plan** | `src/plan/frame_validate.npk` | The check of a description | `WP-GPU-01` | `AT-GPU-05` |
| **`WP-GPU-04`** | **Plan** | `src/plan/frame_plan.npk` | The steps of a frame | `WP-GPU-03` | `AT-GPU-06` |
| **`WP-GPU-05`** | **Plan** | `tests/wp05_plan.{npk,py}` | Both without a GPU | `WP-GPU-04` | `AT-GPU-05`, `AT-GPU-06` |
| **`WP-GPU-06`** | **Shaders** | `src/vulkan/shaders/{base,paint,opaque_vertex,opaque_fragment,rrect_record,rrect_vertex,rrect_fragment,sprite_record,sprite_vertex,sprite_fragment,video_fragment,path_record,path_vertex,path_fragment}.npksl` | Rectangles, gradients, pictures, video, coverage | `WP-GPU-01` | `AT-GPU-03`, `AT-GPU-04` |
| **`WP-GPU-07`** | **Shaders** | `src/vulkan/shaders/{shadow_record,shadow_vertex,shadow_fragment,quad_vertex,layer_fragment,blend_fragment,mask_fragment,path_mask_fragment,picture,reduce_fragment,curve_fragment,backdrop_fragment,tint_fragment,custom_vertex}.npksl` | Shadows, layers, blending, masks, blurs, and the quad of a widget | `WP-GPU-01` | `AT-GPU-03`, `AT-GPU-04` |
| **`WP-GPU-08`** | **Shaders** | `src/vulkan/shaders/{glyph_record,glyph_vertex,glyph_fragment,glyph_three_fragment}.npksl` | Glyphs, in light or not, with one number or three | `WP-GPU-01` | `AT-GPU-03`, `AT-GPU-04`, `AT-GPU-11` |
| **`WP-GPU-09`** | **Shaders** | `src/vulkan/shaders/{slug_record,slug_vertex,slug_fragment}.npksl` | Outlines from their curves | `WP-GPU-01` | `AT-GPU-03`, `AT-GPU-04`, `AT-GPU-10` |
| **`WP-GPU-10`** | **Shaders** | `scripts/shaders.sh`, `src/vulkan/spirv`, `tests/wp10_shaders.py` | SPIR-V of all of them, and that it reads the records where they are | `WP-GPU-06..09` | `AT-GPU-03`, `AT-GPU-04` |
| **`WP-GPU-11`** | **Pipelines** | `src/vulkan/pipelines.npk` | The closed set, a step at a time | `WP-GPU-06..09` | `AT-GPU-08` |
| **`WP-GPU-12`** | **Pipelines** | (in `pipelines.npk`: `glyph_pipe`) | Which pipeline draws glyphs | `WP-GPU-08` | `AT-GPU-11` |
| **`WP-GPU-13`** | **Pipelines** | (in `pipelines.npk`: `create_custom`, `replace_custom`, `destroy_custom`) | Shaders of widgets | `WP-GPU-11` | `AT-GPU-08`, `AT-GPU-12` |
| **`WP-GPU-14`** | **Resources** | `src/vulkan/pages.npk` | Pages | `WP-GPU-02` | `AT-GPU-09` |
| **`WP-GPU-15`** | **Resources** | `tests/wp15_pages.py` | Pages, wrong calls, things that come and go, partial frames | `WP-GPU-14`, `WP-GPU-21` | `AT-GPU-05`, `AT-GPU-09`, `AT-GPU-15` |
| **`WP-GPU-16`** | **Resources** | (in `pages.npk`: external images), `tests/wp16_widgets.py` | External images, done. The decode relay waits for `npkvideo` and `WP-VK-31` | `WP-GPU-14` | `AT-GPU-16` |
| **`WP-GPU-17`** | **Frames** | `src/vulkan/targets.npk` | Windows, pools of images, memory | `WP-GPU-02` | `AT-GPU-14`, `AT-GPU-15` |
| **`WP-GPU-18`** | **Frames** | `src/vulkan/frame_encode.npk` | A plan as commands | `WP-GPU-04`, `WP-GPU-11`, `WP-GPU-14`, `WP-GPU-17` | `AT-GPU-07`, `AT-GPU-08`, `AT-GPU-15` |
| **`WP-GPU-19`** | **Frames** | `src/plan/blur_plan.npk` (and layers in `frame_encode.npk`) | Layers, masks, blurs | `WP-GPU-07`, `WP-GPU-18` | `AT-GPU-12`, `AT-GPU-13` |
| **`WP-GPU-20`** | **Frames** | `src/vulkan/vulkan_device.npk` | `impl GpuDevice`: the beginning, and what an error means | `WP-GPU-11`, `WP-GPU-14`, `WP-GPU-17`, `WP-GPU-18` | `AT-GPU-17`, `AT-GPU-20` |
| **`WP-GPU-21`** | **Integration** | `src/api/gpu_renderer.npk` | The public interface | `WP-GPU-13`, `WP-GPU-16`, `WP-GPU-19`, `WP-GPU-20` | `AT-GPU-17`, `AT-GPU-19` |
| **`WP-GPU-22`** | **Integration** | `tests/wp22_pictures.py` | Random frames against a model | `WP-GPU-21` | `AT-GPU-07`, `AT-GPU-10..13`, `AT-GPU-18` |
| **`WP-GPU-23`** | **Integration** | `tests/wp23_loss.py` | Losses and windows | `WP-GPU-21` | `AT-GPU-14`, `AT-GPU-17` |
| **`WP-GPU-24`** | **Integration** | `tests/wp24_bench.py`, `roadmap/PERF-BASELINE.md` | What a frame costs | `WP-GPU-21` | `AT-GPU-20` |
| **`WP-GPU-25`** | **Deferred** | `src/device/future_devices.npk` | Contracts for Metal, Direct3D 12, OpenGL and WebGPU, with the parked Windows and macOS wave. Not needed for Linux | `WP-GPU-02` | `AT-GPU-19` |
| **`WP-GPU-26`** | **Polish** | `roadmap/MILESTONES.md`, `README.md`, `docs/picture.png`, `tests/wp26_readme.py` | Where it stands, and the manual | `WP-GPU-22..24` | `AT-GPU-01..20` |

---

## 6. Acceptance Gates (`AT-GPU-01..20`)

They run on Mesa's `lavapipe`, which CI has. A run on a GPU is still to be made. What each has shown is in [MILESTONES.md](../roadmap/MILESTONES.md).

1. **`AT-GPU-01` (Build)**: every module compiles with `--extra-picky=no-wildx`, and the repository contains no C.
2. **`AT-GPU-02` (Seed and contracts)**: the seed exits 0 at `-O0` and `-O2` and is proven by NIKOS; the words of every record are those a second implementation gives.
3. **`AT-GPU-03` (Records are what the shaders read)**: offsets and strides in the built modules equal those of `gpu_records.npk`, and no buffer can be written to.
4. **`AT-GPU-04` (Shaders)**: the committed SPIR-V is what the sources give, byte for byte, and `spirv-val --target-env vulkan1.3` takes it.
5. **`AT-GPU-05` (All or nothing)**: at least 40 descriptions with one mistake each are refused with the right reason and place; nothing has been drawn, and the frame is there for the next one.
6. **`AT-GPU-06` (Plans)**: plans of random descriptions, played through by a model, have every batch once, in its order and its scissor; passes change only where blending does; the same steps at `-O0` and `-O2`.
7. **`AT-GPU-07` (Depth changes no pixel)**: opaque quads drawn first, with depth, give the same bytes as the painter's order.
8. **`AT-GPU-08` (Nothing is made in a frame)**: over 1,000 frames the driver makes no pipeline, set, memory or image once each kind of layer has been seen.
9. **`AT-GPU-09` (Pages)**: random writes read back as a model in memory says, up to 4,096 x 4,096; numbers of things that are gone are refused; 50 rounds leave nothing behind.
10. **`AT-GPU-10` (Outlines)**: shapes at random sizes and angles within 3 of 255 of the method in double precision, but for pixels that a curve only just touches.
11. **`AT-GPU-11` (Text)**: glyphs in light, with one number or three, and encoded, within 2 of 255 of the formulas.
12. **`AT-GPU-12` (Clips, layers, widgets)**: a rounded clip and a layer with the same shape as its mask agree within 1; layers in layers with every way to blend are within 4 of the model; a widget's shader draws its formula, is replaced, and is refused when it is gone.
13. **`AT-GPU-13` (Blur)**: every sigma from 0.5 to 256 pixels has a PSNR of 45 dB or more against a true Gaussian curve; `NoBlur` draws the colour.
14. **`AT-GPU-14` (Targets)**: what an X server has in a window is what was drawn; a window that goes first is `SurfaceLost` and costs only its target; a pool has at most four images, whose ages are right.
15. **`AT-GPU-15` (Only a part)**: frames that draw only what has changed, with images up to three frames old and through changes of size, are byte for byte what drawing everything gives.
16. **`AT-GPU-16` (External images)**: 8 and 10 bits, every matrix, range and place of colours within 3 of 255 of ITU's formulas; nothing draws nothing. The relay's part waits for `npkvideo`.
17. **`AT-GPU-17` (Loss)**: each planted fault is `EGpuLost` with the right reason; later calls fail without asking the driver; the next renderer draws the same bytes, refuses every number of the one before, and no file stays open.
18. **`AT-GPU-18` (Validation)**: Khronos' layer has no error and no warning for any of the tests, after a check that it is there.
19. **`AT-GPU-19` (Boundaries)**: only `src/vulkan` imports `npkvulkan`, but for the names of errors; no file imports `npkrender-scene`, `npkrender-fb` or `npkgui`; nothing under `src` calculates with floating point.
20. **`AT-GPU-20` (Costs)**: for the editor's window the program's own time in `gpu_render_frame` is below 0.3 ms, on the machine and with the numbers of [PERF-BASELINE.md](../roadmap/PERF-BASELINE.md).

---

## 7. The Phase-0 Seed

`src/seed/npkrender_gpu_seed.npk` pinned down eight small rules before there was any code, and is still built, run at `-O0` and `-O2`, and proven by NIKOS (105 checks, 0 errors, 0 warnings) with every change. What became of them:

| Rule | Now |
| :--- | :--- |
| Depth from the order: `z + 1`, exact up to 2^24 | `on_target` in `base.npksl` |
| A scissor that Vulkan takes | `common_pixels` in the planner: areas only ever get smaller |
| Bands of rows for large uploads | `npkvulkan`'s uploads |
| Which way text blends | `glyph_pipe` |
| A key for each pipeline | An enum, `GpuPipe` |
| When a place can be used again | `npkvulkan`'s timeline |
| When old pixels stay | `gpu_frame_keeps_old_pixels` in `frame_plan.npk`, now for any part and not only for smaller ones |
| Which roots of a curve count | `slug_calc_root_code` in `slug_blob.npk`, and the same in `slug_fragment.npksl` |
