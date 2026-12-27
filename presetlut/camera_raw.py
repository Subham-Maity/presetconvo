"""Render Lightroom / Camera Raw presets with Photoshop's own Camera Raw and measure the result.

A chart of 35,937 colours gives the colour change. Shadows, highlights, whites, blacks and
dehaze react to the whole picture, so real photos are rendered too and correct the brightness.
"""
import re
import sys
import tempfile
import time
from pathlib import Path

import numpy as np
import tifffile
from PIL import Image, ImageCms

from .lut import Lut, nodes
from .match import SmoothFit

SIZE = 33
PATCH = 8  # chart square, pixels
SRGB = ImageCms.ImageCmsProfile(ImageCms.createProfile("sRGB")).tobytes()

# These depend on neighbouring pixels or position, so no LUT can hold them
LOCAL = ("Texture", "Sharpness", "LuminanceSmoothing", "ColorNoiseReduction", "GrainAmount", "PostCropVignetteAmount",
         "VignetteAmount", "Glow", "LensProfileEnable", "LensManualDistortionAmount", "AutoLateralCA",
         "DefringePurpleAmount", "DefringeGreenAmount", "HDREditMode")
# Only their overall brightness effect can be kept
PARTLY = ("Clarity2012", "Dehaze")


class PhotoshopMissing(RuntimeError):
    pass


def photoshop():
    if sys.platform != "win32":
        raise PhotoshopMissing("Presets need Photoshop on Windows")
    import pythoncom
    import win32com.client
    pythoncom.CoInitialize()  # may be called from a worker thread
    reason = None
    for connect in (win32com.client.GetActiveObject, win32com.client.Dispatch):
        try:
            return when_free(lambda: connect("Photoshop.Application"))
        except Exception as e:
            reason = e
    raise PhotoshopMissing(f"Presets (.xmp) need Photoshop. Install or open it, then try again ({reason})")


def when_free(call, seconds=30):
    """Photoshop refuses requests while it is busy or shows a dialog, so keep trying for a while."""
    refused = (-2147418111, -2147417846)  # RPC_E_CALL_REJECTED, RPC_E_SERVERCALL_RETRYLATER
    end = time.monotonic() + seconds
    while True:
        try:
            return call()
        except Exception as e:
            if getattr(e, "hresult", None) not in refused or time.monotonic() > end:
                raise
            time.sleep(0.5)


def photoshop_installed():
    if sys.platform != "win32":
        return False
    import winreg
    try:
        winreg.CloseKey(winreg.OpenKey(winreg.HKEY_CLASSES_ROOT, "Photoshop.Application"))
        return True
    except OSError:
        return False


def read_preset(path):
    xmp = Path(path).read_text(encoding="utf-8-sig")
    if 'crs:HasSettings="True"' not in xmp:
        raise ValueError("no Camera Raw settings inside this .xmp")
    return xmp


def left_out(xmp):
    """Human-readable list of preset settings a LUT cannot carry."""
    show = {"Texture": "texture", "Sharpness": "sharpening", "GrainAmount": "grain", "Glow": "glow",
            "PostCropVignetteAmount": "vignette"}
    out = [v for k, v in show.items() if re.search(rf'\scrs:{k}="[+-]?0*[1-9.]', xmp)]
    return out + ["masks"] * ("MaskGroupBasedCorrections" in xmp)


def as_picture_settings(xmp, drop):
    """Turn a preset, or a photo's saved edit, into settings Camera Raw applies on opening a picture."""
    xmp = re.sub(r"<\?xpacket.*?\?>", "", xmp, flags=re.S).strip().lstrip("\ufeff")
    xmp = re.sub(r'\s+crs:(PresetType|Cluster|Supports\w+|RequiresRGBTables|ShowIn\w+|CameraModelRestriction|'
                 r'Copyright|ContactInfo|UUID)="[^"]*"(?=[^<]*crs:HasSettings)', "", xmp, flags=re.S)
    for k in ("Name", "ShortName", "SortName", "Group", "Description"):
        xmp = re.sub(rf"\n   <crs:{k}>.*?\n   </crs:{k}>", "", xmp, flags=re.S)
    xmp = re.sub(r"<crs:(MaskGroupBasedCorrections|RetouchAreas|RetouchInfo)>.*?</crs:\1>", "", xmp, flags=re.S)
    xmp = re.sub(r'\s+crs:(AlreadyApplied|HasCrop|Crop\w+)="[^"]*"', "", xmp)
    for k in drop:
        xmp = re.sub(rf'(\scrs:{k}=)"[^"]*"', r'\1"0"', xmp)
    return xmp.replace('crs:HasSettings="True"', 'crs:AlreadyApplied="False" crs:HasSettings="True"', 1)


SCRIPT = """(function(){
var od=app.displayDialogs, prev=app.documents.length?app.activeDocument:null, d=null; app.displayDialogs=DialogModes.NO;
try{ var o=new CameraRAWOpenOptions(); o.bitsPerChannel=BitsPerChannelType.SIXTEEN; o.settings=CameraRAWSettingsType.SELECTEDIMAGE;
 var t=new TiffSaveOptions(); t.imageCompression=TIFFEncoding.NONE; t.layers=false; t.alphaChannels=false;
 d=app.open(new File('%(src)s'),o); d.convertProfile('sRGB IEC61966-2.1',Intent.RELATIVECOLORIMETRIC,true,false);
 d.saveAs(new File('%(dst)s'),t,true,Extension.LOWERCASE);
 return 'ok';
}catch(e){ return 'ERR '+e; }
finally{ if(d) d.close(SaveOptions.DONOTSAVECHANGES); app.displayDialogs=od; if(prev) app.activeDocument=prev; }
})()"""


def render(ps, xmp, rgb, folder):
    """Open one uint16 sRGB picture through Camera Raw. The user's own documents are left alone."""
    src, dst = Path(folder) / "presetlut_in.tif", Path(folder) / "presetlut_out.tif"
    packet = ('<?xpacket begin="\ufeff" id="W5M0MpCehiHzreSzNTczkc9d"?>' + xmp + '<?xpacket end="w"?>').encode("utf-8")
    tifffile.imwrite(src, rgb, photometric="rgb", metadata=None, iccprofile=SRGB,
                     extratags=[(700, 1, len(packet), packet, True)])
    try:
        message = when_free(lambda: ps.DoJavaScript(SCRIPT % {"src": src.as_posix(), "dst": dst.as_posix()}))
    except Exception as e:
        raise RuntimeError(f"Photoshop did not answer. Close any open dialog in it and try again ({e})") from e
    if message != "ok":
        raise RuntimeError(f"Photoshop: {message}")
    out = tifffile.imread(dst)[..., :3]
    if out.shape != rgb.shape or out.dtype != np.uint16:
        raise RuntimeError(f"Photoshop returned an unexpected picture: {out.shape} {out.dtype}")
    return out


def make_chart():
    """Every grid colour, ordered by brightness so tone sliders see a natural neighbourhood."""
    n = nodes(SIZE)
    order = np.argsort(n @ [0.2126, 0.7152, 0.0722], kind="stable")
    side = int(np.ceil(np.sqrt(len(n))))
    cells = np.arange(side * side).reshape(side, side)
    cells[1::2] = cells[1::2, ::-1].copy()  # snake rows keep neighbours similar
    which = order[np.minimum(cells, len(n) - 1)]
    chart = np.repeat(np.repeat(n[which], PATCH, 0), PATCH, 1)
    return np.round(chart * 65535).astype(np.uint16), which


def read_chart(picture, which):
    side, m = which.shape[0], PATCH // 4
    patches = (picture / 65535).reshape(side, PATCH, side, PATCH, 3)[:, m:-m, :, m:-m].mean(axis=(1, 3))
    table = np.zeros((SIZE ** 3, 3))
    table[which[::-1, ::-1].ravel()] = patches[::-1, ::-1].reshape(-1, 3)
    return np.clip(table, 0, 1).reshape(SIZE, SIZE, SIZE, 3)


class References:
    """Photos used to measure tone. `extra` is the picture on screen; it counts three times."""

    def __init__(self, paths, extra=None, smooth=10, samples=25_000):
        pictures = [(Image.open(p).convert("RGB"), 1) for p in paths] + ([(extra.convert("RGB"), 3)] if extra else [])
        self.photos, self.pick, rng = [], [], np.random.default_rng(0)
        for image, weight in pictures:
            image = image.copy()
            image.thumbnail((640, 640), Image.LANCZOS)
            a = np.asarray(image).astype(np.uint16) * 257
            self.photos.append(a)
            self.pick.append(rng.integers(0, a.shape[0] * a.shape[1], samples * weight))
        self.fit = SmoothFit(self.colours(self.photos), smooth) if self.photos else None

    def colours(self, pictures):
        return np.concatenate([p.reshape(-1, 3)[k] for p, k in zip(pictures, self.pick)]) / 65535


def lut_from_settings(xmp, refs, title, progress=lambda done, total: None):
    ps = photoshop()
    chart, which = make_chart()
    total = len(refs.photos) + 1
    with tempfile.TemporaryDirectory() as tmp:
        table = read_chart(render(ps, as_picture_settings(xmp, LOCAL + PARTLY), chart, tmp), which)
        progress(1, total)
        tone, results = as_picture_settings(xmp, LOCAL), []
        for i, photo in enumerate(refs.photos):
            results.append(render(ps, tone, photo, tmp))
            progress(i + 2, total)
    return Lut(refs.fit(table, refs.colours(results)) if results else table, title)
