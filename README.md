# PresetLUT

Turn Lightroom and Photoshop presets into LUTs for **Premiere Pro** and **DaVinci Resolve**, and see the result on your own photo or video before you convert.

![PresetLUT with a look applied: original on the left, result on the right](docs/window.png)

## What you need

| Software | Needed? | What for |
|---|---|---|
| Windows 10 or 11 | Yes | The app is built and tested on Windows |
| [Python 3.10+](https://www.python.org/downloads/) | Yes, to run from this repo | Tick **Add python.exe to PATH** when installing |
| Adobe Photoshop | **Only for `.xmp` presets** | Tested with Photoshop 2026. Also used for some Lightroom `.dng` files when it is installed |
| Premiere Pro or DaVinci Resolve | No | Only to use the finished LUT |
| ffmpeg | No | Installed with the app |

Everything else works without Photoshop: opening `.cube`, `.3dl` and HALD files, matching two pictures, and saving photos and videos.

### Why does Photoshop open by itself?

An `.xmp` preset is only a list of slider values. Adobe's Camera Raw, inside Photoshop, is what turns them into colours. So when you open a preset, PresetLUT:

1. starts Photoshop if it is not already running (this can take about half a minute),
2. opens a few temporary pictures with your preset applied, saves the results and closes them,
3. measures the colour change and builds the LUT.

Your own open documents are not changed. Photoshop stays open afterwards, so the next preset is faster. If it is busy or showing a dialog, PresetLUT waits up to 30 seconds.

## Install and start

```
git clone https://github.com/Subham-Maity/presetconvo.git
cd presetconvo
.\PresetLUT.bat
```

Or choose **Code > Download ZIP** on GitHub, unzip it and double-click `PresetLUT.bat`.

The first start installs what it needs into a private `.venv` folder (about 650 MB). Later starts skip this.

## How to use it

1. **Choose a look.** Open a preset or LUT, or pick a picture whose colours you want.
2. **Preview** it on your photo or video, or on the included samples. Drag the white line to compare.
3. **Adjust** the sliders. The preview changes as you move them.
4. **Convert to LUT**, or save the graded photo or video. You can also convert a whole folder at once.

### Then load the LUT

- **Premiere Pro:** Lumetri Color > Creative > Look > Browse
- **DaVinci Resolve:** Project Settings > Color Management > Open LUT Folder, copy the file in, then Update Lists
- **Photoshop:** Layer > New Adjustment Layer > Color Lookup > Load 3D LUT

## What it converts

| Open | Save as |
|---|---|
| `.xmp` preset | `.cube` with 17, 33 or 65 points |
| Lightroom `.dng` with an edit | `.3dl` |
| `.cube`, `.3dl`, HALD `.png` | HALD `.png` |
| Two pictures (match colours) | Graded photo, or video as H.264 `.mp4` |

Any of these can be saved as any format on the right. Not sure which to choose? Use `.cube 33`.

**Matching two pictures.** If both are the same shot, before and after an edit, the edit's colour change is copied. If they are different pictures, brightness, contrast and colour mood are matched, not every single colour.

## Good to know

- **A LUT only holds colour and brightness.** Texture, sharpening, grain, glow, vignette and masks cannot be stored in one. PresetLUT tells you when a preset uses them.
- **Presets are matched closely, not perfectly.** Shadows, highlights and dehaze react to each picture, so one LUT is an average. Press **Tune preset to this picture** for a closer result, and put 5 to 10 of your own photos in [`references`](references/README.md). Git ignores those photos.
- **Convert log or HDR footage to Rec.709 first**, or the colours will be wrong.
- **Camera-raw DNGs** need one extra package: `.venv\Scripts\python -m pip install rawpy`

## Command line

```
.\PresetLUT.bat convert "My presets" -o "My LUTs"
.\PresetLUT.bat match before.png after.png -o look.cube
.\PresetLUT.bat apply look.cube clip.mp4 -o graded.mp4
```

## Development

Start the app once first, so `.venv` exists.

```
.venv\Scripts\python -m pip install -e .[dev]
.venv\Scripts\python -m pytest                  all tests except Photoshop
.venv\Scripts\python -m pytest -m photoshop     needs Photoshop
.venv\Scripts\python tools\make_samples.py      rebuild the samples
.venv\Scripts\python tools\build_exe.py         build the .exe
```

The build makes `dist\PresetLUT\PresetLUT.exe`, which runs without Python. Keep that whole folder together. It is too large for Git, so it is not in this repo.
