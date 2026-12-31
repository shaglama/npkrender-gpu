#!/usr/bin/env python3
"""WP-GPU-17, 20, 23 (AT-GPU-14, 17): devices that are lost, and windows.

- A driver that crashes, hangs, spoils the ring, loses its device or answers nonsense, in a frame and in a call for a page: the call says Lost, and why; every call after it says so, too, without asking
  the driver; and the next renderer draws the same picture. No number of the one before means anything to it, and no file is left open.
- No driver, one that is none, and a machine without a device are Unsupported.
- What is in a window of an X server is what was drawn, through partial frames and changes of size; a window that goes first costs only its target.
"""

from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
import signal
import sys
import time

import suite            # says where numpy is
import numpy as np

import frames
from frames import EVERYWHERE, Frame, Glyph, Layer, Opaque, Paint, RRect, Sprite
from player import Script, build_driver, play
from scenes import GREY, H, PAGES, W, Maker, grey

sys.path.append(str(suite.ROOT.parent / "npkvulkan/tests"))
from x11 import Client, Server          # noqa: E402

program = suite.Program(suite.ROOT / "tests/player.npk")
build_driver()
broken = build_driver("--fault-inject")
EVERY = ["Opaque", "RRect", "Shadow", "Glyph", "Sprite", "Path"]


def set_up(s: Script, first: int) -> None:
    """The things of a renderer. `first`: how many there were before"""
    for i, (kind, texels) in enumerate(PAGES[:3], 1):
        s.picture(first + i, kind, texels)


def named(f: Frame, pages: int, targets: int = 0) -> Frame:
    """The same frame with the pages of a later renderer"""
    return replace(f, batches=[replace(b, page_a=b.page_a and b.page_a + pages, page_b=b.page_b and b.page_b + pages) for b in f.batches])


FAULTS = {"crash": (1, 0, "Crashed"), "sleep": (2, 20000, "Hung"), "ring": (3, 1000, "Nonsense"), "device": (5, 0, "DeviceLost"), "nonsense": (6, 1000000, "Nonsense"), "kill": (None, signal.SIGKILL, "Crashed"),
          "stop": (None, signal.SIGSTOP, "Hung")}


def lose(case: tuple) -> str:
    fault, where = case
    what, value, why = FAULTS[fault]
    f = Maker(8).frame(EVERY, layers=2, batches=12)
    s = Script(deadline=1500)            # with others beside it, an honest call can take a while
    s.headless(W, H)
    set_up(s, 0)
    s.page("Bgra8Premul", 4000, 4000)
    s.frame(1, f)
    s.pixels(1, W, H)
    s.fault()                                               # none yet
    s.kill(value) if what is None else s.plant(what, value)
    big = np.full((4000, 4000), 0xFF112233, np.uint32)
    if where == "frame":
        s.frame(1, f)
        s.frame(1, f)                                       # some calls come back before the driver has looked at them
    else:
        s.write(4, 0, 0, big)
        s.write(4, 0, 0, big)
    at = len(s.read)
    s.fault()
    after = len(s.read)
    s.frame(1, f)
    s.write(1, 0, 0, PAGES[0][1])
    s.page("R8Unorm", 5, 5)
    s.headless(5, 5)
    s.pixels(1, W, H)
    s.counters()
    s.external()
    s.resize(1, 9, 9)
    s.destroy_target(1)
    s.custom(b"abcd" * 9, 0)
    s.destroy_page(1)
    calls = len(s.read)
    s.fault()
    s.restart(20000)
    again = len(s.read)
    pages = 4
    s.headless(W, H)
    set_up(s, pages)
    s.frame(2, f)                                           # with pages of the renderer before
    s.frame(1, named(f, pages))                             # to its target
    s.frame(2, named(f, pages))
    s.pixels(2, W, H)
    s.destroy_page(1)
    s.counters()
    out = play(program, s, "O2" if where == "frame" else "O0", driver=broken)[1:]
    assert len(out) == len(s.read), (case, len(out), len(s.read), out[-3:])
    good = out[9]
    before = out[10]
    lost, kind, seed, files, driver_calls, words = out[at]
    assert before[:2] == (False, "None"), (case, before)
    assert lost and kind == why and words, (case, out[at], out[at - 3:at])
    assert (out[at - 1].err if where == "frame" else out[at - 1]) == "Lost", (case, out[at - 1])
    for i, a in enumerate(out[after:calls]):
        err = a if isinstance(a, str) else a[0] if isinstance(a, tuple) else getattr(a, "err", "Lost" if getattr(a, "errors", 0) == -1 else None)
        assert err in (("Lost",) if i < 10 else ("Lost", "Refused")), (case, i, a)
    assert out[calls][4] == driver_calls, (case, "the driver was asked again")
    assert out[again - 1][0] == "" and out[again - 1][2] == out[calls][2] > 1, (case, out[again - 1])
    end = out[again:]
    assert end[7].refusal[0] == "BadPage" and end[8].err == "Refused" and end[9].outcome == "Presented" and np.array_equal(end[10], good) and end[11] == "Refused", (case, end[7:10], end[11])
    assert (end[-1].errors, end[-1].warnings, end[-1].files) == (0, 0, before[3]), (case, end[-1], before)
    return f"{fault} in a {where}"


jobs = [(fault, where) for fault in FAULTS for where in ("frame", "page")]
print(f"{len(suite.spread(lose, jobs, 5))} losses are values, and the next renderer draws the same")

s = Script()
s.counters()
for why, how in {"no driver": dict(driver="/nowhere/npkvk_drv"), "a driver that is none": dict(driver="/bin/true"), "no device": dict(VK_DRIVER_FILES="/nowhere.json")}.items():
    out = play(program, s, validation=False, **how)
    assert len(out) == 1 and out[0][0] == "Unsupported", (why, out)

# --- Windows (AT-GPU-14)
server = Server()
try:
    owner = Client(server)

    def window_case(seed: int) -> int:
        """A window whose frames say what has changed; a second one has everything drawn. Then it is gone, and the renderer goes on"""
        w, h = 200, 150
        name = owner.window(w, h)
        s = Script()
        s.window(name, w, h, newest=seed % 2 == 0)
        s.headless(w, h)
        set_up(s, 0)
        for n in range(6):
            f = Maker(40 + seed).frame(EVERY, layers=1)
            f.add("Opaque", [Opaque(box=(9 * n, 30, 9 * n + 40, 70), color=0xFF00FF00, z=99)])
            f.repaint = EVERYWHERE if n == 0 else (9 * n - 9, 30, 9 * n + 40, 70)
            s.frame(1, f)
            f.repaint = EVERYWHERE
            s.frame(2, f)
        s.pixels(1, w, h)
        s.pixels(2, w, h)
        s.sleep(300)
        s.counters()
        out = play(program, s, "O2", visual=owner.visual, DISPLAY=server.display)[1:]
        shown = [a for a in out if hasattr(a, "outcome")]
        assert all(a.outcome == "Presented" for a in shown) and [a.age for a in shown[::2]] == [0, 1, 1, 1, 1, 1], shown
        one, two = (a for a in out if isinstance(a, np.ndarray))
        seen = np.frombuffer(owner.pixels(name, w, h), "<u4").reshape(h, w)
        assert np.array_equal(one, two) and (out[-1].errors, out[-1].warnings) == (0, 0), (np.argwhere(one != two)[:3], out[-1])
        assert np.array_equal(seen & 0xFFFFFF, two & 0xFFFFFF), ("the X server has something else", np.argwhere((seen ^ two) & 0xFFFFFF)[[0, -1]])
        owner.destroy(name)
        return len(shown)

    counted = window_case(0) + window_case(1)               # one after the other: a window that is hidden has no pixels
    # Another size, and then the window goes while frames are drawn
    name = owner.window(160, 120)
    s = Script()
    s.window(name, 160, 120)
    s.headless(64, 64)
    for n in range(160):
        s.frame(1, Frame(clear=0xFF0000FF if n < 40 else 0xFF00FF00))
        if n == 40:
            s.resize(1, 100, 90)
        s.sleep(25)
    s.destroy_target(1)
    s.frame(2, Frame(clear=0xFF123456))
    s.pixels(2, 64, 64)
    s.counters()
    with ThreadPoolExecutor(1) as jobs:
        running = jobs.submit(play, program, s, "O2", visual=owner.visual, DISPLAY=server.display)
        wait = lambda color, w, h: next(n for n in range(600) if owner.pixels(name, w, h)[:3] == color or time.sleep(0.02))
        wait(b"\xFF\0\0", 160, 120)
        owner.resize(name, 100, 90)
        wait(b"\0\xFF\0", 100, 90)
        owner.destroy(name)
        out = running.result()[1:]
    said = [a.outcome for a in out if hasattr(a, "outcome")][:-1]
    assert said[-1] == "SurfaceLost" and said.count("Presented") >= 41 and set(said) <= {"Presented", "SurfaceLost", "NeedsResize", "TimedOut"}, said
    assert out[-4:-2][1].outcome == "Presented" and (out[-2] == 0xFF123456).all() and out[-1].errors == 0, out[-4:]
    counted += said.count("Presented")
finally:
    server.close()
print(f"windows: {counted} frames are what the X server has; one that goes costs only its target")
