"""
Waveshare 5.65 inch 7-colour E-paper image converter.

Converts ordinary pictures (JPG, PNG, ...) into the 4-bit-per-pixel ``.RAW``
format read by the microcontroller, in three steps:

    1. resize the picture to 600 x 448 (letterboxed or cropped)
    2. dither it to the 7 colours the display can show (Floyd-Steinberg)
    3. pack two pixels per byte and write a ``.RAW`` file

Everything is done in Python with Pillow: ImageMagick and GCC are no longer
needed. The output is byte-for-byte what ``converter.c`` (by CNLohr) writes.

Inspired by the work of CNLohr.

MIT License

Copyright (c) 2021  /'{$}'\\ OscarPeters

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
"""

from __future__ import annotations

import argparse
import os
import secrets
import stat
import sys
from pathlib import Path

from PIL import Image, ImageColor, ImageOps

try:
    from tqdm import tqdm
except ImportError:  # tqdm is optional: only used for the progress bar
    tqdm = None

# Display resolution (landscape, as the panel expects the data).
DISPLAY_WIDTH = 600
DISPLAY_HEIGHT = 448

# The 7 colours of the panel; the list index is the 4-bit value in the .RAW file.
# (Value 7, "clean", is not a real colour and is never used.)
PALETTE = [
    (0, 0, 0),        # 0 black
    (255, 255, 255),  # 1 white
    (67, 138, 28),    # 2 green
    (100, 64, 255),   # 3 blue
    (191, 0, 0),      # 4 red
    (255, 243, 56),   # 5 yellow
    (232, 126, 0),    # 6 orange
]

SUPPORTED_EXTENSIONS = {".jpg", ".jpeg", ".png", ".bmp", ".gif", ".webp", ".tif", ".tiff"}

BASE_DIR = Path(__file__).resolve().parent


def _palette_image() -> Image.Image:
    """A 'P' mode image holding the display palette, for Image.quantize."""
    flat = [channel for colour in PALETTE for channel in colour]
    # Pad to 256 entries by repeating black, so padding can never be picked
    # over a real entry (ties go to the lowest index).
    flat += list(PALETTE[0]) * (256 - len(PALETTE))
    pal = Image.new("P", (1, 1))
    pal.putpalette(flat)
    return pal


def fit_to_display(img: Image.Image, mode: str, background: tuple[int, int, int],
                   rotate: int) -> Image.Image:
    """Resize ``img`` to the display, in the orientation the user will see it.

    For ``rotate`` 90 or 270 the frame is portrait, so the canvas is 448 x 600.
    """
    size = (DISPLAY_WIDTH, DISPLAY_HEIGHT)
    if rotate in (90, 270):
        size = (DISPLAY_HEIGHT, DISPLAY_WIDTH)

    # Let JPEG decode at a reduced scale: big camera photos then never need a
    # full-resolution buffer in memory.
    img.draft("RGB", (size[0] * 2, size[1] * 2))
    img = ImageOps.exif_transpose(img)

    if img.mode != "RGB" or "transparency" in img.info:
        # Shrink first (cheap), then flatten transparency onto the background.
        rgba = img.convert("RGBA")
        rgba.thumbnail((size[0] * 2, size[1] * 2), Image.Resampling.LANCZOS)
        flat = Image.new("RGB", rgba.size, background)
        flat.paste(rgba, mask=rgba.getchannel("A"))
        img = flat

    if mode == "fill":
        return ImageOps.fit(img, size, Image.Resampling.LANCZOS)

    img = ImageOps.contain(img, size, Image.Resampling.LANCZOS)
    canvas = Image.new("RGB", size, background)
    canvas.paste(img, ((size[0] - img.width) // 2, (size[1] - img.height) // 2))
    return canvas


def dither(img: Image.Image, use_dither: bool = True) -> Image.Image:
    """Map an RGB image to the display palette ('P' mode, indices 0..6)."""
    method = Image.Dither.FLOYDSTEINBERG if use_dither else Image.Dither.NONE
    return img.quantize(palette=_palette_image(), dither=method)


def to_raw(indexed: Image.Image, rotate: int = 0) -> bytes:
    """Pack a 600 x 448 palette image into the panel's .RAW format.

    Each byte holds two pixels: the left one in the high nibble.
    """
    if rotate:
        # The frame hangs turned ``rotate`` degrees clockwise, so turn the
        # picture the same amount counter-clockwise (Image.rotate turns CCW).
        indexed = indexed.rotate(rotate, expand=True)
    if indexed.size != (DISPLAY_WIDTH, DISPLAY_HEIGHT):
        raise ValueError(f"expected {DISPLAY_WIDTH}x{DISPLAY_HEIGHT}, got {indexed.size}")

    pixels = indexed.tobytes()
    if max(pixels) >= len(PALETTE):
        raise ValueError("image contains colours outside the display palette")
    return bytes((hi << 4) | lo for hi, lo in zip(pixels[0::2], pixels[1::2]))


def _write_atomic(path: Path, write, protected: frozenset[Path] = frozenset()) -> None:
    """Write to a temporary file next to ``path``, then move it into place.

    A failed write never leaves a half-written file, and an existing symlink
    at ``path`` is replaced instead of followed. ``protected`` holds the
    resolved paths of the input pictures, which are never overwritten.
    """
    if path.resolve() in protected:
        raise ValueError(f"{path} is one of the input pictures; not overwriting it")

    # Keep the permissions of a file that is being replaced; a new file gets
    # the usual permissions (os.open applies the current umask).
    try:
        st = os.lstat(path)
        mode = stat.S_IMODE(st.st_mode) if stat.S_ISREG(st.st_mode) else 0o666
    except FileNotFoundError:
        mode = 0o666

    # Short name, so a long output name can't make it too long.
    tmp = path.parent / f".tmp-{secrets.token_hex(6)}"
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0)
    fd = os.open(tmp, flags, mode)
    try:
        with os.fdopen(fd, "wb") as fh:
            write(fh)
        os.replace(tmp, path)
    except BaseException:
        os.unlink(tmp)
        raise


def convert_file(src: Path, name: str, out_dir: Path, preview_dir: Path | None, *,
                 mode: str, background: tuple[int, int, int], rotate: int,
                 use_dither: bool, protected: frozenset[Path] = frozenset()) -> Path:
    """Convert one picture to ``out_dir/<name>.RAW``; returns that path.

    The .RAW file is written first; the PNG previews are extras, so a failure
    there is only reported.
    """
    with Image.open(src) as img:
        fitted = fit_to_display(img, mode, background, rotate)
    indexed = dither(fitted, use_dither)

    raw_path = out_dir / f"{name}.RAW"
    raw = to_raw(indexed, rotate)
    _write_atomic(raw_path, lambda fh: fh.write(raw), protected)

    if preview_dir is not None:
        try:
            (preview_dir / "undithered").mkdir(parents=True, exist_ok=True)
            _write_atomic(preview_dir / "undithered" / f"{name}.png",
                          lambda fh: fitted.save(fh, "PNG"), protected)
            _write_atomic(preview_dir / f"{name}.png",
                          lambda fh: indexed.convert("RGB").save(fh, "PNG"), protected)
        except Exception as exc:  # previews are extras: the .RAW is already written
            print(f"\nWarning: no preview for {src.name}: {exc}", file=sys.stderr)
    return raw_path


def output_names(pictures: list[Path]) -> dict[Path, str]:
    """A unique output name per picture.

    Normally the file name without extension. When pictures share a name
    (photo.jpg + photo.png) the extension is added (photo_jpg, photo_png),
    and a number if that is still taken. Names are compared ignoring case,
    because Windows and macOS file systems do.
    """
    counts: dict[str, int] = {}
    for p in pictures:
        counts[p.stem.lower()] = counts.get(p.stem.lower(), 0) + 1

    wanted = {p: p.stem if counts[p.stem.lower()] == 1 else f"{p.stem}_{p.suffix[1:]}"
              for p in pictures}
    names: dict[Path, str] = {}
    used: set[str] = set()
    # Plain names first, so photo_jpg.gif keeps its name before a generated
    # "photo_jpg" for photo.jpg is given a number.
    for p in sorted(pictures, key=lambda p: (wanted[p] != p.stem, str(p))):
        name, n = wanted[p], 2
        while name.lower() in used:
            name, n = f"{wanted[p]}_{n}", n + 1
        used.add(name.lower())
        names[p] = name
    return names


def find_pictures(input_dir: Path) -> list[Path]:
    return sorted(p for p in input_dir.iterdir()
                  if p.is_file() and p.suffix.lower() in SUPPORTED_EXTENSIONS)


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Convert pictures to .RAW files for the Waveshare 5.65\" 7-colour e-paper.")
    parser.add_argument("-i", "--input", type=Path, default=BASE_DIR / "input",
                        help="folder with the pictures to convert (default: ./input)")
    parser.add_argument("-o", "--output", type=Path, default=BASE_DIR / "sdcard",
                        help="folder for the .RAW files (default: ./sdcard)")
    parser.add_argument("-p", "--preview", type=Path, default=BASE_DIR / "png",
                        help="folder for the PNG previews (default: ./png)")
    parser.add_argument("--no-preview", action="store_true",
                        help="do not write PNG previews")
    parser.add_argument("--mode", choices=("fit", "fill"), default="fit",
                        help="fit: whole picture with borders (default); "
                             "fill: fill the screen and crop the edges")
    parser.add_argument("--background", default="white",
                        help="border colour for --mode fit, e.g. white, black or #ff8800")
    parser.add_argument("--rotate", type=int, choices=(0, 90, 180, 270), default=0,
                        help="degrees the frame is turned clockwise; "
                             "90 or 270 for a portrait frame (default: 0)")
    parser.add_argument("--no-dither", action="store_true",
                        help="map to the nearest colour without dithering")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)

    try:
        background = ImageColor.getrgb(args.background)[:3]
    except ValueError:
        print(f"Unknown colour: {args.background}", file=sys.stderr)
        return 2

    if not args.input.is_dir():
        print(f"Input folder not found: {args.input}", file=sys.stderr)
        return 2
    pictures = find_pictures(args.input)
    if not pictures:
        exts = ", ".join(sorted(SUPPORTED_EXTENSIONS))
        print(f"No pictures found in {args.input} (supported: {exts})", file=sys.stderr)
        return 1

    preview_dir = None if args.no_preview else args.preview
    input_dir = args.input.resolve()
    targets = [("Output", args.output)]
    if preview_dir is not None:
        targets += [("Preview", preview_dir), ("Preview", preview_dir / "undithered")]
    for label, folder in targets:
        if folder.resolve() == input_dir:
            print(f"{label} folder must differ from the input folder, "
                  "or your pictures could be overwritten.", file=sys.stderr)
            return 2
    # Also never overwrite a picture reached through a symlink.
    protected = frozenset(p.resolve() for p in pictures)

    args.output.mkdir(parents=True, exist_ok=True)
    names = output_names(pictures)

    progress = tqdm(pictures, unit=" images", colour="#800000") if tqdm else pictures
    failed = []
    for src in progress:
        try:
            raw_path = convert_file(src, names[src], args.output, preview_dir,
                                    mode=args.mode, background=background,
                                    rotate=args.rotate, use_dither=not args.no_dither,
                                    protected=protected)
        except Exception as exc:  # keep going with the other pictures
            failed.append(src.name)
            print(f"\nCould not convert {src.name}: {exc}", file=sys.stderr)
            continue
        if tqdm is None:
            print(f"Converted {src.name} -> {raw_path.name}")

    done = len(pictures) - len(failed)
    print(f"\n{done} of {len(pictures)} pictures converted to .RAW in {args.output}")
    if done:
        print("Copy the .RAW files to the SD card.")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
