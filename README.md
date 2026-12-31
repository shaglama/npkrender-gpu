# npkrender-gpu

[![CI](https://github.com/shaglama/npkrender-gpu/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/shaglama/npkrender-gpu/actions/workflows/ci.yml)

A 2D renderer for user interfaces on the GPU, in [Nitpick](https://github.com/alternative-intelligence-cp/nitpick), without a line of C. It draws rectangles with corners and borders, shadows, gradients, text,
outlines, pictures, video, layers and blurs from one plain description of a frame, into windows, into images that others show, or into memory.

![An editor window, a glass panel over coloured circles, gradients, blending, a gauge and a picture](docs/picture.png)

*All of it is one frame of this library: 22 draws.*

- **The same picture as on the CPU.** Its twin [npkrender-fb](https://github.com/shaglama/npkrender-fb) draws by the same formulas, and both are tested against the same model: no channel of a random frame is more than 4 of 255 off.
- **Outlines straight from their curves**, sharp at every size and angle, without a texture for each size.
- **Text in linear light**, with a number for each stripe of the screen's pixels where there is one.
- **Only what has changed** is drawn again, byte for byte as if everything were, through blurs and with images that are three frames old.
- **It doesn't compile while you wait.** 19 pipelines are made before the first frame, a step at a time; after that a frame makes nothing.
- **It outlives the driver.** Vulkan runs in a process of its own ([npkvulkan](https://github.com/shaglama/npkvulkan)). When that crashes, hangs or lies, a call says `EGpuLost`, and the next renderer draws the same.
- **Cheap to ask.** 0.12 ms of the program's time for an editor's window with 3,500 glyphs ([measured](roadmap/PERF-BASELINE.md)).

## Use

Check out this repository, [npkvulkan](https://github.com/shaglama/npkvulkan) and [Nitpick](https://github.com/alternative-intelligence-cp/nitpick) next to each other, and build the driver with `npkvulkan/scripts/build_driver.sh npkvk_drv`.
Import the one public file by its relative path. This draws a card with a shadow and reads it back:

```nitpick
mod:card;
use "../../npkrender-gpu/src/api/gpu_renderer.npk".*;

async func:draw = uint32(string:driver) {
    GpuInitDesc:how = raw gpu_init_desc(driver);
    GpuRenderer:r = relay (await gpu_init(@how));                           // starts the driver, and makes every pipeline
    GpuTargetId:t = relay (await gpu_target_headless(@r, 320i64, 200i64));  // or gpu_target_window, or gpu_target_dmabuf

    GpuFrameDesc:d = raw frame_desc();
    d.clear_color = 4294967295u32;                                          // white: 0xAARRGGBB
    discard(raw add_layer(@d, raw layer_of(0i64, ALL_PIXELS)));             // the target itself
    discard(raw add_slot(@d, SLOT_AS_IT_IS));                               // where records are put. Move this one, and all of them move
    RectQ6:box = RectQ6{ x0: 40i64 << 6i64, y0: 30i64 << 6i64, x1: 280i64 << 6i64, y1: 160i64 << 6i64 };        // in 64ths of a pixel
    CornersQ6:round = CornersQ6{ top_left: 768i64, top_right: 768i64, bottom_right: 768i64, bottom_left: 768i64 };
    discard(raw add_shadow(@d, GpuShadow{ box: box, radii: round, dx: 0i64, dy: 256i64, spread: 0i64, sigma: 512i64, color: 1610612736u32, inset: false, z: 1i64, slot: 0i64 }));
    discard(raw add_rrect(@d, GpuRRect{ box: box, radii: round, border: NO_SIDES, border_color: 0u32, paint: raw solid_paint(4280391411u32), z: 2i64, slot: 0i64 }));
    discard(raw add_batch(@d, raw batch_of(GpuBatchKind.Shadow, 0i64, 0i64, 1i64)));        // one record of the kind, from the first on
    discard(raw add_batch(@d, raw batch_of(GpuBatchKind.RRect, 0i64, 0i64, 1i64)));

    GpuTargetFrame:f = relay (await gpu_begin_frame(@r, t));                // f.age says which pixels are still right: then d.repaint can be smaller
    if (f.outcome == GpuOutcome.Ready) { discard(relay (await gpu_render_frame(@r, @d))); }

    buffer:pixels = buffer_new(4i64 * (320i64 * 200i64));
    relay (await gpu_readback(@r, t, pixels[0i64...pixels.len]));
    relay (await gpu_shutdown(@r));
    int64:middle = 4i64 * ((95i64 * 320i64) + 160i64);
    pass (((pixels[middle + 2i64] => uint32) << 16u32) | ((pixels[middle + 1i64] => uint32) << 8u32) | (pixels[middle] => uint32));
};

async func:main = int32(cstring[]:argv) {
    if (argv.len < 2i64) { exit 2i32; }
    Result<uint32>:r = await draw(string_from_bytes(argv[1i64].ptr, argv[1i64].len));
    if (r.is_error) { exit 1i32; }
    exit (is (r.value == 2201331u32) : 0i32 : 3i32);                        // 0x2196F3, the colour of the card
};

func:failsafe = int32(Error:e) {
    pick (e) {
        (EGpuUnsupported, EGpuLost, EGpuRefused, EGpuOutOfMemory) { exit 100i32; },
        (EVkUnsupported, EVkDeviceLost, EVkOutOfMemory, EVkFailed, EVkContextLost, EVkBadUse, EVkBadPipeline) { exit 101i32; },
        (EDriverSpawn, EDriverFault, EDriverDeadline, EDriverProtocol, EDriverError, EBridgePoisoned, ERingFull, EShmCreate, EShmSeal, EShmMap) { exit 102i32; },
        (BadPath, DeadlineExceeded, OutOfBounds, IntOverflow, DivByZero, DivOverflow, ShiftRange, LimitViolated, DecreasesViolated) { exit 103i32; },
        (HeapOom, HeapBadRequest, StackExhausted, MachineFault, Unreachable, WildLeak, DriverLeak) { exit 104i32; },
        (*) { exit 105i32; }
    }
    exit 106i32;
};
```

A frame is *described*, not drawn call by call. The description is plain data that can be kept: records in one list for each kind, batches that say which of them come when, and layers.

| | |
| :--- | :--- |
| Records | `GpuOpaque`, `GpuRRect`, `GpuShadow`, `GpuGlyph`, `GpuSprite`, `GpuPath`, `GpuSlug`, `GpuCustom`, each with its `add_...` |
| Where they are | `GpuSlot`: a matrix, a move and an opacity. `set_slot` changes one in a description that is kept |
| Paint | `GpuPaint`: one colour, or a linear, radial or conic gradient whose 1,024 colours are a row of a page |
| Batches | A kind, a layer, records from one to another, a scissor, a clip with corners, pages |
| Layers | Opacity, 17 ways to blend, a blur of what is behind, masks by another layer or by coverage |
| Pages | `gpu_page_create`, `gpu_page_write_rect`, `gpu_page_write_plane`, `gpu_page_destroy`: coverage, colours, outlines, frames of video |
| Pictures that change | `gpu_external_create`, `gpu_external_set_frame`: the description stays as it is |
| Shaders of widgets | `gpu_custom_pipeline_create`, `gpu_custom_pipeline_replace`: what [npkshader](https://github.com/shaglama/npkshader) makes of a `@gui_fragment` |
| Targets | `gpu_target_window` (X11), `gpu_target_dmabuf` (Wayland, screens), `gpu_target_headless`; `gpu_target_resize`, `gpu_target_destroy`, `gpu_readback` |
| Frames | `gpu_begin_frame`, `gpu_render_frame`, `gpu_cancel_frame`, `gpu_refusal`, `gpu_set_quality` |
| The device | `gpu_init`, or `gpu_init_begin` and `gpu_init_step`; `gpu_caps`, `gpu_is_lost`, `gpu_fault`, `gpu_fault_text`, `gpu_next_seed`, `gpu_shutdown` |

What to know before relying on it:

- **A description is taken as a whole or not at all.** One with a mistake is `EGpuRefused`, `gpu_refusal` says which one and where, and nothing has been drawn.
- **It says what the whole picture is**, also when only a part is drawn again. That part is `repaint`; what changes a blur makes it larger, and `GpuFrameResult.drawn` says how large.
- **`z` is the order within a layer.** Opaque quads come first and hide what is behind them; everything else is drawn in the order of its batches and has to have a `z` that fits.
- **Text**: `linear` is right where what is behind is opaque. On a transparent window or in a layer leave it out.
- **No image now is no error.** `TimedOut`, `NoFreeImage`, `Skipped` and `NeedsResize` are answers of `gpu_begin_frame`: try again later.
- **After `EGpuLost`** only `gpu_shutdown` does anything. Begin again with `restart_seed` from `gpu_next_seed`, and write the pages again.
- **A shader of a widget is compiled between frames**, never in one.

## How it is tested

On Mesa's `lavapipe`, a Vulkan device on the CPU, and under Khronos' validation layer, which has to be silent. No physical GPU has been used yet.

| | |
| :--- | :--- |
| 1,200 random frames | Every kind of record, moved, stretched and turned, in layers in layers, with clips, masks and blurs: 99.99 % of 49 million pixels are within 1 of 255 of a model in floating point, and all within 4 |
| Partial frames | 120 frames that draw only what has changed are byte for byte what drawing everything gives |
| Blurs | Every sigma from 0.5 to 256 pixels within 6 of 255 of a true Gaussian curve |
| Video | 48 kinds, 8 and 10 bits, within 3 of 255 of ITU's formulas |
| Descriptions | 61 with one mistake each are refused with the right reason; plans of 6,000 random ones are played through by a model |
| Losses | Crashes, hangs, a spoiled ring, a lost device and nonsense, in a frame and between: each is a value, and the next renderer draws the same bytes |
| Windows | What an X server has in a window is what was drawn |
| Shaders | Compiled again from their sources, byte for byte the same, and every number of a record is where the shader reads it |
| Proofs | NIKOS: the check of records for any numbers in them does no undefined operation and reads nothing outside. Nitpick's own traps are not a part of that |

```sh
python3 tests/suite.py --references     # numpy, and the validation layer where it isn't installed
scripts/ci.sh                           # every gate
```

It needs Linux on x86-64, LLVM 20.1.8, a C compiler for npkvulkan's driver, Python 3.14, `npkc`, `spirv-tools`, `mesa-vulkan-drivers`, `Xvfb`, and `nitpick`, `npkvulkan`, `npkshader` and `npkrender-fb` checked out next to this repository.
The proofs need NIKOS; without it `NPKRENDER_GPU_ALLOW_NO_NIKOS=1` leaves them out.

| | |
| :--- | :--- |
| `src/api` | The file to import |
| `src/contracts` | Types, records, and how outlines lie in their pages |
| `src/plan` | The check of a description, the steps of a frame, and blurs in numbers: nothing here knows a GPU |
| `src/device` | What a device has to do. Vulkan is the first one |
| `src/vulkan` | It: pipelines, pages, targets, frames, and the shaders in NpkSL with the SPIR-V made of them |
| [Blueprint](research/NPKRENDER-GPU-MASTER-BLUEPRINT.md) | The design, the interfaces that others rely on, the work packages and their acceptance tests |
| [Milestones](roadmap/MILESTONES.md), [costs](roadmap/PERF-BASELINE.md) | Where it stands, and what it takes |

Not here yet: decoding video on the GPU, which comes with [npkvideo](https://github.com/shaglama/npkvideo), and devices other than Vulkan.

## License

Apache-2.0. See [LICENSE](LICENSE). Outlines are drawn after Eric Lengyel's [method](https://jcgt.org/published/0006/02/02/), which is in the public domain since 2026.
