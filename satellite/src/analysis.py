import os
import numpy as np
import rasterio
import matplotlib.pyplot as plt

INVALID_SCL = [0, 1, 3, 8, 9, 10, 11]


def read_satellite_image(path):
    with rasterio.open(path) as src:
        if src.count != 6:
            raise ValueError(
                f"{path}: expected 6 bands, found {src.count}"
            )
        image = src.read().astype("float32")
        profile = src.profile.copy()

    blue, green, red, nir, scl_raw, data_mask = image
    scl = np.rint(scl_raw).astype("int16")
    valid = (
        (data_mask > 0)
        & np.isfinite(green)
        & np.isfinite(nir)
        & (~np.isin(scl, INVALID_SCL))
    )
    return {
        "blue": blue, "green": green, "red": red, "nir": nir,
        "scl": scl, "valid": valid, "profile": profile,
    }


def calculate_ndwi(green, nir, valid):
    denominator = green + nir
    result = np.full(green.shape, np.nan, dtype="float32")
    safe = valid & np.isfinite(denominator) & (np.abs(denominator) > 1e-6)
    result[safe] = (green[safe] - nir[safe]) / denominator[safe]
    return result


def save_geotiff(path, array, profile):
    out_profile = profile.copy()
    out_profile.update(
        driver="GTiff", count=1, dtype="float32",
        nodata=-9999.0, compress="deflate"
    )
    output = np.where(np.isfinite(array), array, -9999.0).astype("float32")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with rasterio.open(path, "w", **out_profile) as dst:
        dst.write(output, 1)


def save_rgb(path, image, title):
    rgb = np.stack(
        [image["red"], image["green"], image["blue"]], axis=-1
    )
    rgb = np.clip(rgb * 2.5, 0, 1)
    rgb[~image["valid"]] = 0
    plt.figure(figsize=(8, 8))
    plt.imshow(rgb)
    plt.title(title)
    plt.axis("off")
    plt.tight_layout()
    plt.savefig(path, dpi=160, bbox_inches="tight")
    plt.close()


def write_preview_map(tif_path, out_png, title):
    """Render a single-band GeoTIFF as a PNG preview for the AEGIS UI."""
    with rasterio.open(tif_path) as src:
        array = src.read(1).astype("float32")
        nodata = src.nodata
    if nodata is not None:
        array = np.where(array == nodata, np.nan, array)
    fig, ax = plt.subplots(figsize=(8, 8))
    image = ax.imshow(np.ma.masked_invalid(array), cmap="Reds")
    ax.set_title(title)
    ax.axis("off")
    fig.colorbar(image, ax=ax, fraction=0.046, pad=0.02)
    plt.tight_layout()
    plt.savefig(out_png, dpi=170, bbox_inches="tight")
    plt.close()


def run_flood_analysis(
    before_path, after_path, output_dir,
    ndwi_threshold=0.20, change_threshold=0.15,
    min_valid_percent=20.0, region_label=None,
):
    before = read_satellite_image(before_path)
    after = read_satellite_image(after_path)
    bp, ap = before["profile"], after["profile"]

    if (
        bp["crs"] != ap["crs"]
        or bp["transform"] != ap["transform"]
        or bp["width"] != ap["width"]
        or bp["height"] != ap["height"]
    ):
        raise ValueError(
            "Before/after rasters are not aligned. "
            "Use the same bbox, CRS and resolution."
        )

    before_ndwi = calculate_ndwi(
        before["green"], before["nir"], before["valid"]
    )
    after_ndwi = calculate_ndwi(
        after["green"], after["nir"], after["valid"]
    )
    common = (
        before["valid"] & after["valid"]
        & np.isfinite(before_ndwi) & np.isfinite(after_ndwi)
    )

    valid_count = int(common.sum())
    total_count = int(common.size)
    valid_percent = 100.0 * valid_count / total_count

    if valid_count == 0 or valid_percent < min_valid_percent:
        raise ValueError(
            f"Only {valid_percent:.2f}% of pixels are clear in BOTH "
            f"images (minimum required: {min_valid_percent:.1f}%). "
            "The selected dates are too cloudy for reliable comparison. "
            "Widen the date windows to find clearer Sentinel-2 scenes; "
            "do not increase the cloud limit to force a download."
        )

    change = np.full(before_ndwi.shape, np.nan, dtype="float32")
    change[common] = after_ndwi[common] - before_ndwi[common]

    newly_water = (
        common
        & (before_ndwi <= ndwi_threshold)
        & (after_ndwi > ndwi_threshold)
        & (change > change_threshold)
    )

    os.makedirs(output_dir, exist_ok=True)
    save_geotiff(os.path.join(output_dir, "ndwi_before.tif"), before_ndwi, bp)
    save_geotiff(os.path.join(output_dir, "ndwi_after.tif"), after_ndwi, ap)
    save_geotiff(os.path.join(output_dir, "ndwi_change.tif"), change, bp)
    save_geotiff(
        os.path.join(output_dir, "potential_new_water.tif"),
        np.where(common, newly_water.astype("float32"), np.nan), bp
    )
    save_rgb(os.path.join(output_dir, "before_preview.png"), before, "Sentinel-2 Before")
    save_rgb(os.path.join(output_dir, "after_preview.png"), after, "Sentinel-2 After")

    fig, axes = plt.subplots(2, 2, figsize=(14, 11))
    plots = [
        (before_ndwi, "Before — NDWI", "BrBG", -1, 1),
        (after_ndwi, "After — NDWI", "BrBG", -1, 1),
        (change, "NDWI Change", "RdYlBu", -0.5, 0.5),
        (np.where(common, newly_water, np.nan),
         "Potential newly water-like pixels", "Reds", 0, 1),
    ]
    for ax, (arr, title, cmap, vmin, vmax) in zip(axes.flat, plots):
        ax.imshow(np.ma.masked_invalid(arr), cmap=cmap, vmin=vmin, vmax=vmax)
        ax.set_title(title)
        ax.axis("off")
    suffix = f" — {region_label}" if region_label else ""
    plt.suptitle(f"AEGIS{suffix} — Sentinel-2 Flood Change Analysis")
    plt.tight_layout()
    plt.savefig(
        os.path.join(output_dir, "change_map.png"),
        dpi=180, bbox_inches="tight"
    )
    plt.close()

    # Compute area from actual georeferenced pixel dimensions, not a hardcoded 10m.
    transform = bp["transform"]
    pixel_area_m2 = abs(
        transform.a * transform.e - transform.b * transform.d
    )
    candidate_count = int(newly_water.sum())

    return {
        "method": "Sentinel-2 L2A NDWI pre/post comparison",
        "crs": str(bp["crs"]),
        "pixel_size_m": [abs(transform.a), abs(transform.e)],
        "pixel_area_m2": round(pixel_area_m2, 4),
        "valid_common_pixels": valid_count,
        "total_pixels": total_count,
        "valid_common_percentage": round(valid_percent, 2),
        "potential_new_water_pixels": candidate_count,
        "potential_new_water_area_hectares": round(
            candidate_count * pixel_area_m2 / 10000, 3
        ),
        "warning": (
            "Potential water-related change only, not confirmed flood extent. "
            "Cloud/shadow masking, vegetation, soil moisture, river seasonality "
            "and threshold choice can affect results. Validate independently."
        ),
    }
