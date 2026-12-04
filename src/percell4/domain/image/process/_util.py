"""Shared helpers for the Process operations: footprints, NaN handling, masks.

Pure numpy / scipy. Every helper returns a new array and leaves its input
unchanged.
"""

from __future__ import annotations

import math

import numpy as np
from numpy.typing import NDArray
from scipy import ndimage as ndi

#: Foreground value of a binary result, as in FIJI's 8-bit masks.
MASK_ON = 255


def as_float(image: NDArray) -> NDArray[np.float32]:
    """A float32 **copy** of ``image``: safe to modify in place."""
    return np.array(image, dtype=np.float32, copy=True)


def circular_footprint(radius: float) -> NDArray[np.bool_]:
    """FIJI's circular rank-filter kernel for ``radius`` (in pixels).

    ImageJ's ``RankFilters`` takes every pixel with ``dx² + dy² <= r² + 1``,
    so radius 1 is the full 3x3 square and radius 0.5 a plus shape.
    """
    if radius < 0:
        raise ValueError(f"radius must be >= 0, got {radius}")
    r2 = radius * radius + 1
    k = int(math.sqrt(r2 + 1e-10))
    yy, xx = np.mgrid[-k : k + 1, -k : k + 1]
    return (xx * xx + yy * yy) <= r2


def ellipsoid_footprint(x_radius: float, y_radius: float, z_radius: float) -> NDArray[np.bool_]:
    """A ``(Z, Y, X)`` ellipsoid kernel, as FIJI's 3D filters use.

    A zero radius on an axis makes the kernel one pixel thick on that axis.
    """
    radii = (z_radius, y_radius, x_radius)
    if any(r < 0 for r in radii):
        raise ValueError(f"radii must be >= 0, got {radii}")
    half = [int(math.floor(r)) for r in radii]
    grids = np.mgrid[tuple(slice(-h, h + 1) for h in half)]
    total = np.zeros(grids[0].shape, dtype=np.float64)
    for g, r in zip(grids, radii, strict=True):
        if r > 0:
            total += (g / r) ** 2
    return total <= 1.0 + 1e-9


def nan_safe_footprint_mean(
    image: NDArray, footprint: NDArray[np.bool_], *, mode: str = "nearest"
) -> NDArray[np.float32]:
    """Mean over ``footprint`` that skips NaN pixels (normalized convolution).

    A pixel with no finite neighbour stays NaN.
    """
    arr = as_float(image)
    finite = np.isfinite(arr)
    weights = footprint.astype(np.float32)
    if finite.all():
        weights /= weights.sum()
        return ndi.correlate(arr, weights, mode=mode)
    zeroed = np.where(finite, arr, np.float32(0))
    num = ndi.correlate(zeroed, weights, mode=mode)
    den = ndi.correlate(finite.astype(np.float32), weights, mode=mode)
    with np.errstate(divide="ignore", invalid="ignore"):
        out = num / den
    return np.where(den > 0, out, np.float32(np.nan)).astype(np.float32)


def fill_nan(arr: NDArray[np.float32], value: float | None = None) -> NDArray[np.float32]:
    """A copy of ``arr`` with NaN replaced by ``value`` (default: the finite mean)."""
    out = np.array(arr, dtype=np.float32, copy=True)
    nan = ~np.isfinite(out)
    if nan.any():
        if value is None:
            finite = out[~nan]
            value = float(finite.mean()) if finite.size else 0.0
        out[nan] = value
    return out


def restore_nan(result: NDArray, source: NDArray) -> NDArray[np.float32]:
    """``result`` as float32 with NaN put back wherever ``source`` was NaN."""
    out = np.array(result, dtype=np.float32, copy=True)
    out[np.isnan(source)] = np.nan
    return out


def as_bool_mask(image: NDArray) -> NDArray[np.bool_]:
    """Foreground of a binary image: every pixel above zero (NaN is background)."""
    arr = np.asarray(image)
    if arr.dtype == bool:
        return arr.copy()
    with np.errstate(invalid="ignore"):
        return np.nan_to_num(arr.astype(np.float64), nan=0.0) > 0


def to_mask_u8(mask: NDArray[np.bool_]) -> NDArray[np.uint8]:
    """A boolean mask as FIJI's 8-bit binary image (0 / 255)."""
    return np.where(mask, np.uint8(MASK_ON), np.uint8(0))


def reduce_to_points(regions: NDArray[np.bool_]) -> NDArray[np.bool_]:
    """One pixel per 8-connected region: the region pixel nearest its centroid.

    Turns plateaus (a maximum several pixels wide) into single points, as
    FIJI's Find Maxima and Ultimate Points do.
    """
    labels, n = ndi.label(regions, structure=np.ones((3, 3), dtype=bool))
    points = np.zeros(regions.shape, dtype=bool)
    if n == 0:
        return points
    centroids = ndi.center_of_mass(regions, labels, range(1, n + 1))
    objects = ndi.find_objects(labels)
    for idx, (sl, centroid) in enumerate(zip(objects, centroids, strict=True), start=1):
        rows, cols = np.nonzero(labels[sl] == idx)
        rows = rows + sl[0].start
        cols = cols + sl[1].start
        d = (rows - centroid[0]) ** 2 + (cols - centroid[1]) ** 2
        best = int(np.argmin(d))
        points[rows[best], cols[best]] = True
    return points
