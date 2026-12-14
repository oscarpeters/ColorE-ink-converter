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
    img = ImageOps.exif_transpose(img)
    if img.mode != "RGB":
        # Flatten transparency onto the background colour.
        rgba = img.convert("RGBA")
        flat = Image.new("RGB", rgba.size, background)
        flat.paste(rgba, mask=rgba.getchannel("A"))
        img = flat

    size = (DISPLAY_WIDTH, DISPLAY_HEIGHT)
    if rotate in (90, 270):
        size = (DISPLAY_HEIGHT, DISPLAY_WIDTH)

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


def convert_file(src: Path, out_dir: Path, preview_dir: Path | None, *, mode: str,
                 background: tuple[int, int, int], rotate: int,
                 use_dither: bool) -> Path:
    """Convert one picture; returns the path of the written .RAW file."""
    with Image.open(src) as img:
        fitted = fit_to_display(img, mode, background, rotate)
    indexed = dither(fitted, use_dither)

    if preview_dir is not None:
        (preview_dir / "undithered").mkdir(parents=True, exist_ok=True)
        fitted.save(preview_dir / "undithered" / f"{src.stem}.png")
        indexed.convert("RGB").save(preview_dir / f"{src.stem}.png")

    raw_path = out_dir / f"{src.stem}.RAW"
    raw_path.write_bytes(to_raw(indexed, rotate))
    return raw_path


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

    args.output.mkdir(parents=True, exist_ok=True)
    preview_dir = None if args.no_preview else args.preview

    progress = tqdm(pictures, unit=" images", colour="#800000") if tqdm else pictures
    failed = []
    for src in progress:
        try:
            convert_file(src, args.output, preview_dir, mode=args.mode,
                         background=background, rotate=args.rotate,
                         use_dither=not args.no_dither)
        except Exception as exc:  # keep going with the other pictures
            failed.append(src.name)
            print(f"\nCould not convert {src.name}: {exc}", file=sys.stderr)
        if tqdm is None:
            print(f"Converted {src.name}")

    done = len(pictures) - len(failed)
    print(f"\n{done} of {len(pictures)} pictures converted to .RAW in {args.output}")
    if done:
        print("Copy the .RAW files to the SD card.")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
