# What was measured

The numbers behind the gates of the [blueprint](../research/NPKRENDER-GPU-MASTER-BLUEPRINT.md), section 6, on 2026-12-31, with Mesa 26.2.4 (`lavapipe`) and Khronos' validation layer 1.4.341. Each is asserted by
the test that is named; `tests/check_npkrender_gpu_plan.py` compares the list of gates with the blueprint. No physical GPU has been used yet.

| Gate | Result | Test |
| :--- | :--- | :--- |
| `AT-GPU-01` | Every file compiles with `--extra-picky=no-wildx`; no C, and no floating point under `src` | all, `check_npkrender_gpu_plan.py` |
| `AT-GPU-02` | The seed and two harnesses are SAFE; 2,401 records of random numbers have the words that Python gives them, and 100,050 numbers in floating point are the nearest there are | `verify_seed.sh`, `wp05_plan.py` |
| `AT-GPU-03`, `AT-GPU-04` | 26 stages are what the sources give, byte for byte, good for `spirv-val`, and read every number of 8 kinds of records where it is | `wp10_shaders.py` |
| `AT-GPU-05` | 61 descriptions with one mistake each are refused with the right reason and place; 20 wrong calls do nothing | `wp05_plan.py`, `wp15_pages.py` |
| `AT-GPU-06` | Plans of 6,000 random descriptions, with 25,919 draws, 18,803 passes and 2,151 blurs, played through by a model | `wp05_plan.py` |
| `AT-GPU-07` | 300 opaque quads behind and in front of 60 others: the same bytes as in the painter's order | `wp16_widgets.py` |
| `AT-GPU-08` | 1,000 frames make nothing; 4,096 batches in 4,096 passes are one frame | `wp16_widgets.py` |
| `AT-GPU-09` | 158 parts of pages are what was written, up to 4,096 x 4,096; 50 rounds of coming and going leave nothing behind | `wp15_pages.py` |
| `AT-GPU-10` to `AT-GPU-12`, `AT-GPU-18` | 1,200 random frames, 49 million pixels: 95 % are what the model says, 99.99 % within 1 of 255, all within 4; one pixel is where a curve only touches. A clip and a mask of the same shape are within 1. Not a word from the validation layer | `wp22_pictures.py`, `wp16_widgets.py` |
| `AT-GPU-13` | 13 sigmas from 0.5 to 256 pixels: at least 45 dB, and within 6 of 255, of a true Gaussian curve | `wp16_widgets.py` |
| `AT-GPU-14` | 65 frames in windows are what the X server has; a window that goes first costs only its target | `wp23_loss.py` |
| `AT-GPU-15` | 120 frames that draw only a part, with images up to 3 frames old and through two changes of size, are byte for byte the full ones. GitHub's machines have no `/dev/udmabuf`, so the half with a pool of images only runs elsewhere | `wp15_pages.py` |
| `AT-GPU-16` | 48 kinds of video within 3 of 255 of ITU's formulas. The relay for decoding is open: it comes with `npkvideo` | `wp16_widgets.py` |
| `AT-GPU-17` | 14 losses: each is `EGpuLost` with its reason, asks the driver nothing more, leaves no file, and the next renderer draws the same bytes | `wp23_loss.py` |
| `AT-GPU-19` | Only `src/vulkan` imports `npkvulkan`, but for the names of its errors | `check_npkrender_gpu_plan.py` |
| `AT-GPU-20` | 0.12 ms for an editor's window with 3,500 glyphs, 0.07 ms for a caret; 0.3 are allowed | `wp24_bench.py`, [PERF-BASELINE.md](PERF-BASELINE.md) |

## Found on the way

- `npkvulkan` lost uploads that were staged but not sent when something waited for the GPU in between. Its random tests wait now, too.
- A driver that crashed was only known to be gone when its core dump was written, more than a second later. It leaves none any more.
- Glyphs that a slot makes larger, and outlines that are turned, reach farther beyond their box than half a pixel; the quads were too small for that by a fraction of a pixel at their edges.
- A colour divided by an equal alpha isn't always 1 on a GPU. Two of the ways to blend have a jump exactly there.
