"""Lightroom DNG files: the saved edit, the original pixels and the edited preview."""
import io

import numpy as np
import tifffile
from PIL import Image

RGB, YCBCR, LINEAR_RAW = 2, 6, 34892


def _pages(tf):
    for page in tf.pages:
        yield page
        yield from page.pages or []


def _tag(page, name, default=None):
    t = page.tags.get(name)
    return t.value if t is not None else default


def _is_main(page):
    return int(_tag(page, "NewSubfileType", 1)) == 0


def _developed(page):
    """True if the DNG was made from a JPEG/PNG, so it stores normal 8-bit colours instead of camera raw."""
    bits = _tag(page, "BitsPerSample", 16)
    bits = bits[0] if isinstance(bits, tuple) else bits
    return int(_tag(page, "PhotometricInterpretation", 0)) == LINEAR_RAW and bits == 8 and page.samplesperpixel >= 3


def read_edit(path):
    """The Camera Raw settings saved in the DNG, or None if they cannot be measured on a chart."""
    with tifffile.TiffFile(path) as tf:
        main = next((p for p in _pages(tf) if _is_main(p)), None)
        xmp = _tag(tf.pages[0], "XMP")
        if main is None or xmp is None or not _developed(main):
            return None
    xmp = xmp.decode("utf-8", "replace") if isinstance(xmp, bytes) else xmp
    return xmp if 'crs:HasSettings="True"' in xmp else None


def read_pictures(path):
    """(original, edited preview) as PIL images."""
    with tifffile.TiffFile(path) as tf:
        pages = list(_pages(tf))
        previews = [p for p in pages if int(_tag(p, "NewSubfileType", 0)) & 1
                    and int(_tag(p, "PhotometricInterpretation", 0)) in (RGB, YCBCR)]
        if not previews:
            raise ValueError("no edited preview inside; export it from Lightroom as a DNG with your edit")
        best = max(previews, key=lambda p: p.imagewidth)
        if int(_tag(best, "Compression", 1)) in (6, 7) and len(best.dataoffsets) == 1:
            tf.filehandle.seek(best.dataoffsets[0])
            edited = Image.open(io.BytesIO(tf.filehandle.read(best.databytecounts[0]))).convert("RGB")
        else:
            a = best.asarray()[..., :3]
            edited = Image.fromarray(a if a.dtype == np.uint8 else (a // 257).astype(np.uint8))
        main = next((p for p in pages if _is_main(p)), None)
        if main is not None and _developed(main):
            original = Image.fromarray(main.asarray()[..., :3].astype(np.uint8))
        else:
            try:
                import rawpy
            except ImportError:
                raise ValueError("this is a camera-raw DNG; run  pip install rawpy  to read it") from None
            with rawpy.imread(str(path)) as raw:
                original = Image.fromarray(raw.postprocess(use_camera_wb=True, output_bps=8))
    if abs(original.width / original.height - edited.width / edited.height) > 0.01:
        raise ValueError("the edit is cropped or rotated; remove the crop in Lightroom and export again")
    return original, edited
