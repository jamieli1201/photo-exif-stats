"""Run: python -m pytest -q"""

from pathlib import Path

import piexif
from PIL import Image

import exif_stats as es


def make_jpeg(path: Path, model: str, focal: tuple, f35: int | None, fnum: tuple,
              exposure: tuple, iso: int, lens: str, gps: bool = False) -> Path:
    exif = {
        "0th": {piexif.ImageIFD.Make: b"SONY", piexif.ImageIFD.Model: model.encode()},
        "Exif": {
            piexif.ExifIFD.FocalLength: focal, piexif.ExifIFD.FNumber: fnum,
            piexif.ExifIFD.ExposureTime: exposure, piexif.ExifIFD.ISOSpeedRatings: iso,
            piexif.ExifIFD.LensModel: lens.encode(),
            piexif.ExifIFD.DateTimeOriginal: b"2026:08:18 06:12:00",
        },
        "GPS": {}, "1st": {},
    }
    if f35:
        exif["Exif"][piexif.ExifIFD.FocalLengthIn35mmFilm] = f35
    if gps:
        exif["GPS"] = {piexif.GPSIFD.GPSLatitudeRef: b"N",
                       piexif.GPSIFD.GPSLatitude: ((37, 1), (43, 1), (0, 1))}
    Image.new("RGB", (8, 8), "white").save(path, exif=piexif.dump(exif))
    return path


def test_reads_settings_and_skips_gps(tmp_path):
    p = make_jpeg(tmp_path / "a.jpg", "ILCE-7RM6", (70, 1), 70, (28, 10), (1, 250), 400,
                  "FE 24-70mm F2.8 GM II", gps=True)
    s = es.read_shot(p)
    assert (s.camera, s.focal_mm, s.focal_35mm, s.f_number, s.iso) == ("Sony a7R VI", 70, 70, 2.8, 400)
    assert abs(s.exposure_s - 1 / 250) < 1e-12
    assert "gps" not in " ".join(vars(s)).lower()


def test_crop_factor_fills_missing_35mm(tmp_path):
    p = make_jpeg(tmp_path / "b.jpg", "ILME-FX30", (18, 1), None, (8, 1), (1, 125), 100,
                  "18-50mm F2.8 DC DN | Contemporary 021")
    assert es.read_shot(p).focal_35mm == 27
    q = make_jpeg(tmp_path / "c.jpg", "UNKNOWN-CAM", (20, 1), None, (8, 1), (1, 125), 100, "20mm F1.8")
    assert es.read_shot(q).focal_35mm is None
    assert es.read_shot(q, crop_override=2.0).focal_35mm == 40


def test_scan_csv_roundtrip(tmp_path):
    for i, f in enumerate([24, 24, 50, 70]):
        make_jpeg(tmp_path / f"{i}.jpg", "ILCE-7RM6", (f, 1), f, (4, 1), (1, 100), 100, "FE 24-70mm F2.8 GM II")
    shots = es.scan(tmp_path, None)
    es.write_csv(shots, tmp_path / "out.csv")
    back = es.read_csv(tmp_path / "out.csv")
    assert [s.focal_mm for s in back] == [24, 24, 50, 70]
    z = es.zoom_ends(back)["FE 24-70mm F2.8 GM II"]
    assert (z["wide_end"], z["long_end"]) == (0.5, 0.25)


def test_parsers():
    assert es.to_float("1/250") == 0.004
    assert es.to_float("28/10") == 2.8
    assert es.to_float("[400]") == 400
    assert es.to_float("") is None
    assert es.lens_range("FE 24-70mm F2.8 GM II") == (24, 70)
    assert es.lens_range("18–50mm F2.8 DC DN") == (18, 50)
    assert es.lens_range("FE 35mm F1.4 GM") == (35, 35)
    assert es.shutter_label(1 / 250) == "1/250" and es.shutter_label(30) == "30s"
