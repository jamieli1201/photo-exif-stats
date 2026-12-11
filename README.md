# What My Camera Settings Say About How I Shoot

A small Python command-line tool that reads the EXIF data from a folder of photos and summarizes how they were taken: focal length, aperture, shutter speed, and ISO. It also checks how often each zoom lens sits at its widest or longest setting, which is a quick way to see whether a lens is limiting you.

**Tools:** Python (exifread, matplotlib). Works with JPEG, TIFF, HEIC, and TIFF-based raw files (Sony ARW, Nikon NEF, Canon CR2, DNG).

![Focal length by lens](examples/focal_lengths.png)

## What I found in my own photos

I ran it on the 45 photos on my [photography page](https://jamieli1201.github.io/photos.html): 21 from a Sony FX30 with a Sigma 18-50mm, and 24 from a Sony a7R VI with a 24-70mm.

- **Half my photos sit at one end of the zoom.** On the FX30, 52% are at 18mm, the widest the lens goes. On the a7R VI, 42% are at 70mm, the longest it goes. My landscapes kept hitting the wide end on the smaller sensor. On full frame the 24mm end covers that, and now wildlife hits the long end instead: 9 of the 10 photos at 70mm are animals. If I buy one lens next, the data says it should reach past 70mm.
- **Landscape settings dominate.** The median aperture is f/5.6 and 19 photos are between f/7.1 and f/11. Of the 8 shots at f/2.8, two are night shots and most of the rest are animals or forest in dim light at Kensington Metropark.
- **Low ISO, normal shutter speeds.** 38 of 45 photos are at ISO 200 or lower, and 30 are between 1/60 and 1/250 of a second. The two slow exposures are night shots in Copper Harbor (1/5 s and 30 s).

These are photos I chose to publish, not everything I shot, so the numbers say as much about what I keep as about how I shoot.

![Full report](examples/report.png)

## How to use it

```bash
pip install -r requirements.txt
python exif_stats.py ~/Pictures/2026 --out results
```

It searches the folder recursively and writes:

- `results/photos.csv`: one row per photo (file, camera, lens, focal length, 35mm-equivalent focal length, aperture, shutter speed, ISO, time taken)
- `results/report.png`: the four charts above
- `results/focal_lengths.png`: the focal length chart on its own

and prints a summary like:

```
45 photos
  Sony FX30: 21
  Sony a7R VI: 24
18-50mm F2.8 DC DN | Contemporary 021 (21 photos): 52% at the wide end, 5% at the long end, 43% in between
FE 24-70mm F2.8 GM II (24 photos): 8% at the wide end, 42% at the long end, 50% in between
Median aperture f/5.6; 18% shot wide open at f/2.8 or faster
84% at ISO 200 or lower; highest ISO 6400
```

To redraw the charts from a CSV you already have, as in `examples/`:

```bash
python exif_stats.py --from-csv examples/website_photos.csv --out examples
```

## Details

- **Privacy.** The tool never reads or writes GPS tags, so the CSV is safe to share. A test checks this on a photo that has GPS data.
- **35mm equivalent.** Uses the camera's own `FocalLengthIn35mmFilm` tag when present. Edited exports often drop it, so there is a fallback table of crop factors for common Sony bodies, and `--crop` for anything else.
- **"At the end of the zoom"** means within about 3% of the lens's range from either end (within 2 mm on a 24-70). The range comes from the lens name.
- **Tests:** `python -m pytest -q` builds small JPEGs with known EXIF, including GPS, and checks what comes back.

The example CSV holds the settings of the published photos, taken from the original files' EXIF when I built my website.

---
*Jamie Li · Economics, University of Michigan · [LinkedIn](https://www.linkedin.com/in/jamieli1201)*
