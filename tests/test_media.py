import subprocess

import numpy as np
import pytest
from PIL import Image

from presetlut.formats import read_lut
from presetlut.media import Video, export_photo, ffmpeg


def arr(i):
    return np.asarray(i.convert("RGB"), float)


def test_photo_export(tmp_path, samples):
    lut = read_lut(samples / "Warm Film.cube")
    export_photo(samples / "sample_photo.png", lut, tmp_path / "out.png")
    want = lut.apply_image(Image.open(samples / "sample_photo.png").convert("RGB"))
    assert np.abs(arr(Image.open(tmp_path / "out.png")) - arr(want)).max() == 0


def test_video_colours_match_source(samples):
    frame = Video.open(samples / "sample_video.mp4").frame(0)
    assert np.abs(arr(frame) - arr(Image.open(samples / "sample_photo.png"))).mean() < 2


def test_video_export_matches_preview(tmp_path, samples):
    lut, video = read_lut(samples / "Warm Film.cube"), Video.open(samples / "sample_video.mp4")
    seen = []
    target = tmp_path / "it's a graded, video.mp4"
    video.export(lut, target, seen.append)
    out = Video.open(target)
    assert (out.width, out.height, round(out.fps)) == (1280, 720, 24)
    assert abs(out.seconds - video.seconds) < .1 and seen[-1] > .9
    for at in (0, 2):
        assert np.abs(arr(out.frame(at)) - arr(lut.apply_image(video.frame(at)))).mean() < 2
    info = subprocess.run([ffmpeg(), "-i", str(target)], capture_output=True).stderr.decode()
    assert "Audio: aac" in info and "bt709" in info


def test_play_and_stop(samples):
    frames = Video.open(samples / "sample_video.mp4").play(3, 640)
    assert next(frames).size == (640, 360)
    assert 15 < sum(1 for _ in frames) < 30


def test_original_is_protected_and_cancel_cleans_up(tmp_path, samples):
    lut, video = read_lut(samples / "Warm Film.cube"), Video.open(samples / "sample_video.mp4")
    with pytest.raises(ValueError):
        video.export(lut, samples / "sample_video.mp4")
    with pytest.raises(RuntimeError, match="cancelled"):
        video.export(lut, tmp_path / "x.mp4", cancelled=lambda: True)
    assert not (tmp_path / "x.mp4").exists()


def test_not_a_video(tmp_path):
    (tmp_path / "x.mp4").write_text("hello")
    with pytest.raises(ValueError):
        Video.open(tmp_path / "x.mp4")
