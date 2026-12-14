# Waveshare 5.65 Inch Color E-paper display image converter
![Linux](https://img.shields.io/badge/-Linux-grey?logo=linux)
![OSX](https://img.shields.io/badge/-OSX-black?logo=apple)
![Windows](https://img.shields.io/badge/-Windows-blue?logo=windows)
![Python](https://img.shields.io/badge/Python-v3.7%5E-green?logo=python)

This program fully automates the process from a `.PNG`, `.JPG`, and `.Jpeg` to a file format
which a microcontroller can read and use to show on the E-paper

![Alt Text](https://github.com/oscarpeters/ColorE-ink-converter/blob/main/Lena(converter)gif.gif)

The image is resized and white stripes are added to get the aspect ratio right. Dithering is added because of the 7 colors which the display can produce.
This picture is an example while the original image and the converted image are overlayed and resized to fit on top of eachother.

The `Epaper display` is **600 x 448** pixels while `Lena Test Image` is **512 x 512** pixels. Therefore, the white stripes on each end of the dithered picture. 

## Inspired by [CNlohr](https://github.com/cnlohr/ "CNLohr") YouTube video. 

Watching his [YouTube Video](https://www.youtube.com/watch?v=YawP9RjPcJA&t=248s "YouTube") gave me the spirit to make a display like his, but would not spent much time 
when converting a normal `.PNG` or `.JPG` to `.RAW` to be read by the microcontroller.

Therefore, made this not so handsome Python program to convert the pictures automatically in matter of seconds.

Everything runs in Python with [Pillow](https://python-pillow.org/): resizing, Floyd-Steinberg
dithering to the 7 display colours and writing the `.RAW` file. ImageMagick and GCC are no longer
needed, and it works the same on `MacOs`, `Windows` and `Linux`. The `.RAW` output is byte-for-byte
identical to what CNLohr's `converter.c` produces.

| Maps        | Usage           |
| ------------- |:-------------:|
| input      | Put here the pictures you want to be converted |
| png    | Dithered previews of what the display will show   |
| png/undithered | Resized pictures, for debugging      |
| sdcard | `.RAW` files to be placed onto an SD-card|

## Setup
Python 3.7 or newer.
```
pip install -r requirements.txt
```

## Usage
Put your pictures (`.jpg`, `.jpeg`, `.png`, `.bmp`, `.gif`, `.webp`, `.tif`) in `input/` and run:
```
python Photo_converter.py
```
The `.RAW` files appear in `sdcard/`.
A picture `photo.jpg` becomes `photo.RAW`. When two pictures have the same name
(`photo.jpg` and `photo.png`) they become `photo_jpg.RAW` and `photo_png.RAW`.

> **Upgrading from an older version?** That version named files like `photo.jpg.png.RAW`.
> Empty `sdcard/` first, so old and new files don't both end up on the SD card.

Options:

| Option | Effect |
| ------------- | ------------- |
| `--mode fill` | Fill the whole screen and crop the edges (default `fit`: whole picture with borders) |
| `--background black` | Border colour for `fit` mode, a name or `#rrggbb` (default white) |
| `--rotate 90` | The frame hangs turned 90° clockwise (portrait). Also `180` and `270` |
| `--no-dither` | Use the nearest colour instead of dithering |
| `-i`, `-o`, `-p` | Other input, output (`.RAW`) and preview folders |
| `--no-preview` | Do not write the PNG previews |

Run `python Photo_converter.py --help` for the full list.

#### `converter.c` (optional)
The original C converter is still included. Build it with `make` and run
`./converter picture.png picture.RAW` on a 600 pixel wide, already dithered PNG.

## SD-card formatting

There are a couple of issues when using some SD-cards from unknown brands, these SD-cards have a different block size which when converting the correct format
will not work. 

I am using `Lexar 633x 32Gb` SD-cards which work fine.
SD-card must be converted to `FAT32` with a **MAXIMUM** partition size of **35MB**.  

