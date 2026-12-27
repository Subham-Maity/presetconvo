import numpy as np
import pytest
import tifffile
from PIL import Image

from presetlut import dng
from presetlut.adjust import Adjust
from presetlut.formats import read_lut
from presetlut.lut import Lut, nodes, to_array
from presetlut.match import lut_from_pictures, to_oklab


def error(a, b):
    return np.abs(to_array(a) - to_array(b)).mean() * 255


def test_same_shot_recovers_the_edit(samples):
    before, after = (Image.open(samples / f"sample_photo{s}.png").convert("RGB") for s in ("", "_edited"))
    lut, same = lut_from_pictures(before, after)
    assert same
    assert error(before, after) > 4
    assert error(lut.apply_image(before), after) < 1
    grey = np.repeat(np.linspace(0, 1, 256)[:, None], 3, 1)
    assert np.diff(lut(grey).mean(1)).min() > -.002  # no tone reversals, so no banding


def test_different_picture_moves_towards_reference(samples):
    left = Image.open(samples / "sample_photo.png").convert("RGB")
    ref = read_lut(samples / "Warm Film.cube").apply_image(left.crop((0, 0, 700, 400)).rotate(180))
    lut, same = lut_from_pictures(left, ref)
    assert not same
    mean = lambda i: to_oklab(to_array(i)).mean(0)
    assert np.linalg.norm(mean(lut.apply_image(left)) - mean(ref)) < .35 * np.linalg.norm(mean(left) - mean(ref))


def test_flat_pictures_do_not_crash():
    a, b = Image.new("RGB", (64, 64), (90, 90, 90)), Image.new("RGB", (64, 64), (140, 100, 70))
    lut, _ = lut_from_pictures(a, b)
    assert np.isfinite(lut.table).all()
    assert np.allclose(lut(np.array([[90, 90, 90]]) / 255) * 255, [[140, 100, 70]], atol=6)


def test_sliders(samples):
    look, x = read_lut(samples / "Warm Film.cube"), nodes(9)
    assert np.allclose(Adjust().bake(look).table, look.table)
    assert np.allclose(Adjust(strength=0).bake(look)(x), x, atol=1e-6)
    grey = np.repeat(np.linspace(.05, .95, 19)[:, None], 3, 1)
    base = Lut.identity()
    for key, low in (("exposure", True), ("highlights", True), ("shadows", True)):
        up, down = (Adjust(**{key: v}).bake(base)(grey).mean() for v in (60, -60))
        assert up > .5 > down, key
    warm = Adjust(temperature=60).bake(base)(grey)
    assert (warm[5:12, 0] > warm[5:12, 2]).all()
    assert np.ptp(Adjust(saturation=-100).bake(base)(nodes(33)), axis=1).max() < .002
    for key in ("contrast", "exposure", "highlights", "shadows"):
        for v in (-100, 100):
            assert np.diff(Adjust(**{key: v}).bake(base)(grey).mean(1)).min() > -1e-3, (key, v)


def test_dng_with_edited_preview(tmp_path, samples):
    before, after = (Image.open(samples / f"sample_photo{s}.png").convert("RGB") for s in ("", "_edited"))
    path = tmp_path / "edit.dng"
    with tifffile.TiffWriter(path) as tw:
        tw.write(np.asarray(after), photometric="rgb", subfiletype=1, subifds=1, metadata=None)
        tw.write(np.asarray(before), photometric=34892, planarconfig="contig", subfiletype=0, metadata=None)
    original, edited = dng.read_pictures(path)
    assert error(original, before) == 0 and error(edited, after) == 0
    from presetlut.looks import open_look
    look = open_look(path)
    assert error(look.lut.apply_image(before), after) < 1


def test_unsupported_file(tmp_path):
    from presetlut.looks import open_look
    with pytest.raises(ValueError):
        open_look(tmp_path / "x.docx")


def test_waits_while_photoshop_is_busy(monkeypatch):
    from presetlut import camera_raw as cr
    monkeypatch.setattr(cr.time, "sleep", lambda s: None)

    class Refused(Exception):
        hresult = -2147418111

    answers = [Refused(), Refused(), "ok"]

    def call():
        answer = answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer

    assert cr.when_free(call) == "ok"
    with pytest.raises(Refused):
        cr.when_free(lambda: (_ for _ in ()).throw(Refused()), seconds=0)
