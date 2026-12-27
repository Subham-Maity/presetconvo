"""Open, preview and export photos and videos."""
import io
import re
import shutil
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path

from PIL import Image, ImageCms, ImageOps

from .formats import write_cube

PHOTOS = {".jpg", ".jpeg", ".png", ".tif", ".tiff", ".webp", ".bmp"}
VIDEOS = {".mp4", ".mov", ".mkv", ".avi", ".m4v", ".webm", ".mts"}
_SRGB = ImageCms.createProfile("sRGB")
_QUIET = {"creationflags": getattr(subprocess, "CREATE_NO_WINDOW", 0)}


def open_photo(path):
    """PIL RGB image in sRGB, turned the right way up."""
    image = Image.open(path)
    icc = image.info.get("icc_profile")
    image = ImageOps.exif_transpose(image)
    if icc and image.mode in ("RGB", "RGBA"):
        try:
            image = ImageCms.profileToProfile(image.convert("RGB"), ImageCms.ImageCmsProfile(io.BytesIO(icc)), _SRGB,
                                              renderingIntent=ImageCms.Intent.RELATIVE_COLORIMETRIC)
        except ImageCms.PyCMSError:
            pass
    return image.convert("RGB")


def export_photo(source, lut, target):
    image = lut.apply_image(open_photo(source))
    icc = ImageCms.ImageCmsProfile(_SRGB).tobytes()
    extra = {"quality": 95, "subsampling": 0} if Path(target).suffix.lower() in (".jpg", ".jpeg") else {}
    image.save(target, icc_profile=icc, **extra)


def ffmpeg():
    found = shutil.which("ffmpeg")
    if found:
        return found
    import imageio_ffmpeg
    return imageio_ffmpeg.get_ffmpeg_exe()


@dataclass
class Video:
    path: Path
    width: int
    height: int
    fps: float
    seconds: float
    matrix: str      # colour matrix the file uses
    warning: str = ""

    @classmethod
    def open(cls, path):
        text = subprocess.run([ffmpeg(), "-hide_banner", "-i", str(path)], capture_output=True, **_QUIET
                              ).stderr.decode("utf-8", "replace")
        line = next((x for x in text.splitlines() if re.search(r"Stream #.*Video:", x) and "attached pic" not in x), "")
        size = re.search(r"\b(\d{2,5})x(\d{2,5})\b", line)
        if not size:
            raise ValueError("this file has no readable video")
        fps = re.search(r"([\d.]+) fps", line)
        length = re.search(r"Duration: (\d+):(\d+):([\d.]+)", text)
        seconds = sum(float(v) * k for v, k in zip(length.groups(), (3600, 60, 1))) if length else 0
        height = int(size[2])
        if "bt2020" in line:
            matrix = "bt2020"
        elif "bt709" in line:
            matrix = "bt709"
        elif re.search(r"smpte170m|bt470bg", line):
            matrix = "smpte170m"
        else:
            matrix = "bt709" if min(height, int(size[1])) >= 720 else "smpte170m"
        hdr = "smpte2084" in line or "arib-std-b67" in line
        video = cls(Path(path), int(size[1]), height, float(fps[1]) if fps else 25.0, seconds, matrix,
                    "HDR video: convert it to normal Rec.709 first, or colours will be wrong." if hdr else "")
        first = video.frame(0, 0)  # real size after rotation
        video.width, video.height = first.size
        return video

    def _filter(self, width):
        size = f"w={width}:h=-2:" if width else ""
        return f"scale={size}in_color_matrix={self.matrix}:flags=bicubic+accurate_rnd+full_chroma_int,format=rgb24"

    def frame(self, at=0.0, width=1280):
        width = min(width, self.width) if width else 0
        out = subprocess.run([ffmpeg(), "-v", "error", "-ss", f"{max(0, at):.3f}", "-i", str(self.path), "-an",
                              "-frames:v", "1", "-vf", self._filter(width), "-f", "image2pipe", "-c:v", "ppm", "-"],
                             capture_output=True, **_QUIET).stdout
        if not out:
            raise ValueError("could not read a frame at this position")
        return Image.open(io.BytesIO(out)).convert("RGB")

    def play(self, at=0.0, width=960):
        """Yield preview frames from a position until the end; close the generator to stop."""
        w = min(width, self.width) // 2 * 2
        h = self.frame(at, w).height
        p = subprocess.Popen([ffmpeg(), "-v", "error", "-ss", f"{at:.3f}", "-i", str(self.path), "-an", "-vf",
                              self._filter(w), "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
                             stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL, **_QUIET)
        try:
            while len(raw := p.stdout.read(w * h * 3)) == w * h * 3:
                yield Image.frombytes("RGB", (w, h), raw)
        finally:
            p.kill()
            p.stdout.close()
            p.wait()

    def export(self, lut, target, progress=lambda share: None, cancelled=lambda: False):
        """Write the graded video as H.264 with the original sound."""
        target = Path(target).resolve()
        if target == Path(self.path).resolve():
            raise ValueError("choose a different name; the original video is never overwritten")
        with tempfile.TemporaryDirectory() as tmp:
            write_cube(lut, Path(tmp) / "look.cube")  # relative name avoids ffmpeg path escaping
            vf = (f"scale=in_color_matrix={self.matrix}:flags=bicubic+accurate_rnd+full_chroma_int,format=gbrp10le,"
                  "lut3d=file=look.cube:interp=tetrahedral,"
                  "scale=trunc(iw/2)*2:trunc(ih/2)*2:out_color_matrix=bt709:out_range=tv:flags=bicubic+accurate_rnd,"
                  "format=yuv420p")
            p = subprocess.Popen([ffmpeg(), "-v", "error", "-y", "-i", str(Path(self.path).resolve()), "-map", "0:v:0",
                                  "-map", "0:a?", "-vf", vf, "-c:v", "libx264", "-crf", "16", "-preset", "medium",
                                  "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709",
                                  "-color_range", "tv", "-c:a", "aac", "-b:a", "256k", "-movflags", "+faststart",
                                  "-progress", "pipe:1", "-nostats", str(target)],
                                 cwd=tmp, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                                 text=True, encoding="utf-8", errors="replace", **_QUIET)
            log = []
            for line in p.stdout:
                if cancelled():
                    p.kill()
                    break
                if m := re.match(r"out_time_us=(\d+)", line):
                    progress(min(1, int(m[1]) / 1e6 / self.seconds) if self.seconds else 0)
                elif not re.match(r"\w+=", line):
                    log.append(line.strip())
            p.stdout.close()
            p.wait()
        if cancelled() or p.returncode:
            target.unlink(missing_ok=True)
            raise RuntimeError("cancelled" if cancelled() else "video export failed: " + " ".join(log[-3:]))
