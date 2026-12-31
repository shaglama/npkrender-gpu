"""Scripts for tests/player.npk: calls of the renderer's interface, made in Python, and their answers. What it draws with is Mesa's lavapipe, a Vulkan device on the CPU, and Khronos' validation layer listens."""

from dataclasses import dataclass
import os
from pathlib import Path
import struct
import subprocess
import sys

import suite            # says where numpy is
import numpy as np

from frames import Frame

FORMATS = suite.enum("GpuPageFormat", "contracts/gpu_types.npk")
OUTCOMES = suite.enum("GpuOutcome", "contracts/gpu_types.npk")
FAULTS = suite.enum("GpuFaultKind", "contracts/gpu_types.npk")
REASONS = suite.enum("GpuRefusal", "plan/frame_validate.npk")
CODES = {0: "", 1: "Refused", 2: "OutOfMemory", 3: "Unsupported", 4: "Lost", 9: "another"}
TEXELS = {"R8Unorm": np.uint8, "LcdBgra8": "<u4", "Bgra8Premul": "<u4", "SlugCurveRgba16i": "<i2", "SlugBandRg16u": "<u2"}
MATRICES = ["Bt601", "Bt709", "Bt2020"]
VULKAN = suite.ROOT.parent / "npkvulkan"


def lavapipe() -> str:
    """The manifest of Mesa's CPU device, which has another name on every system."""
    for folder in "/usr/share/vulkan/icd.d", "/etc/vulkan/icd.d", "/usr/local/share/vulkan/icd.d":
        for path in sorted(Path(folder).glob("lvp_icd*.json")):
            return str(path)
    sys.exit("no lavapipe (package mesa-vulkan-drivers)")


def layer_folder() -> Path:
    for folder in suite.CACHE / "layer", Path("/usr/share/vulkan/explicit_layer.d"):
        if (folder / "VkLayer_khronos_validation.json").exists():
            return folder
    sys.exit("no VK_LAYER_KHRONOS_validation (package vulkan-validationlayers, or python3 tests/suite.py --references)")


def build_driver(*flags: str) -> Path:
    """npkvulkan's, in a folder of our own. Before tests are spread over processes: each of them would build it"""
    env = os.environ | {"NPKVULKAN_BUILD_DIR": str(suite.CACHE / "driver")}
    done = subprocess.run([VULKAN / "scripts/build_driver.sh", *flags], stdout=subprocess.PIPE, text=True, env=env)
    assert done.returncode == 0, "the driver of npkvulkan does not build"
    return Path(done.stdout.split()[-1])


@dataclass
class Shown:
    err: str
    outcome: str
    image: int
    age: int
    size: tuple = (0, 0)
    drawn: tuple = (0, 0, 0, 0)
    check_ns: int = 0
    plan_ns: int = 0
    encode_ns: int = 0
    wire_ns: int = 0
    draws: int = 0
    passes: int = 0
    record_bytes: int = 0
    layers: int = 0
    blurs: int = 0
    refusal: tuple = ()


@dataclass
class Counters:
    errors: int
    warnings: int
    pipelines: int
    sets: int
    memories: int
    things: int
    calls: int
    files: int


class Script:
    """Calls, whose answers `play` gives in the same order. Things are numbered from 1 on as they are made; a negative number is an id as the library has it. `deadline`: after so many
    milliseconds the driver is taken for dead; the usual two seconds are not enough where other tests want the machine, too."""

    def __init__(self, deadline: int = 20000):
        self.data, self.read = [struct.pack("<q", deadline)], []

    def call(self, op: int, *numbers: int, data: bytes = b"", read=lambda *a: a) -> None:
        self.data.append(struct.pack(f"<{2 + len(numbers)}q", op, len(numbers), *map(int, numbers)) + struct.pack("<q", len(data)) + data + bytes(-len(data) % 8))
        self.read.append(read)

    begun = staticmethod(lambda code, pid, seed, files, times: (CODES[code], pid, seed, files, struct.unpack("<4q", times) if times else ()))
    error = staticmethod(lambda code, *_: CODES[code])
    made = staticmethod(lambda code, thing, *_: (CODES[code], thing))

    def page(self, kind: str, w: int, h: int) -> None:
        self.call(1, FORMATS.index(kind), w, h, read=self.made)

    def write(self, page: int, x: int, y: int, texels: np.ndarray, stride: int | None = None, size: tuple | None = None) -> None:
        """Texels as rows of numbers, or of two or four numbers for outlines"""
        h, w = texels.shape[:2]
        data = texels.tobytes()
        self.call(2, page, x, y, *(size or (w, h)), stride or len(data) // max(h, 1), data=data, read=self.error)

    def picture(self, page: int, kind: str, texels: np.ndarray) -> None:
        """A page that is as large as its texels; `page` is the number that it gets"""
        self.page(kind, texels.shape[1], texels.shape[0])
        self.write(page, 0, 0, texels)

    def plane(self, page: int, plane: int, data: bytes, stride: int) -> None:
        self.call(3, page, plane, stride, data=data, read=self.error)

    def destroy_page(self, page: int) -> None:
        self.call(4, page, read=self.error)

    def external(self) -> None:
        self.call(5, read=self.made)

    def show(self, external: int, page: int, matrix: str = "Bt709", full: bool = False, center: tuple = (False, True)) -> None:
        self.call(6, external, page, MATRICES.index(matrix), full | center[0] << 1 | center[1] << 2, read=self.error)

    def destroy_external(self, external: int) -> None:
        self.call(7, external, read=self.error)

    def custom(self, shader: bytes, params: int) -> None:
        self.call(8, params, data=shader, read=self.made)

    def replace_custom(self, custom: int, shader: bytes, params: int) -> None:
        self.call(9, custom, params, data=shader, read=self.error)

    def destroy_custom(self, custom: int) -> None:
        self.call(10, custom, read=self.error)

    def headless(self, w: int, h: int) -> None:
        self.call(11, w, h, read=self.made)

    def window(self, xid: int, w: int, h: int, newest: bool = True) -> None:
        self.call(12, xid, w, h, newest, read=self.made)

    def shared(self, fourcc: int, modifiers: list[int], w: int, h: int) -> None:
        self.call(13, fourcc, w, h, data=struct.pack(f"<{len(modifiers)}q", *modifiers), read=self.made)

    def resize(self, target: int, w: int, h: int) -> None:
        self.call(14, target, w, h, read=self.error)

    def destroy_target(self, target: int) -> None:
        self.call(15, target, read=self.error)

    @staticmethod
    def shown(code: int, outcome: int, image: int, age: int, data: bytes) -> Shown:
        v = struct.unpack(f"<{len(data) // 8}q", data)
        if code:
            return Shown(CODES[code], "", -1, age, v[:2], refusal=(REASONS[v[2]], v[3]) if v else ())
        return Shown("", OUTCOMES[outcome], image, age, v[:2], v[2:6], *v[6:]) if v else Shown("", OUTCOMES[outcome], image, age)

    def frame(self, target: int, frame: Frame) -> None:
        self.call(16, target, data=frame.packed(), read=self.shown)

    def again(self, target: int, repaint: tuple = (-262144, -262144, 262144, 262144)) -> None:
        self.call(17, target, *repaint, read=self.shown)

    def host_frame(self, target: int, frame: Frame, changed: list, holds: int = 2) -> None:
        """As a host does it with an image of a pool: `changed` are the five rectangles that have to be drawn when its pixels are 0, 1, ... frames old, and its window system holds so many images"""
        self.call(30, target, holds, data=struct.pack("<20q", *(int(v) for r in changed for v in r)) + frame.packed(), read=self.shown)

    def pixels(self, target: int, w: int, h: int) -> None:
        self.call(18, target, w, h, read=lambda code, _w, _h, _z, data: CODES[code] if code else np.frombuffer(data, "<u4").reshape(h, w))

    def counters(self) -> None:
        self.call(19, read=lambda code, _a, _b, _c, data: Counters(*struct.unpack("<8q", data)))

    def caps(self) -> None:
        names = "is_software", "lcd_dual_source", "can_present_x11", "can_export_dmabuf", "same_device_as_display", "implicit_sync", "present_is_copy", "validation", "max_side"
        self.call(20, read=lambda _code, version, _b, _c, data: dict(zip(names, struct.unpack("<9q", data)), api_version=version))

    def quality(self, full: bool) -> None:
        self.call(21, not full, read=self.error)

    def cancel(self, target: int) -> None:
        self.call(22, target, read=lambda code, outcome, age, width, _: (CODES[code], OUTCOMES[outcome], age, width))

    def image(self, target: int, image: int) -> None:
        self.call(23, target, image, read=lambda code, file, _b, _c, data: (CODES[code], *struct.unpack_from("<6q", data), data[48:]) if data else (CODES[code],))

    def submitted(self, target: int, image: int) -> None:
        self.call(24, target, image, read=self.error)

    def released(self, target: int, image: int) -> None:
        self.call(25, target, image, read=self.error)

    def kill(self, signal: int) -> None:
        self.call(26, signal, read=lambda code, pid, *_: pid)

    def fault(self) -> None:
        """Whether the device is lost, why, the seed for the next one, open files, calls to the driver so far, and the words for a log"""
        self.call(27, read=lambda lost, kind, seed, files, data: (bool(lost), FAULTS[kind], seed, files, struct.unpack_from("<q", data)[0], data[8:].decode()))

    def plant(self, what: int, value: int = 0) -> None:
        """For the driver that is built with faults: 1 crashes, 2 sleeps for so many ms, 3 spoils the ring, 5 loses the device, 6 answers this number"""
        self.call(31, what, value, read=self.error)

    def restart(self, deadline: int = 0) -> None:
        """The end of this renderer, and the beginning of the next. The answer is that of the new one."""
        self.call(28, deadline, read=self.begun)

    def sleep(self, ms: int) -> None:
        self.call(29, ms, read=self.error)


def play(program: suite.Program, script: Script, level: str = "O2", validation: bool = True, cache: Path | str = suite.CACHE / "compiled", driver: Path = suite.CACHE / "driver/npkvk_drv", visual: int = 0, **more: str) -> list:
    """The answers. The first is that of the start: what went wrong, the driver's process, the seed, how many files are open, and the
    nanoseconds until there was a device, of the longest step after that and of all of them, and how many steps there were. `visual` is that of windows, `more` are variables for the driver."""
    env = {"VK_DRIVER_FILES": lavapipe(), "LP_NUM_THREADS": "2", "VK_LOADER_LAYERS_DISABLE": "~implicit~"}
    if validation:
        env |= {"VK_INSTANCE_LAYERS": "VK_LAYER_KHRONOS_validation", "VK_LAYER_PATH": str(layer_folder())}
    if cache:
        Path(cache).mkdir(parents=True, exist_ok=True)
    path = program.folder / f"script-{os.getpid()}-{level}"
    path.write_bytes(b"".join(script.data))
    out = program.run(driver, path, "\n".join(f"{k}={v}" for k, v in (env | more).items()), cache or "", visual, level=level)
    path.unlink()
    read = [script.begun] + script.read
    answers, at = [], 0
    while at < len(out):
        size, *numbers = struct.unpack_from("<5q", out, at)
        answers.append(read[len(answers)](*numbers, out[at + 40:at + 40 + size]))
        at += 40 + size
    assert at == len(out), "half an answer"
    return answers
