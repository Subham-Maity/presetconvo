"""Open any supported look file as a LUT."""
import sys
from dataclasses import dataclass, field
from pathlib import Path

from . import camera_raw, dng
from .formats import read_lut
from .lut import Lut
from .match import lut_from_pair

ROOT = Path(__file__).resolve().parent.parent
LOOKS = {".xmp", ".dng", ".cube", ".3dl", ".png"}


@dataclass
class Look:
    lut: Lut
    notes: list = field(default_factory=list)
    needs_photoshop: bool = False


def reference_photos():
    """Your own photos in `references/`, else the bundled sample."""
    places = [ROOT]
    if getattr(sys, "frozen", False):  # next to the .exe, or in the project it was built from
        exe = Path(sys.executable).resolve().parent
        places = [exe, exe.parent.parent]
    for place in places:
        own = sorted(p for p in (place / "references").glob("*") if p.suffix.lower() in (".png", ".jpg", ".jpeg"))
        if own:
            return own
    return [ROOT / "samples" / "sample_photo.png"]


def open_look(path, refs=None, progress=lambda done, total: None):
    path = Path(path)
    ext = path.suffix.lower()
    if ext not in LOOKS:
        raise ValueError(f"{ext or 'this file'} is not a supported look file")
    if ext not in (".xmp", ".dng"):
        return Look(read_lut(path))
    xmp = camera_raw.read_preset(path) if ext == ".xmp" else dng.read_edit(path)
    if xmp and (ext == ".xmp" or camera_raw.photoshop_installed()):
        refs = refs or camera_raw.References(reference_photos())
        lut = camera_raw.lut_from_settings(xmp, refs, path.stem, progress)
        skipped = camera_raw.left_out(xmp)
        return Look(lut, [f"Not possible in a LUT: {', '.join(skipped)}"] if skipped else [], True)
    original, edited = dng.read_pictures(path)
    return Look(lut_from_pair(original, edited, title=path.stem),
                ["Measured from the DNG's own preview, so colours missing from that photo are estimated"])
