"""Create the sample photo, video and looks (all generated, free to use)."""
import subprocess
import sys
import tempfile
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from presetlut.adjust import Adjust  # noqa: E402
from presetlut.formats import write_cube, write_lut  # noqa: E402
from presetlut.lut import Lut  # noqa: E402
from presetlut.media import ffmpeg  # noqa: E402

W, H, OUT = 1280, 720, ROOT / "samples"
CHART = ("735244 c29682 627a9d 576c43 8580b1 67bdaa d67e2c 505ba6 c15a63 5e3c6c 9dbc40 e0a32e "
         "383d96 469449 af363c e7c71f bb5695 0885a1 f3f3f2 c8c8c8 a0a0a0 7a7a79 555555 343434").split()
SKIN = "f2d3bc e0ac86 c68a5f a5694a 7c4a32 4d2e21".split()


def noise(rng, w, h, cells):
    small = Image.fromarray((rng.random((cells, cells * 2)) * 255).astype(np.uint8))
    return np.asarray(small.resize((w, h), Image.BICUBIC), float) / 255


def scene(t=0.0):
    """Sunset lake with a colour chart; t (0..1) moves the sun and the clouds."""
    rng = np.random.default_rng(4)
    y, x = np.mgrid[0:H, 0:W] / [[[H]], [[W]]]
    sky = np.array([.20, .36, .62]) * (1 - y[..., None] * 1.7) + np.array([1.0, .66, .38]) * y[..., None] * 1.7
    clouds = sum(noise(rng, W * 2, H, c) * k for c, k in ((4, .5), (9, .3), (22, .2)))
    clouds = clouds[:, int(t * 200):int(t * 200) + W]
    img = sky + np.clip(clouds - .5, 0, 1)[..., None] * [1.5, 1.3, 1.2] * (1 - y[..., None])
    sun = np.hypot((x - .68 - .06 * t) * W / H, y - .34)
    img += np.exp(-(sun / .05) ** 2)[..., None] * [1, .9, .7] + np.exp(-sun / .22)[..., None] * [.4, .22, .08]
    for base, height, cells, colour in ((.40, .16, 7, (.33, .38, .50)), (.50, .15, 12, (.17, .26, .24))):
        ridge = base - height * (noise(rng, W, 8, cells)[4] - .45)
        img = np.where((y > ridge)[..., None], np.array(colour) * (1.15 - .5 * y[..., None]), img)
    lake = y > .56
    mirror = img[np.clip(((1.12 - y[:, 0]) * H).astype(int), 0, H - 1)]
    ripple = (noise(rng, W, H, 90) - .5) * .16
    img = np.where(lake[..., None], mirror * .62 + ripple[..., None] + [.0, .03, .06], img)
    grass = noise(rng, W, H, 160)
    img = np.where((y > .74 + .03 * np.sin(x * 7))[..., None],
                   np.array([.24, .36, .10]) * (.45 + grass[..., None]), img)
    pic = Image.fromarray((np.clip(img, 0, 1) * 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(.6))
    d = ImageDraw.Draw(pic)
    for i, c in enumerate(CHART):
        a, b = 40 + i % 6 * 46, 520 + i // 6 * 46
        d.rectangle([a, b, a + 41, b + 41], fill="#" + c)
    for i, c in enumerate(SKIN):
        d.ellipse([380 + i * 72, 590, 442 + i * 72, 652], fill="#" + c)
    for i in range(420):
        v = round(i / 419 * 255)
        d.line([820 + i, 600, 820 + i, 645], fill=(v, v, v))
    return pic


def main():
    OUT.mkdir(exist_ok=True)
    photo = scene()
    photo.save(OUT / "sample_photo.png")
    warm = Adjust(contrast=35, temperature=45, saturation=-18, shadows=25).bake(Lut.identity(33), 33)
    warm.title = "Warm Film"
    teal = Lut.from_function(lambda v: v + (np.array([-.05, .02, .07]) * (1 - v) + np.array([.08, .02, -.07]) * v)
                             * np.sin(np.pi * np.clip(v.mean(1, keepdims=True), 0, 1)), 33, "Teal Orange")
    write_cube(warm, OUT / "Warm Film.cube")
    write_lut(teal, OUT / "Teal Orange.3dl", "3dl", 33)
    write_lut(teal, OUT / "Teal Orange HALD.png", "hald", 64)
    teal.apply_image(photo).save(OUT / "sample_photo_edited.png")
    with tempfile.TemporaryDirectory() as tmp:
        for i in range(96):
            scene(i / 96).save(Path(tmp) / f"{i:03}.png")
        subprocess.run([ffmpeg(), "-v", "error", "-y", "-framerate", "24", "-i", f"{tmp}/%03d.png", "-f", "lavfi", "-i",
                        "sine=frequency=330:duration=4", "-vf",
                        "scale=out_color_matrix=bt709:out_range=tv:flags=bicubic+accurate_rnd,format=yuv420p",
                        "-c:v", "libx264", "-crf", "16", "-colorspace", "bt709", "-color_primaries", "bt709",
                        "-color_trc", "bt709", "-af", "volume=0.1", "-c:a", "aac", "-shortest",
                        str(OUT / "sample_video.mp4")], check=True)


if __name__ == "__main__":
    main()
