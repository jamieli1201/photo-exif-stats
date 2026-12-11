"""Summarize the camera settings in a folder of photos.

Reads EXIF from JPEG, TIFF, HEIC and TIFF-based raw files (Sony ARW, Nikon
NEF, Canon CR2, DNG), writes one row per photo to a CSV, prints a short
summary, and draws a one-page chart report. GPS data is never read or written.

Usage:
    python exif_stats.py PHOTO_FOLDER [--out results] [--crop 1.5]
    python exif_stats.py --from-csv photos.csv [--out results]
"""

from __future__ import annotations

import argparse
import csv
import re
import sys
from dataclasses import asdict, dataclass, fields
from fractions import Fraction
from pathlib import Path

PHOTO_EXTS = {".jpg", ".jpeg", ".tif", ".tiff", ".heic", ".arw", ".nef", ".cr2", ".dng"}

# Crop factors for cameras that do not write a 35mm-equivalent focal length.
# Sony bodies mostly do, but edited exports often drop the tag.
CROP_FACTORS = {
    "ILME-FX30": 1.5, "ILCE-6000": 1.5, "ILCE-6100": 1.5, "ILCE-6400": 1.5,
    "ILCE-6600": 1.5, "ILCE-6700": 1.5, "ZV-E10": 1.5, "ZV-E10M2": 1.5,
    "ILCE-7M3": 1.0, "ILCE-7M4": 1.0, "ILCE-7RM4": 1.0, "ILCE-7RM5": 1.0,
    "ILCE-7RM6": 1.0, "ILCE-7CM2": 1.0, "ILCE-1": 1.0, "ILME-FX3": 1.0,
}
FRIENDLY = {"ILME-FX30": "Sony FX30", "ILCE-7RM6": "Sony a7R VI", "ILCE-7RM5": "Sony a7R V",
            "ILCE-7M4": "Sony a7 IV", "ILCE-6700": "Sony a6700"}


@dataclass
class Shot:
    file: str
    camera: str
    lens: str
    focal_mm: float | None
    focal_35mm: float | None
    f_number: float | None
    exposure_s: float | None
    iso: int | None
    taken_at: str


# --------------------------------------------------------------------------
# Parsing helpers
# --------------------------------------------------------------------------
def to_float(value) -> float | None:
    """EXIF numbers arrive as ints, ratios like '1/250' or '28/10', or text."""
    if value is None:
        return None
    text = str(value).strip().strip("[]")
    if not text:
        return None
    try:
        return float(Fraction(text))
    except (ValueError, ZeroDivisionError):
        try:
            return float(text)
        except ValueError:
            return None


def lens_range(lens: str) -> tuple[float, float] | None:
    """Focal range from a lens name, e.g. 'FE 24-70mm F2.8 GM II' -> (24, 70)."""
    m = re.search(r"(\d+(?:\.\d+)?)\s*[-–]\s*(\d+(?:\.\d+)?)\s*mm", lens or "")
    if m:
        return float(m.group(1)), float(m.group(2))
    m = re.search(r"(\d+(?:\.\d+)?)\s*mm", lens or "")
    return (float(m.group(1)),) * 2 if m else None


def shutter_label(seconds: float) -> str:
    if seconds >= 1:
        return f"{seconds:g}s"
    return f"1/{round(1 / seconds)}"


def read_shot(path: Path, crop_override: float | None = None) -> Shot | None:
    import exifread  # imported here so --from-csv works without it

    with open(path, "rb") as fh:
        tags = exifread.process_file(fh, details=False, extract_thumbnail=False)
    if not tags:
        return None

    def get(*names):
        for n in names:
            if n in tags:
                return tags[n].printable if hasattr(tags[n], "printable") else str(tags[n])
        return None

    model = (get("Image Model") or "").strip()
    focal = to_float(get("EXIF FocalLength"))
    f35 = to_float(get("EXIF FocalLengthIn35mmFilm"))
    if not f35 and focal:
        crop = crop_override or CROP_FACTORS.get(model)
        f35 = round(focal * crop) if crop else None
    iso = to_float(get("EXIF ISOSpeedRatings", "EXIF PhotographicSensitivity"))
    return Shot(
        file=path.name,
        camera=FRIENDLY.get(model, model),
        lens=(get("EXIF LensModel") or "").strip(),
        focal_mm=focal, focal_35mm=f35 or None,
        f_number=to_float(get("EXIF FNumber")),
        exposure_s=to_float(get("EXIF ExposureTime")),
        iso=int(iso) if iso else None,
        taken_at=(get("EXIF DateTimeOriginal") or "").strip(),
    )


def scan(folder: Path, crop: float | None) -> list[Shot]:
    files = sorted(p for p in folder.rglob("*") if p.suffix.lower() in PHOTO_EXTS)
    shots = []
    for p in files:
        try:
            s = read_shot(p, crop)
        except Exception as exc:  # a broken file should not stop the scan
            print(f"skipped {p.name}: {exc}", file=sys.stderr)
            continue
        if s and s.focal_mm:
            shots.append(s)
    return shots


def write_csv(shots: list[Shot], path: Path) -> None:
    with open(path, "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=[f.name for f in fields(Shot)])
        w.writeheader()
        for s in shots:
            w.writerow(asdict(s))


def read_csv(path: Path) -> list[Shot]:
    out = []
    with open(path, newline="") as fh:
        for r in csv.DictReader(fh):
            out.append(Shot(
                file=r["file"], camera=r["camera"], lens=r["lens"],
                focal_mm=to_float(r["focal_mm"]), focal_35mm=to_float(r["focal_35mm"]),
                f_number=to_float(r["f_number"]), exposure_s=to_float(r["exposure_s"]),
                iso=int(float(r["iso"])) if r["iso"] else None, taken_at=r["taken_at"]))
    return out


# --------------------------------------------------------------------------
# Summary
# --------------------------------------------------------------------------
def zoom_ends(shots: list[Shot]) -> dict[str, dict]:
    """For each lens, the share of shots taken at its widest and longest setting."""
    out = {}
    for lens in sorted({s.lens for s in shots if s.lens}):
        rng = lens_range(lens)
        sub = [s for s in shots if s.lens == lens and s.focal_mm]
        if not rng or rng[0] == rng[1] or not sub:
            continue
        lo, hi = rng
        tol = 0.03 * (hi - lo) + 0.5  # within about 2 mm of the end on a 24-70
        wide = sum(s.focal_mm <= lo + tol for s in sub)
        long_ = sum(s.focal_mm >= hi - tol for s in sub)
        out[lens] = {"camera": sub[0].camera, "shots": len(sub), "range": rng,
                     "wide_end": wide / len(sub), "long_end": long_ / len(sub),
                     "middle": 1 - (wide + long_) / len(sub)}
    return out


def summarize(shots: list[Shot]) -> str:
    import statistics as st
    lines = [f"{len(shots)} photos"]
    for cam in sorted({s.camera for s in shots}):
        lines.append(f"  {cam}: {sum(s.camera == cam for s in shots)}")
    for lens, z in zoom_ends(shots).items():
        lines.append(f"{lens} ({z['shots']} photos): {z['wide_end']:.0%} at the wide end, "
                     f"{z['long_end']:.0%} at the long end, {z['middle']:.0%} in between")
    ap = [s.f_number for s in shots if s.f_number]
    iso = [s.iso for s in shots if s.iso]
    if ap:
        lines.append(f"Median aperture f/{st.median(ap):g}; "
                     f"{sum(a <= 2.8 for a in ap) / len(ap):.0%} shot wide open at f/2.8 or faster")
    if iso:
        lines.append(f"{sum(i <= 200 for i in iso) / len(iso):.0%} at ISO 200 or lower; highest ISO {max(iso)}")
    return "\n".join(lines)


# --------------------------------------------------------------------------
# Charts
# --------------------------------------------------------------------------
BLUE, ORANGE, GREY = "#2F5D8A", "#C9772B", "#8A8F98"


def style():
    import matplotlib.pyplot as plt
    plt.rcParams.update({
        "font.family": ["Inter", "DejaVu Sans"], "font.size": 11, "axes.titlesize": 13.5,
        "axes.titlelocation": "left", "axes.titlepad": 10,
        "axes.spines.top": False, "axes.spines.right": False, "axes.spines.left": False,
        "axes.edgecolor": "#D8DBE0", "axes.grid": True, "axes.axisbelow": True,
        "grid.color": "#ECEEF1", "xtick.color": "#5B6270", "ytick.color": "#5B6270",
        "xtick.major.size": 0, "ytick.major.size": 0, "figure.dpi": 150, "savefig.dpi": 150,
    })
    return plt


def plot_zoom(ax, shots):
    """One row per zoom lens: its range as a bar, each photo as a dot stacked
    at the focal length it was taken at (35mm equivalent)."""
    from collections import Counter
    zooms = zoom_ends(shots)
    colors = [BLUE, ORANGE, GREY, "#3BA776"]
    dot, label_h = 1.0, 4.8          # y units: one per stacked dot, room for two label lines
    rows = []
    for lens, z in zooms.items():
        sub = [s for s in shots if s.lens == lens and s.focal_mm and s.focal_35mm]
        crop = sorted(s.focal_35mm / s.focal_mm for s in sub)[len(sub) // 2]
        rows.append((lens, z, sub, crop, Counter(round(s.focal_35mm) for s in sub)))
    tallest = max((max(c.values()) for *_, c in rows), default=1)
    row_h = tallest * dot + 1.2 + label_h
    xmin, xmax = 1e9, 0
    for i, (lens, z, sub, crop, counts) in enumerate(rows):
        lo, hi = z["range"][0] * crop, z["range"][1] * crop
        xmin, xmax = min(xmin, lo), max(xmax, hi)
        y0 = -i * row_h
        ax.plot([lo, hi], [y0, y0], color="#D5DCE3", lw=7, solid_capstyle="round", zorder=1)
        xs, ys = [], []
        for k, n in counts.items():
            xs += [k] * n
            ys += [y0 + 1.0 + j * dot for j in range(n)]
        ax.scatter(xs, ys, s=26, color=colors[i % 4], zorder=3, linewidths=0)
        ax.text(lo, y0 - 0.9, f"{z['camera']} · {lens.split(' |')[0]}", fontsize=10, va="top", color="#333")
        ax.text(lo, y0 - 2.75, f"{z['wide_end']:.0%} at the wide end · {z['long_end']:.0%} at the long end",
                fontsize=9.5, va="top", color=colors[i % 4])
    ax.set_xlim(xmin - 6, xmax + 6)
    ax.set_ylim(-(len(rows) - 1) * row_h - label_h - 0.3, tallest * dot + 1.2)
    ax.set_yticks([])
    ax.grid(axis="y", visible=False)
    ax.set_xlabel("Focal length, 35mm equivalent (mm)")


def plot_aperture(ax, shots):
    stops = [1.4, 2, 2.8, 4, 5.6, 8, 11, 16, 22]
    vals = [s.f_number for s in shots if s.f_number]
    counts = [sum(1 for v in vals if (stops[i - 1] if i else 0) * 1.19 < v <= stop * 1.19)
              for i, stop in enumerate(stops)]
    ax.bar(range(len(stops)), counts, color=BLUE, width=0.7)
    ax.set_xticks(range(len(stops)), [f"f/{s:g}" for s in stops])
    ax.set_xlabel("Aperture (nearest full stop)")
    ax.yaxis.get_major_locator().set_params(integer=True)
    ax.grid(axis="x", visible=False)


def plot_shutter(ax, shots):
    edges = [(0, 1 / 1000, "1/1000+"), (1 / 1000, 1 / 250, "1/250–1/999"),
             (1 / 250, 1 / 60, "1/60–1/249"), (1 / 60, 1 / 8, "1/8–1/59"), (1 / 8, 1e9, "Slower")]
    vals = [s.exposure_s for s in shots if s.exposure_s]
    counts = [sum(lo < v <= hi if i else lo <= v <= hi for v in vals) for i, (lo, hi, _) in enumerate(edges)]
    ax.bar(range(len(edges)), counts, color=BLUE, width=0.7)
    ax.set_xticks(range(len(edges)), [e[2] for e in edges], fontsize=9.5)
    ax.set_xlabel("Shutter speed (seconds)")
    ax.yaxis.get_major_locator().set_params(integer=True)
    ax.grid(axis="x", visible=False)


def plot_iso(ax, shots):
    groups = [(0, 200, "≤200"), (200, 800, "250–800"), (800, 3200, "1000–3200"), (3200, 1e9, "4000+")]
    vals = [s.iso for s in shots if s.iso]
    counts = [sum(lo < v <= hi for v in vals) for lo, hi, _ in groups]
    ax.bar(range(len(groups)), counts, color=BLUE, width=0.6)
    ax.set_xticks(range(len(groups)), [g[2] for g in groups])
    ax.set_xlabel("ISO")
    ax.yaxis.get_major_locator().set_params(integer=True)
    ax.grid(axis="x", visible=False)


def make_report(shots: list[Shot], out: Path, title: str | None = None) -> None:
    plt = style()
    fig, axes = plt.subplots(2, 2, figsize=(11, 8.2))
    plot_zoom(axes[0, 0], shots)
    axes[0, 0].set_title("Focal length: one dot per photo")
    plot_aperture(axes[0, 1], shots)
    axes[0, 1].set_title("Aperture")
    plot_shutter(axes[1, 0], shots)
    axes[1, 0].set_title("Shutter speed")
    plot_iso(axes[1, 1], shots)
    axes[1, 1].set_title("ISO")
    fig.suptitle(title or f"Camera settings across {len(shots)} photos", x=0.012, ha="left",
                 fontsize=16, y=0.995)
    fig.tight_layout(rect=(0, 0, 1, 0.97), h_pad=2.2, w_pad=2.5)
    fig.savefig(out / "report.png")
    plt.close(fig)

    # the focal length chart on its own, with where each zoom ends
    fig, ax = plt.subplots(figsize=(7, 4.2))
    plot_zoom(ax, shots)
    ax.set_title("Half my photos sit at one end of the zoom")
    fig.tight_layout()
    fig.savefig(out / "focal_lengths.png")
    plt.close(fig)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("folder", nargs="?", type=Path, help="folder of photos (searched recursively)")
    ap.add_argument("--from-csv", type=Path, help="skip scanning and chart an existing CSV")
    ap.add_argument("--out", type=Path, default=Path("results"), help="output folder")
    ap.add_argument("--crop", type=float, help="crop factor if the camera is not in the built-in list")
    ap.add_argument("--title", help="title for the report")
    args = ap.parse_args(argv)
    if not args.folder and not args.from_csv:
        ap.error("give a photo folder or --from-csv")

    args.out.mkdir(parents=True, exist_ok=True)
    if args.from_csv:
        shots = read_csv(args.from_csv)
    else:
        shots = scan(args.folder, args.crop)
        write_csv(shots, args.out / "photos.csv")
    if not shots:
        sys.exit("No photos with EXIF focal length found.")
    print(summarize(shots))
    make_report(shots, args.out, args.title)
    print(f"\nWrote {args.out / 'report.png'} and {args.out / 'focal_lengths.png'}")


if __name__ == "__main__":
    main()
