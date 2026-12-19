"""
Sentinel-1 SAR flood-change analysis.

Radar sees through cloud, so it works during the monsoon when optical
Sentinel-2 imagery is often almost entirely cloud-covered during monsoon/storm weather.

Method (standard SAR change detection):
  1. Pair a pre-event and post-event acquisition with the SAME viewing
     geometry (same orbit direction, ideally same relative orbit).
  2. Speckle-filter the VV backscatter (boxcar, valid-pixel aware).
  3. Convert to dB. Open water is smooth, so it reflects the radar away
     and appears very dark.
  4. Flag a pixel as newly flooded only if it is dark after the event,
     was NOT dark before (so permanent water and radar shadow are
     excluded), and darkened strongly (dB drop).
  5. Remove tiny isolated patches (speckle noise).
"""
import os
from datetime import datetime

import numpy as np
import rasterio
import matplotlib.pyplot as plt
from matplotlib.colors import ListedColormap
from scipy import ndimage as ndi

from src.analysis import save_geotiff


# ---------------------------------------------------------------- selection

def _parse_day(scene):
    return datetime.fromisoformat(
        scene["date"].replace("Z", "+00:00")
    ).date()


def _geometry_tier(before, after):
    """
    0 = same orbit direction AND same relative orbit (best: identical geometry)
    1 = same orbit direction, different relative orbit (different incidence angle)
    2 = orbit information missing in the catalog (geometry unverified)
    None = opposite orbit directions (not comparable; rejected)
    """
    bo, ao = before.get("orbit_state"), after.get("orbit_state")
    br, ar = before.get("relative_orbit"), after.get("relative_orbit")
    dir_known = bool(bo) and bool(ao)

    if dir_known and bo != ao:
        return None
    if br is not None and ar is not None:
        if br == ar:
            return 0
        return 1 if dir_known else 2
    return 2


TIER_LABELS = {
    0: "same orbit direction and same relative orbit",
    1: "same orbit direction, different relative orbit",
    2: "orbit geometry not reported by catalog (unverified)",
}


def choose_s1_pair(before_scenes, after_scenes, allow_different_orbit=True):
    """
    Pick the best before/after Sentinel-1 pair.

    Preference: matching geometry first, then the shortest time gap (which keeps
    both images closest to the event). Opposite orbit directions are never paired.
    """
    def usable(scenes):
        seen, out = set(), []
        for s in scenes:
            if not s.get("date"):
                continue
            key = (_parse_day(s), s.get("orbit_state"), s.get("relative_orbit"))
            if key in seen:      # several slices of one pass over the AOI
                continue
            seen.add(key)
            out.append(s)
        return out

    before_list, after_list = usable(before_scenes), usable(after_scenes)
    if not before_list or not after_list:
        raise RuntimeError(
            f"Sentinel-1 search found {len(before_list)} pre-event and "
            f"{len(after_list)} post-event acquisitions. Widen the date "
            "windows (Sentinel-1 revisits roughly every 6-12 days)."
        )

    best = None
    for b in before_list:
        for a in after_list:
            tier = _geometry_tier(b, a)
            if tier is None:
                continue
            gap = (_parse_day(a) - _parse_day(b)).days
            if gap <= 0:
                continue
            key = (tier, gap)
            if best is None or key < best[0]:
                best = (key, b, a)

    if best is None:
        raise RuntimeError(
            "No Sentinel-1 before/after pair has comparable viewing geometry "
            "(only opposite ascending/descending passes were found). Widen "
            "the date windows."
        )

    (tier, gap), b, a = best
    if tier > 0 and not allow_different_orbit:
        raise RuntimeError(
            "No pair with the same relative orbit exists in these windows "
            f"(best available: {TIER_LABELS[tier]}). Sentinel-1 repeats its "
            "orbit every 12 days, so widen the windows or set "
            "S1_ALLOW_DIFFERENT_ORBIT=true."
        )
    return {
        "before": b, "after": a,
        "geometry_match": TIER_LABELS[tier],
        "geometry_tier": tier,
        "days_between": gap,
    }


# ----------------------------------------------------------------- analysis

def read_sar_image(path):
    with rasterio.open(path) as src:
        if src.count != 3:
            raise ValueError(f"{path}: expected 3 bands (VV, VH, mask), found {src.count}")
        image = src.read().astype("float32")
        profile = src.profile.copy()
    vv, vh, mask = image
    valid = (
        (mask > 0) & np.isfinite(vv) & np.isfinite(vh) & (vv > 0) & (vh > 0)
    )
    return {"vv": vv, "vh": vh, "valid": valid, "profile": profile}


def speckle_filter(linear, valid, window):
    """Boxcar mean in the LINEAR domain, ignoring invalid pixels."""
    out = np.full(linear.shape, np.nan, dtype="float32")
    if window <= 1:
        out[valid] = linear[valid]
        return out
    values = np.where(valid, linear, 0).astype("float32")
    weights = valid.astype("float32")
    num = ndi.uniform_filter(values, size=window, mode="nearest")
    den = ndi.uniform_filter(weights, size=window, mode="nearest")
    ok = valid & (den > 0)
    out[ok] = num[ok] / den[ok]
    return out


def to_db(linear):
    out = np.full(linear.shape, np.nan, dtype="float32")
    ok = np.isfinite(linear) & (linear > 0)
    out[ok] = 10.0 * np.log10(linear[ok])
    return out


def remove_small_patches(mask, min_pixels):
    if min_pixels <= 1 or not mask.any():
        return mask
    labels, count = ndi.label(mask, structure=np.ones((3, 3)))
    sizes = ndi.sum(mask, labels, index=np.arange(1, count + 1))
    keep = np.zeros(count + 1, dtype=bool)
    keep[1:] = sizes >= min_pixels
    return keep[labels]


def run_sar_flood_analysis(
    before_path, after_path, output_dir,
    water_db=-16.0, change_db=-3.0, speckle_window=5,
    min_valid_percent=80.0, min_patch_pixels=20, vh_confirm_db=None,
    region_label=None,
):
    before = read_sar_image(before_path)
    after = read_sar_image(after_path)
    bp, ap = before["profile"], after["profile"]

    if (
        bp["crs"] != ap["crs"] or bp["transform"] != ap["transform"]
        or bp["width"] != ap["width"] or bp["height"] != ap["height"]
    ):
        raise ValueError(
            "Before/after rasters are not aligned. "
            "Use the same bbox, CRS and resolution."
        )

    b_vv = to_db(speckle_filter(before["vv"], before["valid"], speckle_window))
    a_vv = to_db(speckle_filter(after["vv"], after["valid"], speckle_window))

    common = (
        before["valid"] & after["valid"] & np.isfinite(b_vv) & np.isfinite(a_vv)
    )
    valid_count = int(common.sum())
    total_count = int(common.size)
    valid_percent = 100.0 * valid_count / total_count
    if valid_count == 0 or valid_percent < min_valid_percent:
        raise ValueError(
            f"Only {valid_percent:.2f}% of the area is covered by valid SAR "
            f"data in BOTH images (minimum required: {min_valid_percent:.1f}%). "
            "The scene footprint probably does not fully cover the study area."
        )

    diff = np.full(b_vv.shape, np.nan, dtype="float32")
    diff[common] = a_vv[common] - b_vv[common]

    water_before = common & (b_vv < water_db)
    water_after = common & (a_vv < water_db)

    candidate = water_after & ~water_before & (diff < change_db)
    if vh_confirm_db is not None:
        a_vh = to_db(speckle_filter(after["vh"], after["valid"], speckle_window))
        candidate &= np.isfinite(a_vh) & (a_vh < vh_confirm_db)
    candidate = remove_small_patches(candidate, min_patch_pixels)

    os.makedirs(output_dir, exist_ok=True)
    save_geotiff(os.path.join(output_dir, "s1_before_vv_db.tif"), b_vv, bp)
    save_geotiff(os.path.join(output_dir, "s1_after_vv_db.tif"), a_vv, ap)
    save_geotiff(os.path.join(output_dir, "s1_change_db.tif"), diff, bp)
    save_geotiff(
        os.path.join(output_dir, "potential_new_flood.tif"),
        np.where(common, candidate.astype("float32"), np.nan), bp,
    )
    suffix = f" — {region_label}" if region_label else ""
    for name, arr, label in (
        ("before_preview.png", b_vv, "Sentinel-1 Before — VV backscatter (dB)"),
        ("after_preview.png", a_vv, "Sentinel-1 After — VV backscatter (dB)"),
    ):
        fig_prev, ax_prev = plt.subplots(figsize=(8, 8))
        ax_prev.imshow(np.ma.masked_invalid(arr), cmap="gray", vmin=-25, vmax=0)
        ax_prev.set_title(f"{label}{suffix}")
        ax_prev.axis("off")
        plt.tight_layout()
        plt.savefig(os.path.join(output_dir, name), dpi=160, bbox_inches="tight")
        plt.close(fig_prev)

    fig, axes = plt.subplots(2, 2, figsize=(14, 11))
    panels = [
        (b_vv, "Before — VV backscatter (dB)", "gray", -25, 0),
        (a_vv, "After — VV backscatter (dB)", "gray", -25, 0),
        (diff, "Change (After − Before, dB)", "RdBu", -10, 10),
    ]
    for ax, (arr, title, cmap, vmin, vmax) in zip(axes.flat, panels):
        im = ax.imshow(np.ma.masked_invalid(arr), cmap=cmap, vmin=vmin, vmax=vmax)
        ax.set_title(title)
        ax.axis("off")
        fig.colorbar(im, ax=ax, fraction=0.046, pad=0.02)
    ax = axes.flat[3]
    ax.imshow(np.ma.masked_invalid(a_vv), cmap="gray", vmin=-25, vmax=0)
    overlay = np.ma.masked_where(~candidate, candidate.astype("float32"))
    ax.imshow(overlay, cmap=ListedColormap(["#e60000"]), vmin=0, vmax=1, alpha=0.9)
    ax.set_title("Potential newly flooded pixels (red)")
    ax.axis("off")
    suffix = f" — {region_label}" if region_label else ""
    plt.suptitle(f"AEGIS{suffix} — Sentinel-1 SAR Flood Change Analysis")
    plt.tight_layout()
    plt.savefig(
        os.path.join(output_dir, "change_map.png"), dpi=180, bbox_inches="tight"
    )
    plt.close()

    transform = bp["transform"]
    pixel_area_m2 = abs(transform.a * transform.e - transform.b * transform.d)
    to_ha = pixel_area_m2 / 10000.0
    flood_pixels = int(candidate.sum())

    return {
        "method": "Sentinel-1 GRD VV change detection (speckle-filtered dB)",
        "crs": str(bp["crs"]),
        "pixel_size_m": [abs(transform.a), abs(transform.e)],
        "pixel_area_m2": round(pixel_area_m2, 4),
        "valid_common_pixels": valid_count,
        "total_pixels": total_count,
        "valid_common_percentage": round(valid_percent, 2),
        "water_before_hectares": round(int(water_before.sum()) * to_ha, 3),
        "water_after_hectares": round(int(water_after.sum()) * to_ha, 3),
        "potential_new_flood_pixels": flood_pixels,
        "potential_new_flood_area_hectares": round(flood_pixels * to_ha, 3),
        "warning": (
            "Potential flood extent from SAR change detection, not a confirmed "
            "flood boundary. Flooded buildings and dense urban areas are "
            "typically MISSED (double-bounce raises backscatter), flooded "
            "vegetation can be missed, and wind-roughened water, radar shadow "
            "and smooth surfaces can cause errors. Validate against ground "
            "reports or authoritative reference data."
        ),
    }
