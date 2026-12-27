"""Read and write LUT files: .cube, .3dl and HALD images."""
import re
import unicodedata
from pathlib import Path

import numpy as np
from PIL import Image

from .lut import Lut, sample

WRITERS = {  # label -> (extension, writer key, grid size)
    ".cube 33 (Premiere, Resolve, Photoshop)": (".cube", "cube", 33),
    ".cube 65 (highest quality)": (".cube", "cube", 65),
    ".cube 17 (small, for cameras and apps)": (".cube", "cube", 17),
    ".3dl 33 (older Resolve, Flame, Lustre)": (".3dl", "3dl", 33),
    "HALD image .png (Lightroom, Darktable, ffmpeg)": (".png", "hald", 64),
}


def safe_name(name):
    """Plain ASCII file name: emoji and accents can stop a LUT from loading."""
    t = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode()
    return re.sub(r"\s+", " ", re.sub(r'[<>:"/\\|?*]', "-", t)).strip(" .") or "LUT"


def read_cube(path):
    title, size1, size3, rows = Path(path).stem, 0, 0, []
    lo, hi, ranges = np.zeros(3), np.ones(3), {}
    for line in Path(path).read_text(encoding="utf-8-sig", errors="replace").splitlines():
        p = line.split("#")[0].split()
        if not p:
            continue
        key = p[0].upper()
        if key == "LUT_1D_SIZE":
            size1 = int(p[1])
        elif key == "LUT_3D_SIZE":
            size3 = int(p[1])
        elif key == "DOMAIN_MIN":
            lo = np.array(p[1:4], float)
        elif key == "DOMAIN_MAX":
            hi = np.array(p[1:4], float)
        elif key in ("LUT_1D_INPUT_RANGE", "LUT_3D_INPUT_RANGE"):
            ranges[key[4:6]] = float(p[1]), float(p[2])
        elif re.match(r"^[-+.\d]", p[0]):
            rows.append([float(v) for v in p[:3]])
    rows = np.array(rows, float)
    if not (size1 or size3) or rows.shape != (size1 + size3 ** 3, 3):
        raise ValueError(f"not a valid .cube file (found {len(rows)} colour rows)")

    def scaled(x, kind):
        a, b = ranges.get(kind, (lo, hi))
        return np.clip((x - a) / (np.asarray(b) - a), 0, 1)

    def curve(x):
        g = np.linspace(0, 1, size1)
        x = scaled(x, "1D")
        return np.stack([np.interp(x[:, c], g, rows[:size1, c]) for c in range(3)], 1)

    if not size3:
        return Lut.from_function(curve, 65, title)
    table = rows[size1:].reshape(size3, size3, size3, 3).transpose(2, 1, 0, 3)
    plain = not size1 and np.allclose(ranges.get("3D", (0, 1)), (0, 1)) and np.allclose(lo, 0) and np.allclose(hi, 1)
    if plain:
        return Lut(np.clip(table, 0, 1), title)
    first = curve if size1 else (lambda x: x)
    return Lut.from_function(lambda x: sample(table, scaled(first(x), "3D")), max(33, size3), title)


def write_cube(lut, path):
    # No DOMAIN lines: 0..1 is the default, and Resolve uses another keyword for them
    with open(path, "w", encoding="ascii", newline="\n") as f:
        f.write(f'TITLE "{safe_name(lut.title)}"\nLUT_3D_SIZE {lut.size}\n')
        np.savetxt(f, lut.table.transpose(2, 1, 0, 3).reshape(-1, 3), fmt="%.6f")  # red fastest


def read_3dl(path):
    rows = []
    for line in Path(path).read_text(encoding="utf-8-sig", errors="replace").splitlines():
        p = line.split("#")[0].split()
        if len(p) == 3 and all(re.fullmatch(r"\d+", v) for v in p):
            rows.append([int(v) for v in p])
    n = round(len(rows) ** (1 / 3))
    if n < 2 or n ** 3 != len(rows):
        raise ValueError("not a valid .3dl file")
    rows = np.array(rows, float)
    top = next(2 ** b - 1 for b in (8, 10, 12, 16) if rows.max() <= 2 ** b - 1)
    return Lut((rows / top).reshape(n, n, n, 3), Path(path).stem)  # blue fastest


def write_3dl(lut, path):
    mesh = np.round(np.linspace(0, 1023, lut.size)).astype(int)
    with open(path, "w", encoding="ascii", newline="\n") as f:
        f.write(" ".join(map(str, mesh)) + "\n")
        np.savetxt(f, np.round(lut.table.reshape(-1, 3) * 4095), fmt="%d")


def hald_level(image):
    """HALD level if the picture has HALD dimensions, else 0."""
    level = round(image.width ** (1 / 3))
    return level if image.width == image.height == level ** 3 and level >= 4 else 0


def read_hald(path):
    image = Image.open(path).convert("RGB")
    level = hald_level(image)
    if not level:
        raise ValueError("not a HALD image (it must keep its original size, for example 512 x 512)")
    n = level * level
    table = np.asarray(image, float).reshape(n, n, n, 3).transpose(2, 1, 0, 3) / 255
    return Lut(table, Path(path).stem)


def write_hald(lut, path):
    n = lut.size  # 64 -> 512 x 512
    side = round(n ** 1.5)
    if side * side != n ** 3:
        raise ValueError("a HALD image needs a grid of 16, 25, 36, 49 or 64")
    px = np.round(lut.table.transpose(2, 1, 0, 3).reshape(side, side, 3) * 255).astype(np.uint8)
    Image.fromarray(px).save(path)


def read_lut(path):
    ext = Path(path).suffix.lower()
    return {".cube": read_cube, ".3dl": read_3dl}.get(ext, read_hald)(path)


def write_lut(lut, path, kind, size):
    {"cube": write_cube, "3dl": write_3dl, "hald": write_hald}[kind](lut.resized(size), path)
