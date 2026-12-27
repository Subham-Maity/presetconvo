"""LUT files must mean the same thing to other programs. ffmpeg is the independent judge."""
import subprocess

import numpy as np
import pytest
from PIL import Image

from presetlut.formats import WRITERS, read_lut, safe_name, write_lut
from presetlut.lut import Lut
from presetlut.media import ffmpeg


def strong(x):  # different per channel, so any swapped axis is caught
    return np.stack([x[:, 0] ** .8 * .9 + .1 * x[:, 1], x[:, 1] ** 1.3 * .8 + .05, x[:, 2] * .6 + .2 * x[:, 0]], 1)


def diff(a, b):
    return np.abs(np.asarray(a.convert("RGB"), float) - np.asarray(b.convert("RGB"), float)).mean()


@pytest.mark.parametrize("name", WRITERS)
def test_round_trip_and_ffmpeg_agree(name, tmp_path, samples):
    ext, kind, size = WRITERS[name]
    lut = Lut.from_function(strong, size, "Strong 🟤 look")
    path = tmp_path / f"look{ext}"
    write_lut(lut, path, kind, size)
    assert np.abs(read_lut(path).table - lut.table).max() < .003

    if kind == "3dl":  # ffmpeg only reads 17-point .3dl files
        lut = lut.resized(17)
        write_lut(lut, path, kind, 17)
    photo = Image.open(samples / "sample_photo.png").convert("RGB")
    ours = lut.apply_image(photo)
    out = tmp_path / "ffmpeg.png"
    inputs = ["-i", str(samples / "sample_photo.png")]
    if kind == "hald":
        inputs += ["-i", "look.png", "-filter_complex", "[0][1]haldclut=interp=trilinear"]
    else:
        inputs += ["-vf", f"format=gbrp,lut3d=look{ext}:interp=trilinear"]
    subprocess.run([ffmpeg(), "-v", "error", "-y", *inputs, "-frames:v", "1", str(out)], cwd=tmp_path, check=True)
    assert diff(photo, ours) > 10
    assert diff(ours, Image.open(out)) < 1


def test_cube_variants(tmp_path):
    f = tmp_path / "a.cube"
    f.write_text("# comment\nLUT_1D_SIZE 3\nLUT_1D_INPUT_RANGE 0 1\n0 0 0\n0.25 0.5 0.75\n1 1 1\n")
    assert np.allclose(read_lut(f)(np.array([[.5, .5, .5]])), [[.25, .5, .75]], atol=.01)
    rows = "\n".join(f"{r} {g} {b}" for b in (0, 1) for g in (0, 1) for r in (0, 1))
    f.write_text(f"LUT_3D_SIZE 2\nDOMAIN_MIN 0 0 0\nDOMAIN_MAX 2 2 2\n{rows}\n")
    assert np.allclose(read_lut(f)(np.array([[1, .5, 0]])), [[.5, .25, 0]], atol=.01)


@pytest.mark.parametrize("name", ["bad.cube", "bad.3dl"])
def test_broken_files_are_rejected(name, tmp_path):
    (tmp_path / name).write_text("LUT_3D_SIZE 4\n0 0 0\n1 1 1\n")
    with pytest.raises(ValueError):
        read_lut(tmp_path / name)


def test_names():
    assert safe_name("brown 🟤") == "brown"
    assert safe_name("🟤") == "LUT"
    assert safe_name('a/b: "é"') == "a-b- -e-"
