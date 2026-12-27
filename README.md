# PresetLUT

Turn Lightroom and Photoshop presets into LUTs for Premiere Pro and DaVinci Resolve, and see the result before you convert.

![The PresetLUT window](docs/window.png)

## Start

- **With the .exe:** open `dist\PresetLUT\PresetLUT.exe`. No Python needed. Keep the whole `PresetLUT` folder together. It is not stored in Git; see [Development](#development) to build it.
- **From the source:** double-click `PresetLUT.bat`. The first start installs what it needs into a private `.venv` folder (Python 3.10 or newer required).

1. **Choose a look**: open a preset or LUT, or pick a picture whose colours you want.
2. **Preview**: open your photo or video, or use the samples. Drag the white line to compare.
3. **Adjust** the sliders. The preview changes as you move them.
4. **Convert** to a LUT, or save the graded photo or video.

You can also drop a file onto the preview.

## What it converts

| Open | Save |
|---|---|
| `.xmp` preset (needs Photoshop on Windows) | `.cube` with 17, 33 or 65 points |
| Lightroom `.dng` with an edit | `.3dl` |
| `.cube`, `.3dl`, HALD `.png` | HALD `.png` |
| Two pictures (match colours) | Graded photo, or video as H.264 `.mp4` |

**Matching two pictures.** If both are the same shot, before and after an edit, the edit's colour change is copied. If they are different pictures, brightness, contrast and colour mood are matched; it cannot know that a certain red should become a certain green.

**Presets.** Photoshop's own Camera Raw renders the preset and PresetLUT measures the result. Your open documents are not touched. Shadows, highlights and dehaze react to each picture, so one LUT is an average: press **Tune preset to this picture** for a closer result, and put a few of your own photos in [`references`](references/README.md).

## Limits

- A LUT only changes colour and brightness. Texture, sharpening, grain, glow, vignette and masks cannot be stored in one. PresetLUT tells you when a preset uses them.
- LUTs are made for normal Rec.709 / sRGB pictures. Convert log or HDR footage first.
- Camera-raw DNGs need one extra package: `.venv\Scripts\python -m pip install rawpy`

## Use the LUT

- **Premiere Pro**: Lumetri Color > Creative > Look > Browse
- **DaVinci Resolve**: Project Settings > Color Management > Open LUT Folder, copy the file in, then Update Lists
- **Photoshop**: Layer > New Adjustment Layer > Color Lookup > Load 3D LUT

## Command line

```
PresetLUT.bat convert "My presets" -o "My LUTs"
PresetLUT.bat match before.png after.png -o look.cube
PresetLUT.bat apply look.cube clip.mp4 -o graded.mp4
```

## Development

```
.venv\Scripts\python -m pip install -e .[dev]
.venv\Scripts\python -m pytest                  all tests except Photoshop
.venv\Scripts\python -m pytest -m photoshop     needs Photoshop
.venv\Scripts\python tools\make_samples.py      rebuild the samples
.venv\Scripts\python tools\build_exe.py         build dist\PresetLUT\PresetLUT.exe
```
