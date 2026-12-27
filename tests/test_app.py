"""Drives the real window without showing it."""
import time

import numpy as np
import pytest
from PySide6.QtWidgets import QApplication, QMessageBox

from presetlut import app as ui
from presetlut.formats import read_lut


@pytest.fixture(scope="module")
def qt():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def window(qt, monkeypatch):
    warnings = []
    monkeypatch.setattr(QMessageBox, "warning", lambda *a: warnings.append(a[-1]))
    w = ui.Window()
    w.warnings = warnings
    w.show()
    yield w
    w.close()


def wait(qt, w, done=lambda: True, seconds=30):
    end = time.time() + seconds
    while (w.job or not done()) and time.time() < end:
        qt.processEvents()
        time.sleep(.005)
    assert not w.job and done()


def pixels(image):
    return np.frombuffer(image.constBits(), np.uint8).astype(float)


def change(w):
    return np.abs(pixels(w.view.before) - pixels(w.view.after)).mean()


def test_look_sliders_and_save(qt, window, samples, tmp_path):
    assert change(window) == 0
    window.open_look(samples / "Warm Film.cube")
    wait(qt, window)
    full = change(window)
    assert full > 3
    window.sliders["strength"].setValue(50)
    assert .3 * full < change(window) < .7 * full
    window.write(tmp_path / "half.cube", "cube", 33)
    saved = read_lut(tmp_path / "half.cube").apply_image(window.picture)
    assert np.abs(np.asarray(saved, float) - pixels(window.view.after).reshape(720, 1280, 3)).max() <= 1
    window.reset()
    assert change(window) == pytest.approx(full)


def test_slider_is_real_time(window):
    start = time.time()
    for v in range(1, 21):
        window.sliders["exposure"].setValue(v)
    assert (time.time() - start) / 20 < .12


def test_match(qt, window, samples):
    window.match(samples / "sample_photo_edited.png")
    wait(qt, window)
    assert window.view.target and "Same shot" in window.look_label.text()
    window.grab()


def test_video_playback(qt, window, samples):
    window.open_media(samples / "sample_video.mp4")
    window.open_look(samples / "Warm Film.cube")
    wait(qt, window)
    window.toggle_play()
    wait(qt, window, lambda: window.seek.value() > 200)
    assert change(window) > 3
    window.toggle_play()
    assert window.player is None


def test_folder_and_errors(qt, window, samples, tmp_path):
    (tmp_path / "broken.cube").write_text("nope")
    out = tmp_path / "out"
    out.mkdir()
    window.run_folder([samples / "Teal Orange.3dl", tmp_path / "broken.cube"], out)
    wait(qt, window)
    assert (out / "Teal Orange.cube").exists() and "broken.cube" in window.warnings[-1]
    window.open_any(str(tmp_path / "broken.cube"))
    wait(qt, window)
    assert "valid .cube" in window.warnings[-1]
