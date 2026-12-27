"""`python -m presetlut` opens the window; with a command it converts from the terminal."""
import argparse
import sys
from pathlib import Path

from .formats import WRITERS, safe_name, write_lut


def convert(args):
    from .camera_raw import References
    from .looks import LOOKS, open_look, reference_photos
    ext, kind, size = next(w for w in WRITERS.values() if f"{w[1]}{w[2]}" == args.format)
    files = []
    for p in map(Path, args.input):
        files += sorted(f for f in p.iterdir() if f.suffix.lower() in LOOKS) if p.is_dir() else [p]
    out = Path(args.output)
    out.mkdir(parents=True, exist_ok=True)
    refs = References(reference_photos()) if any(f.suffix.lower() in (".xmp", ".dng") for f in files) else None
    failed = 0
    for f in files:
        try:
            look = open_look(f, refs)
            target = out / (safe_name(f.stem) + ext)
            if target.resolve() == f.resolve():
                raise ValueError("this would overwrite the input; choose another output folder")
            write_lut(look.lut, target, kind, size)
            print(f"OK    {f.name} -> {target.name}", *look.notes, sep="   ")
        except Exception as e:
            failed += 1
            print(f"SKIP  {f.name}: {e}")
    print(f"{len(files) - failed} of {len(files)} converted")
    return bool(failed)


def match(args):
    from .match import lut_from_pictures
    from .media import open_photo
    lut, same = lut_from_pictures(open_photo(args.left), open_photo(args.right), title=Path(args.output).stem)
    write_lut(lut, args.output, "cube", 33)
    print("Same shot: the edit's colour change was copied" if same else "Different pictures: colour mood matched")


def apply(args):
    from .looks import open_look
    from .media import VIDEOS, Video, export_photo
    lut = open_look(args.look).lut
    if Path(args.media).suffix.lower() in VIDEOS:
        Video.open(args.media).export(lut, args.output)
    else:
        export_photo(args.media, lut, args.output)
    print("Saved", args.output)


def main():
    if len(sys.argv) == 1:
        from .app import run
        return run()
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser(prog="presetlut", description="Turn photo presets and colour looks into LUTs.")
    sub = parser.add_subparsers(required=True)
    c = sub.add_parser("convert", help="convert look files, or the files directly inside a folder")
    c.add_argument("input", nargs="+")
    c.add_argument("-o", "--output", required=True, help="output folder")
    c.add_argument("-f", "--format", default="cube33", choices=[f"{w[1]}{w[2]}" for w in WRITERS.values()])
    c.set_defaults(run=convert)
    m = sub.add_parser("match", help="make a LUT that gives the left picture the colours of the right one")
    m.add_argument("left"), m.add_argument("right")
    m.add_argument("-o", "--output", required=True, help=".cube file")
    m.set_defaults(run=match)
    a = sub.add_parser("apply", help="apply a look to a photo or video")
    a.add_argument("look"), a.add_argument("media")
    a.add_argument("-o", "--output", required=True)
    a.set_defaults(run=apply)
    args = parser.parse_args()
    try:
        return args.run(args)
    except (ValueError, RuntimeError, OSError) as e:
        print("Error:", e, file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
