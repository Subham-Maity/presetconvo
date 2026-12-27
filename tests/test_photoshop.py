"""Needs Photoshop: run with  pytest -m photoshop"""
import tempfile

import numpy as np
import pytest
from PIL import Image

from presetlut import camera_raw as cr
from presetlut.looks import open_look

pytestmark = pytest.mark.photoshop


def test_sample_preset(samples):
    if not cr.photoshop_installed():
        pytest.skip("Photoshop is not installed")
    photo = np.asarray(Image.open(samples / "sample_photo.png").convert("RGB")).astype(np.uint16) * 257
    path = samples / "Sample Preset.xmp"
    look = open_look(path, cr.References([samples / "sample_photo.png"]))
    assert "grain" in look.notes[0]
    with tempfile.TemporaryDirectory() as tmp:
        real = cr.render(cr.photoshop(), cr.as_picture_settings(cr.read_preset(path), cr.LOCAL), photo, tmp) / 65535
    ours = look.lut(photo.reshape(-1, 3) / 65535).reshape(photo.shape)
    assert np.abs(real - photo / 65535).mean() * 255 > 3
    assert np.abs(real - ours).mean() * 255 < 2
