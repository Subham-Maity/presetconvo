import subprocess
import sys

from presetlut.formats import read_lut

from conftest import ROOT


def run(*args):
    return subprocess.run([sys.executable, "-m", "presetlut", *map(str, args)], cwd=ROOT, capture_output=True,
                          text=True, encoding="utf-8")


def test_convert_match_apply(tmp_path, samples):
    r = run("convert", samples / "Warm Film.cube", samples / "Teal Orange.3dl", "-o", tmp_path, "-f", "cube17")
    assert r.returncode == 0 and "2 of 2" in r.stdout, r.stdout + r.stderr
    assert read_lut(tmp_path / "Teal Orange.cube").size == 17
    r = run("match", samples / "sample_photo.png", samples / "sample_photo_edited.png", "-o", tmp_path / "m.cube")
    assert r.returncode == 0 and "Same shot" in r.stdout, r.stderr
    r = run("apply", tmp_path / "m.cube", samples / "sample_photo.png", "-o", tmp_path / "out.jpg")
    assert r.returncode == 0 and (tmp_path / "out.jpg").stat().st_size > 50_000, r.stderr


def test_errors_are_readable(tmp_path, samples):
    r = run("convert", samples / "Warm Film.cube", "-o", samples)
    assert r.returncode == 1 and "overwrite" in r.stdout
    r = run("apply", tmp_path / "missing.cube", samples / "sample_photo.png", "-o", tmp_path / "x.png")
    assert r.returncode == 1 and r.stderr.startswith("Error:")
