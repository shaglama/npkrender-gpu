# What it costs

Written by `python3 tests/wp24_bench.py --record`, with the program at `-O2`, on one core of an Intel(R) Xeon(R) Gold 6146 CPU @ 3.20GHz with Linux 7.0.0-56-generic. The device is Mesa's lavapipe, on the CPU: what it takes to draw
says nothing about a GPU, so it isn't here.

## Frames, in microseconds

A window of an editor, 2560 x 1440: 3,500 glyphs, 240 rectangles with corners and borders, 18 shadows and 32 pictures. The median of 60 frames or more. *Hand over* is the call to the driver, which comes
back when the frame is on its way.

| | Check | Plan | Write | All of it | Hand over | Draws | Bytes |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| the whole window | 45 | 4 | 71 | **122** | 276 | 6 | 125,248 |
| a line, after a key | 27 | 2 | 47 | **78** | 101 | 6 | 125,248 |
| a caret | 25 | 2 | 42 | **69** | 97 | 6 | 125,248 |

The budget for all of it is 300. Every record is looked at and staged again in each frame, which is most of the work when only a caret changes.

## The beginning, in milliseconds

20 steps between frames, after which nothing is compiled any more. The median of 5.

| | Driver and device | Longest step | All steps |
| :--- | ---: | ---: | ---: |
| Shaders that are new to the device | 111 | 18.2 | 143 |
| Shaders that it has compiled before | 50 | 14.0 | 130 |

<!-- {"the whole window": 121.578, "a line, after a key": 77.908, "a caret": 69.455} -->
