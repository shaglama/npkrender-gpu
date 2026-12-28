Model: Fable 5.2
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

1. **A renderer of instance records.** Its input is a `GpuFrameDesc` (section 3.1): batches of fixed-layout records (`GpuOpaqueQuad`, `GpuSdfRRect`, `GpuBoxShadow`, `GpuGlyphQuad`, `GpuSpriteQuad`, `GpuSlugGlyph`, `GpuExternalQuad`, `GpuCustomQuad`), a layer tree, and a small table of transforms. It owns the shaders that draw them, the closed set of pipelines, the frame's pass order, and the texel pages those draws sample.
2. **The owner of the GPU device for the UI.** One `GpuRenderer` holds one `npkvulkan::VulkanContext`, so one driver process, however many windows and popups it draws. It lends that context to `npkvideo` for decode batches (section 3.8), because the bridge to the driver has one owner.
3. **The place a second GPU API goes.** Everything that names Vulkan lives under `src/vulkan/`. The public ports name no Vulkan type. A later Metal, Direct3D 12, OpenGL or WebGPU device is a second implementation of the same ports inside this repository (section 3.10), not a new backend of `npkrender-scene`.

What it is not:

- It knows nothing of `SceneIR`, widgets, fonts, glyph caches or damage diffing. `npkrender-scene` lowers its `BatchPlan` to instance records (`WP-RGUI-09`), exactly as it lowers to `FbPrimCmd` for `npkrender-fb` (`WP-RGUI-11`).
- It does not decide which glyph or image sits where in a page, or when a slot may be reused. It stores texels at the coordinates it is given (section 3.5), as `npkrender-fb`'s page store does.
- It never fails over and never retries. A lost device is the error `EGpuLost`; an unusable one is `EGpuUnsupported`. `npkrender-scene`'s `BackendSupervisor` decides what happens next.
- It speaks to no display server. A finished frame is a `GpuPresentBuffer` value that `npkrender-scene` turns into its own `PresentBuffer` for the host's `SurfaceTransport`.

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
| `npkvulkan` `PORT-VK-06`, `WP-VK-13` (`src/spirv/builtin_shaders.npk`) | `PORT-GPU-05`, `WP-GPU-06..09` | The built-in shaders: Slug, SDF rounded rectangle with border and gradient, `erf7` shadow, glyph and sprite quads, dual-Kawase blur. |
| `npkvulkan` `WP-VK-27` (`src/encode/dual_source_lcd.npk`) | `WP-GPU-12` | The LCD text blend state and its fallback. The `dualSrcBlend` probe stays in `npkvulkan`'s `DeviceCaps`. |
| `npkvulkan` `WP-VK-19`, the closed built-in pipeline set and its warm-up | `PORT-GPU-06`, `WP-GPU-11` | `npkvulkan` keeps the generic call (`vk_warm_pipelines`); the set is defined here. |
| `npkrender-scene` `WP-RGUI-09` (`vulkan_instancing.npk`), record layouts | `PORT-GPU-02`, `WP-GPU-01` | The instance records. `WP-RGUI-09` remains as the lowering pass that fills them (`gpu_lowering.npk`). |
| `npkrender-scene` `WP-RGUI-10` (`vulkan_backend.npk`), the two-pass graph and blur | `PORT-GPU-08`, `WP-GPU-18`, `WP-GPU-19` | `WP-RGUI-10` remains as a thin `GpuBackend` adapter (`gpu_backend.npk`). |
| `npkrender-scene` `WP-RGUI-35` (Slug dilation and shader sources) | `WP-GPU-09` | The Slug vertex and fragment shaders. The packer (`WP-RGUI-34`) stays with the glyph modules and writes the layout of `PORT-GPU-03`. |
| `npkrender-scene` `WP-RGUI-14` (`future_slots.npk`, deferred) | `WP-GPU-25` (deferred) | Slots for other GPU APIs. |
| `npkrender-scene` `AT-RGUI-10` | `AT-GPU-03` | Record layouts equal the shaders' `Offset` decorations. |

---

## 3. Technical Specification

### 3.1 Input: `GpuFrameDesc` (`PORT-GPU-02`)

One call draws one frame of one target from one description. The description is plain data: slices of records and tables, with every cross-reference an index.

```text
GpuFrameDesc {
    target        GpuTargetId
    repaint       RectPx                 the rectangle to redraw: the union of this frame's damage and, for an aged image, of the
                                         frames it missed (the caller computes it from GpuTargetFrame.age)
    clear_color   uint32                 premultiplied encoded sRGB; used wherever the repaint rectangle is not covered
    layers[]      GpuLayer               layers[0] is the target itself; a child names its parent, and parents come first
    batches[]     GpuBatch               in painter's order within each layer
    opaque[] sdf[] shadow[] glyph[] sprite[] slug[] external[] custom[]     one record array per kind
    slots[]       GpuSlot                transform and opacity table, indexed by a record's slot field; slot 0 is the identity
    custom_params uint8[]                parameter blocks of custom pipelines, referenced by (offset, length)
}

GpuBatch { kind, layer, first, count, scissor: RectPx, clip_rr (rect_q6[4], radii_q6[4]; all zero when unused),
           page_a, page_b (GpuPageId; the Slug curve and band pages, or unused), text_blend, custom_pipeline, child_layer }
GpuLayer { parent, bounds: RectPx, opacity_u8, blend, mask_page, mask_origin_px[2], backdrop_sigma_q6, backdrop_tint }
```

Rules:

- **Units.** All geometry is in physical pixels of the target: whole pixels (`int32`, suffix `_px`) where the scene layer has snapped an edge, and `1/64` pixel (`int32`, suffix `_q6`) elsewhere. The vertex shader converts with `float(v) * (1.0 / 64.0)`, which is exact below `2^24` (`262,144 px`). `npkrender-scene`'s `snap_physical_span_120` has already run: this library never rounds a position.
- **Order.** Within a layer, batches of kind `OpaqueQuad` are drawn first, front to back, and all other batches then, in list order, back to front. The scene layer's batcher (`PORT-RGUI-04`) has already made that list order a valid painter's order. A batch of kind `LayerComposite` draws a child layer into its parent at that point of the order.
- **Validation is all or nothing** (`WP-GPU-03`). Before any wire call, `validate_frame_desc` checks every count against `GpuLimits`, every `first + count` against its array, every slot, parameter and layer index, that the layer list is a tree with parents first and depth at most `8`, that every page and image id is live and of the format its use requires, that every scissor lies inside its layer, and that every record's `z` is below `2^24 - 1`. A description that fails is refused with `EGpuRefused` and has changed nothing. A refusal is a bug in the caller, not a device fault, and the supervisor does not count it as one.
- **Limits** (`GpuLimits`, set at `gpu_init`): `max_instances = 1,048,576` per frame over all kinds, `max_batches = 4,096`, `max_layers = 64`, `max_slots = 1,024`, `max_pages = 64`, `max_images = 1,024`, `max_targets = 16`, `max_custom_pipelines = 64`, `max_frame_bytes = 24 MiB` (records, the slot table and parameters of one frame together; it must fit the driver's staging partition).

### 3.2 Instance records (`PORT-GPU-02`)

Each record array is copied into the frame's upload ring and read by the vertex shader as a read-only storage buffer indexed with `instance_index`. A quad is four vertices of a triangle strip generated from `vertex_index`; there are no vertex or index buffers. Layout rules: scalar block layout, fields of `int32`, `uint32` and `float32` only (16-bit fields in a storage buffer need the optional `storageBuffer16BitAccess`), every record a multiple of `4` bytes with no implicit padding, every block decorated `NonWritable` (a vertex stage may not store to a buffer without `vertexPipelineStoresAndAtomics`).

| Record | Bytes | Fields |
| :--- | :---: | :--- |
| `GpuOpaqueQuad` | `24` | `rect_px[4]` (whole pixels), `color`, `z` |
| `GpuSdfRRect` | `104` | `rect_q6[4]`, `radii_q6[4]`, `border_q6[4]` (top, right, bottom, left), `fill`, `border_color`, `z`, `bits` (slot, paint kind `Solid` / `Linear` / `Radial` / `Conic`, extend mode, ring only), `ramp_page`, `ramp_xy` (the first texel of the gradient's ramp row), `grad_m[6]` (`float32`: the affine map from pixel to gradient space), `grad_focal[2]` (`float32`: focal offset and focal radius of a two-circle radial gradient) |
| `GpuBoxShadow` | `60` | `box_q6[4]`, `radii_q6[4]`, `offset_q6[2]`, `spread_q6`, `sigma_q6`, `color`, `z`, `bits` (slot, inset) |
| `GpuGlyphQuad` | `32` | `x_px`, `y_px`, `uv_xy`, `uv_wh` (texel rectangle in the page, two `16`-bit halves each), `color`, `z`, `bits` (slot), `page` |
| `GpuSpriteQuad` | `64` | `dst_q6[4]`, `uv_q16[4]` (source rectangle in texels), `radii_q6[4]`, `tint`, `z`, `bits` (slot, filter `Nearest` / `Bilinear`), `image` |
| `GpuSlugGlyph` | `64` | `bbox_em[4]` (the glyph's box in font units), `m[4]` (`float32`: font units to pixels, including any rotation), `origin_q6[2]`, `band_xy`, `band_counts`, `curve_base`, `color`, `z`, `bits` (slot) |
| `GpuExternalQuad` | `40` | `dst_q6[4]`, `uv_q16[4]`, `z`, `bits` (slot, external image index) |
| `GpuCustomQuad` | `32` | `dst_q6[4]`, `z`, `bits` (slot), `param_off`, `param_len` |
| `GpuSlot` | `32` | `m[4]`, `t[2]` (`float32`: a `2 x 2` matrix and a translation in pixels), `opacity` (`float32`), reserved word |

- `color`, `fill`, `border_color` and `tint` are premultiplied encoded-sRGB `BGRA8` in one `uint32`, the byte order `npkrender-fb` blends. The exception is `color` of a coverage batch (`GpuGlyphQuad` on an `R8Unorm` or LCD page, `GpuSlugGlyph`): straight alpha, because the shader multiplies by coverage in linear light.
- `z` is the primitive's draw order within its layer. Depth is `gpu_depth24_from_z(z) / 2^24` (section 3.4).
- **Slots.** A record's `slot` selects a `GpuSlot`; the vertex shader applies its affine map about the target origin and the fragment shader multiplies by its opacity. `npkrender-scene` evaluates `TimedTransform` kinds for `now_ns` and stores caller-set `Slot` values into this table, so scrolling a pane or blinking a caret changes `32` bytes and the record arrays of the frame before are valid again, byte for byte. The scene layer stores whole-pixel translations for content that must stay sharp.
- **Gradients.** A gradient's colours come from a ramp: `1,024` texels in one row of a `Bgra8Premul` page. The fragment shader computes `t` from `grad_m` (and `grad_focal` for a two-circle radial gradient, `atan` for a conic one), applies the extend mode, and fetches texel `min(1023, floor(t * 1024))` with no filtering. The row holds the same bytes as `npkrender-fb`'s ramp table for that gradient (the rule is a row of the parity matrix, and `npkrender-scene` fills both from one builder), so the two renderers differ only in the rounding of `t`. Filtering is not used: it would soften a hard stop over a texel of the ramp, which on a long gradient is a visible fraction of a pixel on one renderer and not the other. Any number of stops costs the same.
- **Underlines and paths** need no record of their own: the scene layer lowers solid, dashed and dotted underlines to `GpuSdfRRect`s, and wavy underlines and `VectorPathCmd`s to Slug blobs or to coverage in an `R8Unorm` page, the same decomposition it gives `npkrender-fb`.

`WP-GPU-01` fixes the field offsets. `AT-GPU-03` compares every offset and size with the `Offset` and `ArrayStride` decorations of the built shader modules, so the two cannot drift.

### 3.3 Shaders and the closed pipeline set (`PORT-GPU-05`, `PORT-GPU-06`)

**Shaders.** Each built-in shader is SPIR-V 1.6 assembled at build time by a Nitpick module of this repository with `npkvulkan`'s `SpirvBuilder` (`PORT-VK-05`), then passed through `validate_spirv_module` like any other module. No C++ shader toolchain is involved. When `npkshaderc` exists and Wave F1's `PORT-F1I-01` lands, each module is replaced by a `.npksl` source and its generated `*_spv.npk`, one shader at a time, under the same gates. The modules:

| Module | Draws | Formula |
| :--- | :--- | :--- |
| `shaders_quad.npk` | `OpaqueQuad`; `SdfRRect` with per-side border and gradient; `SpriteQuad` and colour glyphs with an optional rounded clip of their own; `ExternalQuad` (RGBA, and YCbCr through an immutable sampler or the two-plane matrix fallback of `npkvulkan` `WP-VK-32`) | `q = abs(p) - half + r; d = min(max(q.x, q.y), 0) + length(max(q, 0)) - r; coverage = clamp(0.5 - d, 0, 1)` |
| `shaders_shadow_blur.npk` | `BoxShadow`; dual-Kawase downsample and upsample; `LayerComposite` with opacity, blend mode and an optional `R8Unorm` mask | Raph Levien `erf7`: `y = 1.1283791671 * x; yy = y*y; v = y + (0.24295 + (0.03395 + 0.0104*yy)*yy)*(y*yy); v * inversesqrt(1 + v*v)`, with a 4-tap quadrature in Y |
| `shaders_text.npk` | `GlyphQuad` from an `R8Unorm` page (one coverage value), from an LCD page with dual-source output (three), and from an LCD page averaged to one value | Section 3.4, text |
| `shaders_slug.npk` | `SlugGlyph`: the vertex stage dilates the glyph box by `0.5 px` in screen space using `m`; the fragment stage counts ray and curve crossings over the horizontal and vertical bands | The `EricLengyel/Slug` reference shader (MIT), with integer texel fetches scaled in the shader; root code `(0x2E74 >> shift) & 0x0101` (the seed's `slug_calc_root_code`) |

The formulas are the left column of the parity matrix in `NPKRENDER-INTEGRATION-BLUEPRINT.md` section 3.2, which is the contract between this library and `npkrender-fb`. A change to a formula here is a change to that matrix and to `npkrender-fb`'s kernel in the same commit series.

**Pipelines.** The set is closed: one pipeline per key `gpu_pack_pipeline_key(kind, blend, target_format, has_depth)` that the renderer can ever need, about two dozen for one target format. `pipelines.npk` lists them as constant `GraphicsPipelineDesc` records.

- No pipeline of the set is created inside a frame. `gpu_init_step` creates them one per call through `npkvulkan`'s `vk_warm_pipelines`, between frames, so no single call holds the caller's thread for longer than one compile (section 3.9). The disk pipeline cache of `npkvulkan` makes every start but the first a matter of milliseconds.
- A target of a format the set was not warmed for (a `10`-bit scanout, for instance) is refused at `gpu_target_create` with `EGpuUnsupported` until `gpu_warm_format` has run for it, again outside any frame.
- **Custom pipelines** (`WP-GPU-13`). A `@gui_fragment` shader bundle from `npkshader` becomes a pipeline through `gpu_custom_pipeline_create`, an explicit call outside any frame that costs one compile. Until it has returned, and after a loss, the caller draws the widget's fallback: on the GPU path a sprite of the page its CPU kernel filled. Replacing the bundle of a live pipeline (shader hot reload) creates the new pipeline first and retires the old one by the rule of section 3.5. A bundle with `scalar` layout is refused on a device without `scalarBlockLayout`; `npkvulkan` accepts no such device today, so the check is a guard for a later device.

### 3.4 Colour, depth and clips

**Two views of one image.** A target or layer image is `B8G8R8A8_UNORM` with a second, `B8G8R8A8_SRGB` view (`MUTABLE_FORMAT` with a format list; `VK_KHR_swapchain_mutable_format` on an X11 swapchain).

- Rectangles, borders, gradients, shadows, sprites, colour glyphs, layers and external images are premultiplied encoded-sRGB and blend `SrcOver` through the `UNORM` view: `out = src + dst * (1 - src.a)` on the stored bytes, which is `npkrender-fb`'s `div255_round` compositor to within `1/255`.
- Coverage (`R8Unorm` and LCD glyph pages, Slug) blends in linear light through the `SRGB` view. The shader decodes the straight-alpha foreground with the exact piecewise sRGB function, multiplies by `a * coverage`, and the attachment encodes the result and decodes the destination. With dual-source blending the shader writes the colour to index `0` and the three per-channel alphas to index `1`, and the blend is `ONE, ONE_MINUS_SRC1_COLOR`. `gpu_select_text_blend` (seed) picks the state: `LinearCoverage` for an `R8Unorm` page, `DualSrcLcd` for an LCD page on a device with `dualSrcBlend`, `LcdAsGrey` otherwise (the three values averaged, a defensive path: `npkrender-scene`'s `select_glyph_encoding` does not choose LCD pages when `GpuCaps.lcd_dual_source` is false).
- A change of view ends the rendering scope and begins another on the same image with `loadOp = LOAD`. The frame planner (`WP-GPU-04`) counts these switches and reports them in `GpuFrameStats.scope_switches`; the scene layer's batcher keeps them few by grouping coverage batches.

**Depth.** Every pass that draws records has a depth attachment: `D32_SFLOAT`, else `X8_D24_UNORM_PACK32` (Vulkan requires one of the two). It is cleared to `0` over the repaint rectangle and compared `GREATER_OR_EQUAL`. A record's depth is `gpu_depth24_from_z(z) / 2^24` (seed), which both formats hold exactly. Opaque quads write depth; every other kind tests without writing, so anything behind an opaque quad that was drawn later costs no fragment shading. Blur and composite-only passes use pipelines created without a depth format, since a pipeline's depth format must match the pass it is bound in. Each layer has its own depth attachment from the transient pool, so an opaque quad inside a layer never hides anything outside it.

**Clips.** A batch always has a scissor, pre-intersected by the scene layer and clamped by `gpu_scissor_clamp` (seed); a batch whose scissor is empty is dropped by the planner. A batch may also carry one rounded rectangle (`clip_rr`), which every colour fragment shader multiplies into its coverage with the SDF of section 3.3. Anything else (a path clip, two rounded clips whose intersection is not a rounded rectangle) arrives as a layer with a mask: an `R8Unorm` page region whose coverage the scene layer produced with the same rasterizer it uses for `npkrender-fb`, so a clipped edge is identical on both renderers. Opaque quads are emitted only under rectangular clips (`npkrender-scene` section 3.1), so the opaque pipeline needs the scissor alone.

### 3.5 Pages and images (`PORT-GPU-07`)

A page is a 2D image the caller fills by rectangles and names in records. The calls mirror `npkrender-fb`'s (`fb_page_create`, `fb_page_write_rect`, `fb_page_destroy`), so `npkrender-scene`'s one glyph cache drives both renderers with the same sequence.

```text
GpuPageFormat   R8Unorm | LcdBgra8 | Bgra8Premul | SlugCurveRgba16i | SlugBandRg16u
gpu_page_create(r, format, width, height)                    -> GpuPageId     generation-counted; at most GpuLimits.max_pages
gpu_page_write_rect(r, page, x, y, w, h, bytes, stride)      -> NIL           staged now, visible to the next frame drawn
gpu_page_destroy(r, page)                                    -> NIL
gpu_image_create(r, width, height, bytes, stride)            -> GpuImageId    a standalone Bgra8Premul image (a photo, a canvas)
gpu_image_write_rect(r, image, x, y, w, h, bytes, stride)    -> NIL
gpu_image_destroy(r, image)                                  -> NIL
```

- **Formats.** `R8Unorm`, `LcdBgra8` and `Bgra8Premul` pages are at most `4096 x 4096` (`2048 x 2048` by default, which every Vulkan 1.3 device can hold), sampled through the bindless array of `npkvulkan`'s set `1`. Slug pages are `4096` texels wide: a curve page of `R16G16B16A16_SINT` texels and a band page of `R16G16_UINT` texels, whose contents are the layout of `PORT-GPU-03`. Integer formats cannot share the float sampled-image array, so a Slug batch names one curve page and one band page (`page_a`, `page_b`) and they are bound through the push set.
- **Writes** are checked (`x + w <= width`, `y + h <= height`, `stride >= w * bytes per texel`, `bytes.len` covers the rectangle; a `Bgra8Premul` write is checked for `c <= a`) and staged through `npkvulkan`'s `vk_upload_image_region`. A rectangle larger than the staging partition is split into bands of whole rows (`gpu_upload_band_rows`, `gpu_upload_band_count` in the seed). The planner orders every upload before the first draw of the frame that could sample it. A write that fails for lack of device memory is `EGpuOutOfMemory` and costs only that call.
- **Retirement.** `gpu_page_destroy` bumps the page's generation at once, so a later record that names the old id is refused, and returns the image and its bindless slot to the device only when `gpu_slot_can_recycle(completed_timeline, retire_timeline)` holds (seed): the GPU has finished every frame that could read it. Images, custom pipelines and retired target images follow the same rule.
- **After a loss** every page and image is gone. The ids of the lost renderer never match the new one, because `GpuInitDesc.restart_seed` starts its generations higher. The caller writes its pages again; `npkrender-scene`'s `AssetLedger` and glyph cache hold the bytes for exactly this.
- **Promotion preload.** Writing every page a retained scene needs can be tens of megabytes. Page writes are ordinary calls that need no frame, so the supervisor spreads them over the frames before it promotes to this renderer.

### 3.6 One frame (`PORT-GPU-08`)

```text
gpu_begin_frame(r, target)            -> GpuTargetFrame { outcome, age, width, height }
gpu_render_frame(r, desc)             -> GpuFrameOutcome
gpu_cancel_frame(r, target)           -> NIL        the caller has nothing to draw after all; the image goes back unused
```

1. `gpu_begin_frame` acquires an image (`vk_begin_frame`). `outcome` is `Ready`, or a reason nothing can be drawn: `NoFreeImage`, `TimedOut`, `Occluded` (a `0 x 0` or occluded window), `NeedsResize`, `SurfaceLost`. None of these is an error, and none costs a fault. `age` is `0` for an image with no usable contents and otherwise counts as `EGL_EXT_buffer_age` does.
2. The caller computes `repaint` from its damage history and `age`, and builds or reuses its description.
3. `gpu_render_frame` validates the description (section 3.1), plans it (`plan_frame`: layers leaf first, scope switches, the upload list, the render area), stages the record arrays, the slot table and globals into the upload ring, and encodes one batch for `npkvulkan`: uploads, then for each layer from the leaves up its opaque batches front to back and its other batches in order, blur passes where a layer asks for them, the composite of each child into its parent, and the target's present transition. One `vk_submit_and_present` carries it: one wire round trip per frame.
4. `GpuFrameOutcome` is `Presented { buffer: GpuPresentBuffer }` or one of the non-error reasons of step 1 (a present can also answer `NeedsResize`). `GpuPresentBuffer` is `DmaBuf { image_index }`, `PresentedByDevice` (an X11 swapchain) or `Readback` (headless).

**Partial redraw.** `gpu_frame_keeps_old_pixels(age, repaint, target)` (seed) decides the load operation: with an aged image and a repaint rectangle smaller than the target, colour is loaded and the render area, the depth clear and every scissor are cut to the rectangle; otherwise the whole target is cleared and drawn. A single rectangle is used, not a list: a GPU draws a bounding box of two small damages faster than it switches scissors. There is no `ScrollRect` on this renderer: scrolled content moves by its slot and is redrawn.

**Layers and blur** (`WP-GPU-19`). A layer renders into a transient image of its bounds, allocated from `npkvulkan`'s render graph, which aliases the memory of layers that do not overlap in time, so steady-state frames create no image. `backdrop_sigma_q6 > 0` copies the parent's pixels under the layer, runs a dual-Kawase chain whose level count and offsets are chosen from sigma (table in `layers_blur.npk`, fitted to a Gaussian of that sigma), and composites the result under the layer's own content. `npkrender-fb` blurs with a three-pass box filter, so the two renderers agree on a blurred backdrop only approximately (`AT-GPU-13`), and the cross-renderer parity scenes exclude it. `GpuQuality::NoBlur` draws `backdrop_tint` in place of the blur, as `FbQuality::NoBlur` does. The caller sets the quality; this library never changes it.

**Statistics.** Every outcome carries `GpuFrameStats`: `validate_ns`, `encode_ns`, `wire_ns`, the driver's own reported execution time, `draw_calls`, `scope_switches`, `instance_bytes`, `uploaded_bytes`, `layers`. They feed `npkrender-scene`'s `FrameStats`.

### 3.7 Targets and presentation (`PORT-GPU-10`)

```text
GpuTargetDesc   X11 { window_xid, width, height, transparent }
              | DmaBufPool { constraints: GpuDmaBufConstraints, width, height }      Wayland and KMS
              | Headless { width, height }
gpu_target_create(r, desc) -> GpuTargetId     gpu_target_resize(r, t, width, height)     gpu_target_destroy(r, t)
gpu_target_image(r, t, index)      -> GpuDmaBufImage      fd, fourcc, modifier, size, planes: the host builds its wl_buffer or framebuffer once
gpu_target_submitted(r, t, index)  -> NIL                 the host committed or flipped to it
gpu_target_released(r, t, index)   -> NIL                 wl_buffer.release, or the flip that replaced it
gpu_readback(r, t, out_bgra8)      -> NIL                 headless targets, and screenshots of any target
```

- **DMA-BUF pool** (Wayland, KMS): `npkvulkan`'s `DmaBufSwapPool` unchanged: at most `4` images created on demand, host-owned busy state, real buffer ages, modifier negotiation from the constraints the host read from the compositor, completion by an attached sync file or a bounded wait. On KMS, `npkrender-scene` hands each image to `npkrender-fb`'s `DrmKmsTarget` (`fb_drm_import_dmabuf`, `fb_drm_present_imported`); this library imports neither.
- **X11 swapchain.** An acquired swapchain image has undefined contents, which would force a full redraw of every frame. The X11 target therefore keeps one retained colour image of the window's size, draws each frame into it with partial redraw, and copies it to the acquired image before presenting (the damage rectangle is passed through `VK_KHR_incremental_present` where the device has it). `age` is `1` after the first frame. The copy is one transfer of the frame; a caret blink then shades a few hundred pixels instead of the window.
- **Resize** retires the old images by the rule of section 3.5 and creates new ones on demand with `age = 0`. `gpu_target_destroy` returns only when the driver has destroyed the swapchain and surface, so the host can destroy its window afterwards (`npkvulkan` section 4.4).
- **What the host must be told.** `GpuCaps` carries `can_export_dmabuf`, `same_device_as_display`, `present_is_copy` (X11 without `DRI3`), `transparent_surface`, `implicit_sync` and `is_software` (a CPU device such as `lavapipe`). `npkrender-scene`'s supervisor prefers `npkrender-fb` when `present_is_copy` or `is_software` is set and the policy is `AutoPreferGpu`: a software Vulkan device in a second process is slower than the in-process CPU renderer.

### 3.8 External images and the decode relay (`PORT-GPU-09`)

```text
gpu_external_create(r)                         -> GpuExternalId
gpu_external_set_frame(r, id, source)          -> NIL       source: Bgra8 { image: GpuImageId } | Ycbcr { image, matrix, range, siting } | None
gpu_external_destroy(r, id)                    -> NIL
gpu_relay_caps(r)                              -> video capabilities per profile, as npkvulkan reports them
gpu_relay_submit(r, job)                       -> timeline value     returns once the work is queued
gpu_relay_poll(r, timeline_value)              -> bool
gpu_relay_readback_planes(r, image, out)       -> NIL
```

- An `ExternalQuad` draws the frame last set for its id. `None` draws nothing. A `Ycbcr` source is a decoder output image in the same Vulkan context; it is sampled through `npkvulkan`'s YCbCr conversion (an immutable sampler in a push-set layout of its own, so the pipeline key differs) or through the two-plane matrix fallback.
- **The relay.** The bridge to the driver process has one owner and one call in flight. `npkvideo` cannot dispatch on it, so this library does on its behalf, between frames: `gpu_relay_submit` forwards a decode job (packet bytes staged in the range the relay lends, session and picture parameters as `npkvulkan`'s video opcodes define them), returns when the driver has queued the work, and completion is a timeline value. A frame never waits for a decode, and a decode never runs inside `gpu_render_frame`. `gpu_relay_readback_planes` copies a decoded picture's planes to host memory for `npkvideo`'s checksum gate.
- `npkrender-scene` forwards these calls to producers (`WP-RGUI-18`) together with `backend_epoch`, so a producer learns that its decoder images died with the driver.

### 3.9 Bring-up, loss and recovery (`PORT-GPU-11`)

**Bring-up is stepwise.** Starting a driver process, creating a device and compiling two dozen pipelines takes from tens of milliseconds with a warm pipeline cache to seconds without one, and a library cannot start a thread of its own (a Nitpick thread is started by the scope that owns it). So nothing here blocks for the whole of it:

```text
gpu_init_begin(desc: GpuInitDesc)  -> GpuBringup          spawns the driver; one wire call creates the instance and the device
gpu_init_step(bringup)             -> GpuBringupState     Pending { done, total, last_step_ns } | Ready | Failed(error)
gpu_init_finish(bringup)           -> GpuRenderer         valid after Ready
gpu_init(desc)                     -> GpuRenderer         the three in a loop, for tests and tools that may block
```

Each `gpu_init_step` performs one bounded piece of work: create one pipeline, or create the fixed resources (samplers, the global set, the frame ring). `npkrender-scene`'s supervisor presents its first frames with `npkrender-fb`, calls `gpu_init_begin` after the first frame is on screen, and then one step between frames until `Ready`. The longest single stall is one device creation or one pipeline compile, each measured and reported (`last_step_ns`). Compiling on a thread inside the driver process would remove even that; it is deferred until a measurement asks for it, because it adds concurrency to the C side.

**Loss.** Any `EDriver*` error from the bridge, `EVkDeviceLost`, `EVkContextLost`, a reply that fails `npkvulkan`'s checks, or `EVkOutOfMemory` / `EVkFailed` on a frame batch means the renderer is lost. The call returns `EGpuLost` with a `GpuFaultReport` (the fault class, `npkvulkan`'s `VkFaultReport` text). Every later call returns `EGpuLost` without touching the bridge, except `gpu_shutdown`, which reaps the driver and frees host state. Recovery is a new bring-up with a higher `restart_seed`; nothing is restored in place. `EVkUnsupported` at bring-up (no usable device, or a required feature missing) is `EGpuUnsupported`. Out of memory while creating one page, image or pipeline is `EGpuOutOfMemory` and loses only that object.

**What bring-up is given.** `GpuInitDesc` is `{ driver_path, env, deadlines, limits, display_dev, x11_visual, restart_seed, cache_dir }`. `driver_path`, `env` (subject to `npkvulkan`'s allowlist), `display_dev`, `x11_visual` and `cache_dir` go to `npkvulkan`'s `VkInitDesc` unchanged, and `restart_seed` becomes its `gen_seed`. A test pins an ICD, turns implicit layers off or sets `LP_NUM_THREADS` through `env`.

**Deadlines.** `GpuInitDesc.deadlines` is `npkvulkan`'s `VkDeadlines` under this library's name: `10 s` for the handshake and device, `30 s` for one pipeline, `2 s` for any other call, `100 ms` for a GPU wait that comes back as `TimedOut`. A deadline is a watchdog that kills the driver, not a frame budget. Tests that need a quick kill pass their own.

### 3.10 The device seam (`PORT-GPU-04`)

`trait:GpuDevice` has the granularity of the ports above: create and write pages, create targets, begin and render a frame from a validated `FramePlan`, read back, relay, shut down. It is not a hardware abstraction at the level of draw calls. A second device (Metal, Direct3D 12, OpenGL, WebGPU) would implement whole frames with its own pass encoding, and share with `VulkanDevice` what is truly common: the record layouts, validation, the frame planner, the limits, and, once `npkshader` emits other shading languages, the shader sources.

This is a seam, not a promise. The trait is shaped by the one device that exists and will change when a second arrives; it is internal to this repository and no other repository implements it. What is enforced today is the import rule: only modules under `src/vulkan/` import `npkvulkan`, and no public port names a Vulkan type (`AT-GPU-19`). `GpuCaps.api` reports `GpuApiKind::Vulkan`. The parked Windows and macOS wave owns the rest (`WP-GPU-25`).

---

## 4. Repository Layout & Frozen 11-Port Contract (`PORT-GPU-01..11`)

```
npkrender-gpu/
├── LICENSE                                  # Apache-2.0
├── NOTICE                                   # MIT notice of the Slug reference shaders (WP-GPU-09)
├── README.md
├── nitpick.toml                             # Depends on npkvulkan
├── research/
│   └── NPKRENDER-GPU-MASTER-BLUEPRINT.md    # This blueprint
├── roadmap/
│   ├── PHASE0-CHECKLIST.md
│   ├── MILESTONES.md                        # WP-GPU-26: gate log and golden hashes
│   └── PERF-BASELINE.md                     # WP-GPU-24: machine, driver and baseline timings
├── scripts/
│   ├── build.sh                             # Out-of-tree --extra-picky=no-wildx builder
│   ├── verify_seed.sh                       # Phase-0 seed -O0/-O2 + NIKOS
│   ├── run_spirv_val.sh                     # WP-GPU-10: spirv-val over every built-in module
│   └── run_lavapipe_golden.sh               # WP-GPU-22: golden scenes on Mesa lavapipe under the validation layer
├── src/
│   ├── contracts/
│   │   ├── gpu_types.npk                    # PORT-GPU-01: ids, GpuCaps, GpuLimits, GpuQuality, GpuApiKind, errors, RectPx, GpuDmaBufImage, GpuFrameStats
│   │   ├── gpu_records.npk                  # PORT-GPU-02: instance records, GpuSlot, GpuGradientStop, GpuBatch, GpuLayer, GpuFrameDesc
│   │   └── slug_blob.npk                    # PORT-GPU-03: texel layout of Slug curve and band pages, SlugBlobRef
│   ├── plan/
│   │   ├── frame_validate.npk               # WP-GPU-03: validate_frame_desc, all or nothing
│   │   └── frame_plan.npk                   # WP-GPU-04: FramePlan (layer order, passes, scope switches, uploads, render area)
│   ├── device/
│   │   ├── gpu_device.npk                   # PORT-GPU-04: trait:GpuDevice
│   │   └── future_devices.npk               # WP-GPU-25 (deferred): contracts for other GPU APIs
│   ├── vulkan/                              # The only directory that imports npkvulkan
│   │   ├── shaders_quad.npk                 # PORT-GPU-05 / WP-GPU-06
│   │   ├── shaders_shadow_blur.npk          # PORT-GPU-05 / WP-GPU-07
│   │   ├── shaders_text.npk                 # PORT-GPU-05 / WP-GPU-08
│   │   ├── shaders_slug.npk                 # PORT-GPU-05 / WP-GPU-09
│   │   ├── pipelines.npk                    # PORT-GPU-06 / WP-GPU-11: the closed set, keys, warm-up list
│   │   ├── lcd_blend.npk                    # WP-GPU-12: text blend states
│   │   ├── custom_pipelines.npk             # WP-GPU-13: @gui_fragment bundles
│   │   ├── pages.npk                        # PORT-GPU-07 / WP-GPU-14: page and image store, uploads, retirement
│   │   ├── external_relay.npk               # PORT-GPU-09 / WP-GPU-16: external images, decode relay
│   │   ├── targets.npk                      # PORT-GPU-10 / WP-GPU-17: X11 retained target, DMA-BUF pool, headless, readback
│   │   ├── frame_encode.npk                 # PORT-GPU-08 / WP-GPU-18: FramePlan -> one npkvulkan batch
│   │   ├── layers_blur.npk                  # WP-GPU-19: transient layer images, masks, dual-Kawase chain
│   │   └── vulkan_device.npk                # WP-GPU-20: VulkanDevice (bring-up steps, caps, loss mapping)
│   └── api/
│       └── gpu_renderer.npk                 # PORT-GPU-11 / WP-GPU-21: GpuRenderer facade
└── tests/
    ├── test_frame_plan.npk                  # WP-GPU-05
    ├── test_shader_reflect.npk              # WP-GPU-10
    ├── test_pages_retire.npk                # WP-GPU-15
    ├── test_gpu_golden.npk                  # WP-GPU-22
    ├── test_gpu_loss_recovery.npk           # WP-GPU-23
    ├── bench_gpu_ide_frame.npk              # WP-GPU-24
    └── data/                                # Committed reference images and fixture blobs
```

| Port ID | Module Path | Exported Contracts | Consumers |
| :--- | :--- | :--- | :--- |
| **`PORT-GPU-01`** | `src/contracts/gpu_types.npk` | `GpuTargetId`, `GpuPageId`, `GpuImageId`, `GpuExternalId`, `GpuCustomPipelineId` (generation-counted), `GpuCaps`, `GpuLimits`, `GpuDeadlines`, `GpuQuality`, `GpuApiKind`, `GpuPageFormat`, `RectPx`, `GpuDmaBufConstraints`, `GpuDmaBufImage`, `GpuFrameStats`, `GpuFaultReport`, the errors `EGpuUnsupported`, `EGpuLost`, `EGpuRefused`, `EGpuOutOfMemory` | Every module here, `npkrender-scene` |
| **`PORT-GPU-02`** | `src/contracts/gpu_records.npk` | `GpuOpaqueQuad`, `GpuSdfRRect`, `GpuBoxShadow`, `GpuGlyphQuad`, `GpuSpriteQuad`, `GpuSlugGlyph`, `GpuExternalQuad`, `GpuCustomQuad`, `GpuSlot`, `GpuBatch`, `GpuLayer`, `GpuFrameDesc`, `gpu_depth24_from_z` | `PORT-GPU-05`, `PORT-GPU-08`, `npkrender-scene` (`WP-RGUI-09`) |
| **`PORT-GPU-03`** | `src/contracts/slug_blob.npk` | The texel layout of a curve page and a band page, `SlugBlobRef`, `SLUG_ROW_TEXELS = 4096`, `slug_calc_root_code` | `PORT-GPU-05`, `npkrender-scene` (`WP-RGUI-34` writes it) |
| **`PORT-GPU-04`** | `src/device/gpu_device.npk` | `trait:GpuDevice`, `FramePlan`, `plan_frame`, `validate_frame_desc` | `PORT-GPU-11`, `src/vulkan/*` |
| **`PORT-GPU-05`** | `src/vulkan/shaders_*.npk` | `build_quad_shaders_spv`, `build_shadow_blur_shaders_spv`, `build_text_shaders_spv`, `build_slug_shaders_spv` (validated SPIR-V 1.6 word arrays and their reflection constants) | `PORT-GPU-06`, `tests/*` |
| **`PORT-GPU-06`** | `src/vulkan/pipelines.npk`, `src/vulkan/lcd_blend.npk`, `src/vulkan/custom_pipelines.npk` | `gpu_pack_pipeline_key`, `gpu_select_text_blend`, the closed `GraphicsPipelineDesc` list, `gpu_warm_format`, `gpu_custom_pipeline_create`, `gpu_custom_pipeline_replace`, `gpu_custom_pipeline_destroy` | `PORT-GPU-08`, `PORT-GPU-11`, `npkrender-scene` (`WP-RGUI-37`), and through it `npkgui`'s `custom_shader_widget_mux` |
| **`PORT-GPU-07`** | `src/vulkan/pages.npk` | `gpu_page_create`, `gpu_page_write_rect`, `gpu_page_destroy`, `gpu_image_create`, `gpu_image_write_rect`, `gpu_image_destroy`, `gpu_upload_band_rows`, `gpu_slot_can_recycle` | `PORT-GPU-08`, `PORT-GPU-11`, `npkrender-scene` (glyph cache, `AssetLedger`) |
| **`PORT-GPU-08`** | `src/vulkan/frame_encode.npk`, `src/vulkan/layers_blur.npk` | `gpu_begin_frame`, `gpu_render_frame`, `gpu_cancel_frame`, `GpuTargetFrame`, `GpuFrameOutcome`, `GpuPresentBuffer`, `gpu_frame_keeps_old_pixels` | `PORT-GPU-11` |
| **`PORT-GPU-09`** | `src/vulkan/external_relay.npk` | `gpu_external_create`, `gpu_external_set_frame`, `gpu_external_destroy`, `gpu_relay_caps`, `gpu_relay_submit`, `gpu_relay_poll`, `gpu_relay_readback_planes` | `npkrender-scene` (`WP-RGUI-18`), and through it `npkvideo` |
| **`PORT-GPU-10`** | `src/vulkan/targets.npk` | `GpuTargetDesc`, `gpu_target_create`, `gpu_target_resize`, `gpu_target_destroy`, `gpu_target_image`, `gpu_target_submitted`, `gpu_target_released`, `gpu_readback`, `gpu_scissor_clamp` | `PORT-GPU-08`, `PORT-GPU-11`, `npkrender-scene` |
| **`PORT-GPU-11`** | `src/api/gpu_renderer.npk` | `GpuRenderer`, `GpuInitDesc`, `GpuBringup`, `GpuBringupState`, `gpu_init_begin`, `gpu_init_step`, `gpu_init_finish`, `gpu_init`, `gpu_caps`, `gpu_set_quality`, `gpu_driver_pid` (the device's helper process id, `0` when it has none; fault-injection tests signal it), `gpu_shutdown`, and the calls of `PORT-GPU-06..10` re-exported on the renderer | `npkrender-scene` (`GpuBackend`), standalone tools |

---

## 5. Parallel Zero-Collision Work-Package Breakdown (`26` WPs Across 5 Tracks)

After Phase 0 (`WP-GPU-01..02`), five seats (`Track A..E`) work with no shared writable file. `Depends On` lists work packages of this blueprint; a package also needs the `npkvulkan` packages that provide the ports it calls, named in its row. Track A needs nothing from `npkvulkan` and can start while `npkvulkan` is still being built.

| WP ID | Track | Exclusive Writable File Path(s) | Exact Deliverable & Technical Invariants | Depends On | Gate(s) |
| :--- | :---: | :--- | :--- | :--- | :--- |
| **`WP-GPU-01`** | **Phase 0** | `nitpick.toml`, `src/contracts/gpu_types.npk`, `src/contracts/gpu_records.npk`, `src/contracts/slug_blob.npk` | The ids, capability, limit and error types of `PORT-GPU-01`; the records, `GpuSlot`, `GpuBatch`, `GpuLayer` and `GpuFrameDesc` of sections 3.1 and 3.2 with every field offset fixed and a size assertion per record; the Slug texel layout; `gpu_depth24_from_z`. No Vulkan type, no pointer, no `DEF-235` identifier. | — | `AT-GPU-01`, `AT-GPU-02` |
| **`WP-GPU-02`** | **Phase 0** | `scripts/build.sh`, `scripts/verify_seed.sh`, `src/device/gpu_device.npk` | The builder, the seed gate, and `trait:GpuDevice` with the granularity of section 3.10. | `WP-GPU-01` | `AT-GPU-02`, `AT-GPU-19` |
| **`WP-GPU-03`** | **Track A** *(Plan)* | `src/plan/frame_validate.npk` | `validate_frame_desc`: every check of section 3.1 in checked 64-bit arithmetic, in one pass over the description, returning the first failure as `EGpuRefused` with its index and reason. Pure: it reads no device state but the live-id tables it is handed. | `WP-GPU-01` | `AT-GPU-05` |
| **`WP-GPU-04`** | **Track A** *(Plan)* | `src/plan/frame_plan.npk` | `plan_frame`: a validated description to a `FramePlan`: layers ordered leaf first; per layer the opaque batches, then the rest; empty-scissor batches dropped; the `UNORM` and `SRGB` scopes with their switch count; the upload list ordered before first use; the render area and load operation from `gpu_frame_keeps_old_pixels`; the push-set contents per batch, rewritten only when the kind or a bound page changes. Deterministic, no allocation after warm-up. | `WP-GPU-03` | `AT-GPU-06` |
| **`WP-GPU-05`** | **Track A** *(Plan)* | `tests/test_frame_plan.npk` | `40` malformed descriptions, each refused with the expected reason; plan determinism at `-O0` and `-O2`; scope-switch and draw-call counts for the fixed scenes of `AT-GPU-06`. Runs without a GPU. | `WP-GPU-04` | `AT-GPU-05`, `AT-GPU-06` |
| **`WP-GPU-06`** | **Track B** *(Shaders)* | `src/vulkan/shaders_quad.npk` | Vertex and fragment modules for `OpaqueQuad`, `SdfRRect` (per-corner radii, per-side borders, the four paint kinds with the ramp fetch of section 3.2, three extend modes), `SpriteQuad`, `ExternalQuad` (RGBA, YCbCr sampler, two-plane fallback) and the shared `clip_rr` term; built with `npkvulkan` `PORT-VK-05`. Was part of `WP-VK-13`. | `WP-GPU-01` | `AT-GPU-03`, `AT-GPU-04` |
| **`WP-GPU-07`** | **Track B** *(Shaders)* | `src/vulkan/shaders_shadow_blur.npk` | `BoxShadow` with the `erf7` formula and 4-tap quadrature, outer and inset; dual-Kawase downsample and upsample; `LayerComposite` with opacity, the blend modes of `PORT-RGUI-02` and an `R8Unorm` mask. Was part of `WP-VK-13`. | `WP-GPU-01` | `AT-GPU-03`, `AT-GPU-04` |
| **`WP-GPU-08`** | **Track B** *(Shaders)* | `src/vulkan/shaders_text.npk` | `GlyphQuad` fragment variants: one coverage value in linear light, dual-source LCD (`Location 0`, `Index 0` and `1`), and LCD averaged to one value; exact piecewise sRGB decode of the foreground. Was part of `WP-VK-13`. | `WP-GPU-01` | `AT-GPU-03`, `AT-GPU-04`, `AT-GPU-11` |
| **`WP-GPU-09`** | **Track B** *(Shaders)* | `src/vulkan/shaders_slug.npk`, `NOTICE` | The Slug vertex stage (`0.5 px` screen-space dilation from `m`) and fragment stage (band lookup, root code, coverage in both directions), reading the layout of `PORT-GPU-03` with integer fetches; the MIT notice of the reference shaders. Was `WP-RGUI-35` and part of `WP-VK-13`. | `WP-GPU-01` | `AT-GPU-03`, `AT-GPU-04`, `AT-GPU-10` |
| **`WP-GPU-10`** | **Track B** *(Shaders)* | `tests/test_shader_reflect.npk`, `scripts/run_spirv_val.sh` | Reads `Offset`, `ArrayStride`, set and binding decorations back from every built module and compares them with the record layouts and the push-set plan; byte equality of every module between `-O0` and `-O2` builds; `spirv-val --target-env vulkan1.3` over every module, reported as not run where the tool is absent. | `WP-GPU-06..09` | `AT-GPU-03`, `AT-GPU-04` |
| **`WP-GPU-11`** | **Track C** *(Pipelines)* | `src/vulkan/pipelines.npk` | `gpu_pack_pipeline_key`; the closed list of `GraphicsPipelineDesc` records (kind, blend, target format, depth); the warm-up order, most used first; `gpu_warm_format`. Needs `npkvulkan` `WP-VK-19`. Was the built-in set of `WP-VK-19`. | `WP-GPU-06..09` | `AT-GPU-08` |
| **`WP-GPU-12`** | **Track C** *(Pipelines)* | `src/vulkan/lcd_blend.npk` | `gpu_select_text_blend` and the three text blend states of section 3.4, chosen from `DeviceCaps.dual_src_blend`. Was `WP-VK-27`. | `WP-GPU-08` | `AT-GPU-11` |
| **`WP-GPU-13`** | **Track C** *(Pipelines)* | `src/vulkan/custom_pipelines.npk` | Custom pipelines from `@gui_fragment` bundles: validate the bundle header, layout mode and reflection against `GpuCustomQuad`'s contract, create outside any frame, replace by create-then-retire, destroy; a batch that names a pipeline not yet created is refused by validation, so the caller draws its fallback. | `WP-GPU-11` | `AT-GPU-08`, `AT-GPU-12` |
| **`WP-GPU-14`** | **Track D** *(Resources)* | `src/vulkan/pages.npk` | The page and image store of section 3.5: five page formats, checked writes, staging with row bands, bindless slots for the three sampled formats, generation bump on destroy, timeline-deferred release. Needs `npkvulkan` `WP-VK-09`, `WP-VK-20`, `WP-VK-23`. | `WP-GPU-02` | `AT-GPU-09` |
| **`WP-GPU-15`** | **Track D** *(Resources)* | `tests/test_pages_retire.npk` | Page lifecycle on `lavapipe`: dirty-rectangle writes read back exactly, a `4096 x 4096` page uploaded in bands, a stale id refused, a destroyed page's slot not reused before its retirement value, `50` create and destroy cycles with unchanged descriptor and memory counts. | `WP-GPU-14`, `WP-GPU-21` | `AT-GPU-09` |
| **`WP-GPU-16`** | **Track D** *(Resources)* | `src/vulkan/external_relay.npk` | External images (`Bgra8`, `Ycbcr`, `None`) and the decode relay of section 3.8: the lent packet range, dispatch between frames only, completion by timeline value, plane readback. Needs `npkvulkan` `WP-VK-31`, `WP-VK-32`. | `WP-GPU-14` | `AT-GPU-16` |
| **`WP-GPU-17`** | **Track E** *(Frame & Targets)* | `src/vulkan/targets.npk` | The three targets of section 3.7: the X11 retained image with its copy and incremental present, the DMA-BUF pool pass-through with ages and busy state, headless with readback; resize by retirement; `gpu_scissor_clamp`. Needs `npkvulkan` `WP-VK-21`, `WP-VK-22`. | `WP-GPU-02` | `AT-GPU-14`, `AT-GPU-15` |
| **`WP-GPU-18`** | **Track E** *(Frame & Targets)* | `src/vulkan/frame_encode.npk` | `gpu_begin_frame`, `gpu_render_frame`, `gpu_cancel_frame`: stage records, the slot table and globals into the upload ring; turn the `FramePlan` into render-graph passes and one command batch (dynamic viewport and scissor, push constants for `clip_rr`, push set per plan, `Draw(4, count, 0, first)`); one `vk_submit_and_present`; map every `PresentOutcome` to an outcome value and every error to `EGpuLost` or `EGpuOutOfMemory`. Needs `npkvulkan` `WP-VK-16`, `WP-VK-18`, `WP-VK-23`. | `WP-GPU-04`, `WP-GPU-11`, `WP-GPU-14`, `WP-GPU-17` | `AT-GPU-07`, `AT-GPU-08`, `AT-GPU-15` |
| **`WP-GPU-19`** | **Track E** *(Frame & Targets)* | `src/vulkan/layers_blur.npk` | Transient layer colour and depth images from the render graph with aliasing; mask sampling; the composite; the dual-Kawase chain with its sigma table; `GpuQuality::NoBlur`. | `WP-GPU-07`, `WP-GPU-18` | `AT-GPU-12`, `AT-GPU-13` |
| **`WP-GPU-20`** | **Track E** *(Frame & Targets)* | `src/vulkan/vulkan_device.npk` | `VulkanDevice`: `impl GpuDevice`; the bring-up state machine of section 3.9 (`vk_init`, then fixed resources, then one pipeline per step); `DeviceCaps` to `GpuCaps` (including `is_software` from the physical device type); the loss mapping; shutdown and reap. | `WP-GPU-11`, `WP-GPU-14`, `WP-GPU-17`, `WP-GPU-18` | `AT-GPU-17`, `AT-GPU-20` |
| **`WP-GPU-21`** | **Integration** | `src/api/gpu_renderer.npk` | `GpuRenderer`: the facade over one `GpuDevice`, many targets, the stores and the relay; the lost state that fails every later call without touching the bridge; `gpu_set_quality`; `GpuFrameStats`. | `WP-GPU-13`, `WP-GPU-16`, `WP-GPU-19`, `WP-GPU-20` | `AT-GPU-17`, `AT-GPU-19` |
| **`WP-GPU-22`** | **Integration** | `tests/test_gpu_golden.npk`, `scripts/run_lavapipe_golden.sh`, `tests/data/` | The `16` golden scenes as hand-written `GpuFrameDesc`s (no scene layer is needed to test this library): opaque and rounded rectangles, borders, linear, radial and conic gradients with smooth and hard stops, shadows, glyph pages in all three blends, Slug fixture blobs under zoom and rotation, sprites, clips, layers, blur, an external image, partial redraw sequences. Rendered headless on `lavapipe` under the validation layer; compared with committed references. The script fails when `lavapipe` or the layer is absent and says which. | `WP-GPU-21` | `AT-GPU-07`, `AT-GPU-10..16`, `AT-GPU-18` |
| **`WP-GPU-23`** | **Integration** | `tests/test_gpu_loss_recovery.npk` | With `npkvulkan`'s fault-injection driver build and `50 ms` test deadlines: crash, hang, corrupt ring, simulated device loss and malformed replies, at bring-up, in a page write and in a frame. Each gives `EGpuLost` with a report; every later call fails without a wire call; `gpu_shutdown` and a second bring-up render the golden frame; descriptor and mapping counts return to their start. | `WP-GPU-21` | `AT-GPU-17` |
| **`WP-GPU-24`** | **Integration** | `tests/bench_gpu_ide_frame.npk`, `roadmap/PERF-BASELINE.md` | The IDE frame (`3,500` glyphs, `240` rounded rectangles, `18` shadows, `32` sprites) at `2560 x 1440`: host time to validate, plan, stage and encode; steady-state allocations; typing and caret frames with partial redraw; bring-up step times with a cold and a warm pipeline cache. Records machine, driver and baseline. | `WP-GPU-21` | `AT-GPU-20` |
| **`WP-GPU-25`** | **Deferred** | `src/device/future_devices.npk` | **Deferred with the parked Windows and macOS wave; not needed for the Linux release.** Contracts for Metal, Direct3D 12, OpenGL and WebGPU devices against `trait:GpuDevice`. Was `WP-RGUI-14`. | `WP-GPU-02` | `AT-GPU-19` |
| **`WP-GPU-26`** | **Polish & Proof** | `roadmap/MILESTONES.md`, `README.md` | The gate log with golden hashes per Mesa version, and the manual: the frame description, the page calls, bring-up and loss, how to add a pipeline to the closed set. | `WP-GPU-22..24` | `AT-GPU-01..20` |

---

## 6. Machine-Checkable Acceptance Gates (`AT-GPU-01..20`)

GPU gates run on Mesa `lavapipe`, which CI has; a run on a hardware GPU is a manual release check. A gate whose tool is missing is reported as not run, never as passed. Timing gates are measured at `-O2` on the machine recorded in `roadmap/PERF-BASELINE.md` and stored as ratios to a baseline run of the same binary, so CI on other hardware fails on a regression of more than `25%` against its own baseline.

1. **`AT-GPU-01` (Zero-Wildx Build)**: every module under `src/` and `tests/` compiles with `npkc --extra-picky=no-wildx`, `0` warnings, `0` `DEF-235` identifiers, and the repository contains no C.
2. **`AT-GPU-02` (Seed and Contracts)**: the Phase-0 seed exits `0` at `-O0` and `-O2` and passes NIKOS with `0` errors and `0` warnings; every record has a size assertion that holds.
3. **`AT-GPU-03` (Record Layouts Equal the Shaders)**: for every record of section 3.2 and the slot table, each field offset and the record size in `gpu_records.npk` equal the `Offset` and `ArrayStride` decorations read back from the built SPIR-V modules, and every storage block read in a vertex stage is `NonWritable`. (Was `AT-RGUI-10`.)
4. **`AT-GPU-04` (Shader Modules)**: every built-in module is byte-identical between `-O0` and `-O2` builds of its builder, passes `npkvulkan`'s `validate_spirv_module`, and passes `spirv-val --target-env vulkan1.3`.
5. **`AT-GPU-05` (All-or-Nothing Validation)**: `40` malformed frame descriptions (a count past its array, a stale page, a layer cycle, a scissor outside its layer, an LCD batch that names an `R8Unorm` page, a `z` out of range, a frame over `max_frame_bytes`, and the rest listed in the test) are each refused with `EGpuRefused` and the expected reason, with `0` wire calls made and the next valid frame rendering correctly.
6. **`AT-GPU-06` (Plan Determinism)**: `plan_frame` gives byte-identical `FramePlan`s at `-O0` and `-O2`; for the fixed scenes, the number of rendering scopes equals the number of `UNORM`/`SRGB` runs in the batch list and the number of draws equals the number of batches with a non-empty scissor.
7. **`AT-GPU-07` (Depth Culling Changes No Pixel)**: a scene with overlapping opaque and translucent primitives renders byte-identically with its opaque batches drawn in the opaque pass and with the same records drawn in painter's order without depth; on the IDE scene the fragment-shader invocation count (pipeline statistics query, where the device has it) falls by at least `60%`. (The scene-level half, that splitting an opaque core changes nothing, stays `AT-RGUI-11`.)
8. **`AT-GPU-08` (No Compile, No Allocation in a Frame)**: with `npkvulkan`'s instrumented driver, across `1,000` frames of the golden scenes there are `0` pipeline creations, `0` descriptor-set allocations and `0` image creations between `gpu_begin_frame` and the return of `gpu_render_frame`, once every layer size has been seen.
9. **`AT-GPU-09` (Pages)**: the lifecycle of `WP-GPU-15`: writes read back exactly; band-split uploads are complete; a stale id is refused; no slot is reused before `completed >= retire`; `50` cycles leave descriptor and memory counts unchanged.
10. **`AT-GPU-10` (Slug)**: fixture blobs (a square, a ring of quadratics, three glyph outlines) render within `2/255` of committed reference coverage at `1x`, and under `0.5x..8x` zoom and a `30`-degree rotation render with `0` page writes; the shader's root code equals `slug_calc_root_code` for all `8` sign patterns. (Parity with the CPU rasterizer on real fonts stays `AT-RGUI-27`.)
11. **`AT-GPU-11` (Text Blends)**: black-on-white and white-on-black text from an `R8Unorm` page matches the linear-light reference within `1/255`; a solid LCD page gives `R == G == B`; the dual-source path matches the per-channel reference within `1/255`; with `dualSrcBlend` masked off, `gpu_select_text_blend` picks `LcdAsGrey` and the frame is valid.
12. **`AT-GPU-12` (Clips, Layers, Custom Pipelines)**: a rounded clip drawn as `clip_rr` and the same clip drawn as a masked layer agree within `1/255`; a group at `50%` opacity equals the reference; a custom pipeline draws its quad, a batch naming an uncreated pipeline is refused, and replacing a live pipeline never draws a destroyed one.
13. **`AT-GPU-13` (Blur)**: the dual-Kawase result for sigma `4`, `8`, `16` and `32 px` has `PSNR >= 30 dB` against a float64 Gaussian of the same sigma on the test pattern; `GpuQuality::NoBlur` draws the tint; steady-state blur frames create no image.
14. **`AT-GPU-14` (Targets)**: a headless target reads back exactly what was drawn; a scripted DMA-BUF pool shows at most `4` images, no busy image handed out, ages with the `EGL_EXT_buffer_age` meaning, and each old image retired once on resize; under `Xvfb` (skipped with a notice where absent) the X11 target presents, resizes, and reports `SurfaceLost` when the window goes first.
15. **`AT-GPU-15` (Partial Redraw Is Exact)**: over a `60`-frame sequence with ages `1..3`, skipped frames and a resize, every presented image is byte-identical to a full redraw of that frame.
16. **`AT-GPU-16` (External Images and Relay)**: an RGBA pattern and `NV12` and `P010` patterns drawn as external quads are within `1/255` of the reference for every matrix and range; `None` draws nothing; a relay job submitted between frames completes by its timeline value, and no relay dispatch is ever counted inside a frame.
17. **`AT-GPU-17` (Loss Is a Value)**: each fault of `WP-GPU-23` returns `EGpuLost` with a report; every later call fails `EGpuLost` with `0` wire calls; this library starts no driver and retries nothing by itself; after `gpu_shutdown` and a second bring-up the golden frame renders and every id of the first renderer is refused; `/proc/self/fd` and `/proc/self/maps` counts return to their start.
18. **`AT-GPU-18` (Validation Layer Clean)**: the whole test suite under `VK_LAYER_KHRONOS_validation` reports `0` errors and `0` warnings from the driver's message counters, after a check that the layer is loaded.
19. **`AT-GPU-19` (Boundaries)**: only files under `src/vulkan/` import `npkvulkan`; no file imports `npkrender-scene`, `npkrender-fb` or `npkgui`; no signature in `src/contracts/`, `src/plan/`, `src/device/` or `src/api/` names a type of `npkvulkan`.
20. **`AT-GPU-20` (Frame and Bring-Up Budget)**: for the IDE frame, host time in `gpu_render_frame` outside the wire call is `< 0.3 ms` at p50; steady-state frames perform `0` heap allocations; a caret frame stages fewer than `64` bytes of slot data beyond the record arrays it reuses; and no single `gpu_init_step` with a warm pipeline cache exceeds `5 ms` at p99, with cold-cache step times recorded, not asserted.

---

## 7. Live-Verified Phase-0 Nitpick Seed (`npkc --extra-picky=no-wildx` + NIKOS `SAFE`)

`src/seed/npkrender_gpu_seed.npk` states the eight small contracts the text above leans on. Compiled and verified on **2026-12-27**:
- **`npkc --extra-picky=no-wildx`** (`2ab8d2c`) -> static `-O0` and `-O2` ELFs both exited with **`0`**.
- **NIKOS (`opt SROA` -> `ikos-pp -opt=basic` -> `ikos-analyzer -d=var-pack-dbm-congruence -a=boa -a=dbz -a=nullity -a=prover`)** -> **`105` checks: `72` ok, `33` unreachable, `0` errors, `0` warnings**. This covers the calls the harness makes with fixed arguments, not every input, and NIKOS does not model Nitpick traps such as `IntOverflow`; discharge `npkc --obligations` for those.

```nitpick
// Phase-0 Executable Seed & NIKOS Formal Soundness Harness for npkrender-gpu (shaglama/npkrender-gpu).
mod:npkrender_gpu_seed;

pub fixed int64:GPU_DEPTH_MAX          = 16777215i64; // 2^24 - 1: exact both in D32_SFLOAT and in X8_D24_UNORM_PACK32
pub fixed int64:GPU_MAX_TARGET_PX      = 16384i64;
pub fixed int64:GPU_BLEND_SRC_OVER     = 1i64;        // premultiplied, encoded bytes, UNORM view
pub fixed int64:GPU_BLEND_LINEAR_COV   = 2i64;        // one coverage value, linear light, SRGB view
pub fixed int64:GPU_BLEND_DUAL_SRC_LCD = 3i64;        // three coverage values, linear light, SRGB view, dualSrcBlend
pub fixed int64:GPU_BLEND_LCD_AS_GREY  = 4i64;        // LCD page without dualSrcBlend: the three values are averaged

// 1. Depth of a primitive from its draw order. The depth buffer is cleared to 0 and compared GREATER_OR_EQUAL, so a primitive
// drawn later (larger z) hides an earlier one wherever the opaque pass wrote it. `z + 1` keeps every primitive above the clear.
pub func:gpu_depth24_from_z = int64(int64:z) pure never fails {
    int64:zc = is (z < 0i64) : 0i64 : (is (z > 16777214i64) : 16777214i64 : z);
    pass (zc + 1i64);
};

// 2. A scissor Vulkan accepts: non-negative offset, extent inside the target. An empty result means the batch is skipped.
#[derive(Copy)]
pub struct:ScissorPx = {
    int64:x;
    int64:y;
    int64:w;
    int64:h;
};

pub func:gpu_scissor_clamp = ScissorPx(int64:x0, int64:y0, int64:x1, int64:y1, int64:target_w, int64:target_h) pure never fails {
    int64:tw = is (target_w < 0i64) : 0i64 : (is (target_w > 16384i64) : 16384i64 : target_w);
    int64:th = is (target_h < 0i64) : 0i64 : (is (target_h > 16384i64) : 16384i64 : target_h);
    int64:cx0 = is (x0 < 0i64) : 0i64 : (is (x0 > tw) : tw : x0);
    int64:cy0 = is (y0 < 0i64) : 0i64 : (is (y0 > th) : th : y0);
    int64:cx1 = is (x1 < cx0) : cx0 : (is (x1 > tw) : tw : x1);
    int64:cy1 = is (y1 < cy0) : cy0 : (is (y1 > th) : th : y1);
    pass ScissorPx{ x: cx0, y: cy0, w: cx1 - cx0, h: cy1 - cy0 };
};

// 3. Page uploads go through the driver's staging partition. One larger than the partition is split into bands of whole rows.
// `0` rows means a single row does not fit and the upload is refused.
pub func:gpu_upload_band_rows = int64(int64:width_px, int64:bytes_per_px, int64:staging_bytes) pure never fails {
    int64:w = is (width_px < 1i64) : 1i64 : (is (width_px > 16384i64) : 16384i64 : width_px);
    int64:bpp = is (bytes_per_px < 1i64) : 1i64 : (is (bytes_per_px > 8i64) : 8i64 : bytes_per_px);
    int64:st = is (staging_bytes < 0i64) : 0i64 : (is (staging_bytes > 1073741824i64) : 1073741824i64 : staging_bytes);
    int64:row = w * bpp;
    pass (st / row);
};

pub func:gpu_upload_band_count = int64(int64:height_px, int64:rows_per_band) pure never fails {
    if (rows_per_band <= 0i64) { pass 0i64; }
    int64:h = is (height_px < 0i64) : 0i64 : (is (height_px > 16384i64) : 16384i64 : height_px);
    int64:rows = is (rows_per_band > 16384i64) : 16384i64 : rows_per_band;
    pass ((h + rows - 1i64) / rows);
};

// 4. Which blend state a glyph batch uses. Text coverage is blended in linear light on every path.
pub func:gpu_select_text_blend = int64(bool:is_lcd_page, bool:caps_dual_src_blend) pure never fails {
    if (!is_lcd_page) { pass 2i64; }
    if (caps_dual_src_blend) { pass 3i64; }
    pass 4i64;
};

// 5. The pipelines are a closed set, each named by one key: kind (1..15), blend (1..7), target format (0..3), depth attachment.
// `0` is never a valid key, so a zeroed record cannot name a pipeline.
pub func:gpu_pack_pipeline_key = uint32(int64:kind, int64:blend, int64:target_fmt, bool:has_depth) pure never fails {
    if ((kind < 1i64) || (kind > 15i64)) { pass 0u32; }
    if ((blend < 1i64) || (blend > 7i64)) { pass 0u32; }
    if ((target_fmt < 0i64) || (target_fmt > 3i64)) { pass 0u32; }
    int64:d = is (has_depth) : 1i64 : 0i64;
    int64:key = (kind << 6i64) | (blend << 3i64) | (target_fmt << 1i64) | d;
    pass (key =>! uint32);
};

// 6. A page, image or buffer slot is reused only when the GPU has finished every frame that could still read it.
pub func:gpu_slot_can_recycle = bool(int64:completed_timeline, int64:retire_timeline) pure never fails {
    pass (completed_timeline >= retire_timeline);
};

// 7. Whether a frame may keep the target's old pixels: only when the image holds an earlier frame (age >= 1) and the repaint
// rectangle is smaller than the target. Otherwise the whole target is cleared and drawn.
pub func:gpu_frame_keeps_old_pixels = bool(int64:age, int64:repaint_w, int64:repaint_h, int64:target_w, int64:target_h) pure never fails {
    if (age < 1i64) { pass false; }
    if ((target_w <= 0i64) || (target_h <= 0i64)) { pass false; }
    if ((repaint_w >= target_w) && (repaint_h >= target_h)) { pass false; }
    pass true;
};

// 8. Slug quadratic root-eligibility bitcode (`0x2E74`), as in the public reference shader. The fragment shader of
// `shaders_slug.npk` computes this; `npkrender-scene`'s glyph seed carries a copy for its packer tests, and this one is the contract.
pub func:slug_calc_root_code = uint32(int64:y1, int64:y2, int64:y3) pure never fails {
    uint32:b1 = is (y1 < 0i64) : 1u32 : 0u32;
    uint32:b2 = is (y2 < 0i64) : 2u32 : 0u32;
    uint32:b3 = is (y3 < 0i64) : 4u32 : 0u32;
    uint32:shift = b1 | b2 | b3;
    pass ((11892u32 >> shift) & 257u32); // 0x2E74 = 11892, 0x0101 = 257
};

pub func:nikos_proof_harness = int32() never fails {
    // 1. Draw order 0 sits above the clear value; order is preserved; the top of the range saturates instead of wrapping
    if ((raw gpu_depth24_from_z(0i64)) != 1i64) { pass 1i32; }
    if ((raw gpu_depth24_from_z(41i64)) >= (raw gpu_depth24_from_z(42i64))) { pass 2i32; }
    if ((raw gpu_depth24_from_z(99999999i64)) != 16777215i64) { pass 3i32; }
    if ((raw gpu_depth24_from_z(0i64 - 5i64)) != 1i64) { pass 4i32; }

    // 2. A clip that hangs off the left and bottom of a 1920x1080 target is cut to it; one wholly outside is empty
    ScissorPx:s0 = raw gpu_scissor_clamp(0i64 - 40i64, 1000i64, 300i64, 1200i64, 1920i64, 1080i64);
    if ((s0.x != 0i64) || (s0.y != 1000i64) || (s0.w != 300i64) || (s0.h != 80i64)) { pass 5i32; }
    ScissorPx:s1 = raw gpu_scissor_clamp(2000i64, 0i64, 2100i64, 50i64, 1920i64, 1080i64);
    if ((s1.w != 0i64) || ((s1.x + s1.w) > 1920i64)) { pass 6i32; }
    ScissorPx:s2 = raw gpu_scissor_clamp(500i64, 500i64, 100i64, 100i64, 1920i64, 1080i64);
    if ((s2.w != 0i64) || (s2.h != 0i64)) { pass 7i32; }

    // 3. A 4096x4096 Bgra8Premul page (64 MiB) through a 24 MiB staging partition: 1536 rows per band, 3 bands.
    //    A 2048x2048 page (16 MiB) goes in one. A partition smaller than one row refuses the upload.
    int64:rows_4k = raw gpu_upload_band_rows(4096i64, 4i64, 25165824i64);
    if (rows_4k != 1536i64) { pass 8i32; }
    if ((raw gpu_upload_band_count(4096i64, rows_4k)) != 3i64) { pass 9i32; }
    int64:rows_2k = raw gpu_upload_band_rows(2048i64, 4i64, 25165824i64);
    if ((raw gpu_upload_band_count(2048i64, rows_2k)) != 1i64) { pass 10i32; }
    if ((raw gpu_upload_band_count(2048i64, raw gpu_upload_band_rows(2048i64, 4i64, 4096i64))) != 0i64) { pass 11i32; }

    // 4. Grey coverage never needs dual-source blending; an LCD page uses it when the device has it and is averaged otherwise
    if ((raw gpu_select_text_blend(false, false)) != 2i64) { pass 12i32; }
    if ((raw gpu_select_text_blend(true, true)) != 3i64) { pass 13i32; }
    if ((raw gpu_select_text_blend(true, false)) != 4i64) { pass 14i32; }

    // 5. Keys are distinct per state and never zero; an out-of-range field gives the invalid key
    uint32:k_a = raw gpu_pack_pipeline_key(2i64, 1i64, 0i64, true);
    uint32:k_b = raw gpu_pack_pipeline_key(2i64, 1i64, 1i64, true);
    uint32:k_c = raw gpu_pack_pipeline_key(2i64, 1i64, 0i64, false);
    if ((k_a == 0u32) || (k_a == k_b) || (k_a == k_c) || (k_b == k_c)) { pass 15i32; }
    if ((raw gpu_pack_pipeline_key(0i64, 1i64, 0i64, true)) != 0u32) { pass 16i32; }
    if ((raw gpu_pack_pipeline_key(16i64, 1i64, 0i64, true)) != 0u32) { pass 17i32; }

    // 6. A slot retired at timeline value 120 is not reusable at 119 and is at 120
    if (raw gpu_slot_can_recycle(119i64, 120i64)) { pass 18i32; }
    if (!(raw gpu_slot_can_recycle(120i64, 120i64))) { pass 19i32; }

    // 7. A new image (age 0) is drawn whole; an aged image with a small repaint rectangle keeps its pixels
    if (raw gpu_frame_keeps_old_pixels(0i64, 16i64, 16i64, 1920i64, 1080i64)) { pass 20i32; }
    if (!(raw gpu_frame_keeps_old_pixels(2i64, 16i64, 16i64, 1920i64, 1080i64))) { pass 21i32; }
    if (raw gpu_frame_keeps_old_pixels(1i64, 1920i64, 1080i64, 1920i64, 1080i64)) { pass 22i32; }

    // 8. Slug root code when the curve crosses y = 0 upward (y1 = -10, y2 = 0, y3 = +10): shift 1, (0x2E74 >> 1) & 0x0101 = 0x0100
    if ((raw slug_calc_root_code(0i64 - 10i64, 0i64, 10i64)) != 256u32) { pass 23i32; }
    if ((raw slug_calc_root_code(10i64, 10i64, 10i64)) != 0u32) { pass 24i32; }

    pass 0i32;
};

func:main = int32(cstring[]:argv) {
    if (argv.len < 0i64) { exit 2i32; }
    exit (raw nikos_proof_harness());
};

// Exit codes: nitpick-libs/PLAYBOOK.md section 3 (DriverLeak = 103 is this stack's own; the PLAYBOOK assigns none).
func:failsafe = int32(Error:e) {
    pick (e) {
        (OutOfBounds)       { exit 94i32; },
        (IntOverflow)       { exit 93i32; },
        (DivByZero)         { exit 97i32; },
        (DivOverflow)       { exit 98i32; },
        (ShiftRange)        { exit 115i32; },
        (LimitViolated)     { exit 109i32; },
        (DecreasesViolated) { exit 108i32; },
        (HeapOom)           { exit 92i32; },
        (HeapBadRequest)    { exit 91i32; },
        (StackExhausted)    { exit 106i32; },
        (MachineFault)      { exit 107i32; },
        (Unreachable)       { exit 95i32; },
        (WildLeak)          { exit 96i32; },
        (DriverLeak)        { exit 103i32; },
        (*)                 { exit 99i32; }
    }
    exit 9i32;
};
```
