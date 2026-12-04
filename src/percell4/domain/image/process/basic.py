"""Top-level Process-menu operations: Smooth ... Enhance Local Contrast.

Each function takes a 2D array plus parameters and returns a new array;
none modifies its input.
"""

from __future__ import annotations

import numpy as np
from numpy.typing import NDArray
from scipy import ndimage as ndi
from skimage import exposure, morphology, transform

from percell4.domain.image.process._util import (
    as_float,
    fill_nan,
    reduce_to_points,
    restore_nan,
    to_mask_u8,
)

_SHARPEN = np.array([[-1, -1, -1], [-1, 12, -1], [-1, -1, -1]], dtype=np.float32) / 4.0
_SOBEL_ROWS = np.array([[1, 2, 1], [0, 0, 0], [-1, -2, -1]], dtype=np.float32)
_SOBEL_COLS = _SOBEL_ROWS.T.copy()


def smooth(image: NDArray) -> NDArray[np.float32]:
    """Process > Smooth: the 3x3 mean, edge pixels replicated."""
    return ndi.uniform_filter(as_float(image), size=3, mode="nearest")


def sharpen(image: NDArray) -> NDArray[np.float32]:
    """Process > Sharpen: FIJI's 3x3 kernel (12 centre, -1 around, / 4)."""
    return ndi.correlate(as_float(image), _SHARPEN, mode="nearest")


def find_edges(image: NDArray) -> NDArray[np.float32]:
    """Process > Find Edges: Sobel gradient magnitude ``sqrt(gx² + gy²)``."""
    arr = as_float(image)
    gy = ndi.correlate(arr, _SOBEL_ROWS, mode="nearest")
    gx = ndi.correlate(arr, _SOBEL_COLS, mode="nearest")
    return np.sqrt(gx * gx + gy * gy).astype(np.float32)


def find_maxima(
    image: NDArray,
    *,
    prominence: float = 10.0,
    strict: bool = False,
    exclude_edges: bool = False,
    light_background: bool = False,
) -> NDArray[np.uint8]:
    """Process > Find Maxima, output "Single Points": a 0/255 point mask.

    A maximum is kept when it stands more than ``prominence`` above the
    lowest point connecting it to a higher maximum (``skimage`` h-maxima).
    A plateau gives one point. Without ``strict``, an image whose only
    maximum is below the prominence still reports its highest point, as
    FIJI does. ``exclude_edges`` drops maxima on the image border;
    ``light_background`` finds minima instead. NaN pixels are never maxima.
    """
    arr = as_float(image)
    finite = np.isfinite(arr)
    if not finite.any():
        return np.zeros(arr.shape, dtype=np.uint8)
    if light_background:
        arr = -arr
    arr = fill_nan(arr, float(arr[finite].min()))
    if prominence > 0:
        regions = morphology.h_maxima(arr, prominence).astype(bool)
    else:
        regions = morphology.local_maxima(arr, connectivity=2).astype(bool)
    regions &= finite
    if not strict and not regions.any() and arr.max() > arr.min():
        regions = (arr == arr.max()) & finite
    if exclude_edges:
        labels, n = ndi.label(regions, structure=np.ones((3, 3), dtype=bool))
        if n:
            border = np.unique(np.concatenate(
                [labels[0], labels[-1], labels[:, 0], labels[:, -1]]
            ))
            regions &= ~np.isin(labels, border[border > 0])
    return to_mask_u8(reduce_to_points(regions))


def enhance_contrast(
    image: NDArray,
    *,
    saturated: float = 0.35,
    normalize: bool = True,
    equalize: bool = False,
) -> NDArray[np.float32]:
    """Process > Enhance Contrast.

    ``equalize`` maps the image through its cumulative histogram (256 bins)
    and keeps the original range. Otherwise ``normalize`` stretches the
    image so ``saturated`` percent of pixels (split between both ends)
    saturate, onto 0..1 as FIJI does for 32-bit images. With neither, FIJI
    changes only the display, so the pixels come back unchanged. NaN stays NaN.
    """
    arr = as_float(image)
    finite = np.isfinite(arr)
    if not finite.any():
        return arr
    values = arr[finite]
    if equalize:
        lo, hi = float(values.min()), float(values.max())
        if hi <= lo:
            return arr
        out = np.full(arr.shape, np.nan, dtype=np.float32)
        out[finite] = exposure.equalize_hist(values, nbins=256) * (hi - lo) + lo
        return out
    if not normalize:
        return arr
    lo, hi = np.percentile(values, [saturated / 2.0, 100.0 - saturated / 2.0])
    if hi <= lo:
        return restore_nan(np.zeros(arr.shape, dtype=np.float32), arr)
    out = np.clip((arr - lo) / (hi - lo), 0.0, 1.0)
    return out.astype(np.float32)


def subtract_background(
    image: NDArray,
    *,
    radius: float = 50.0,
    light_background: bool = False,
    sliding_paraboloid: bool = False,
    disable_smoothing: bool = False,
    create_background: bool = False,
) -> NDArray[np.float32]:
    """Process > Subtract Background (rolling ball or sliding paraboloid).

    The background is a grey-scale opening of the image by a ball (or a
    paraboloid) of ``radius`` pixels, the intensity axis in the same units
    as the pixels, as ImageJ's rolling ball. As in ImageJ the image is
    smoothed 3x3 first unless ``disable_smoothing``, and for a radius above
    10 the background is found on a shrunken image (block minimum) and
    interpolated back. ``light_background`` treats a bright background
    (objects darker than it); ``create_background`` returns the background
    itself instead of the subtracted image. NaN stays NaN.
    """
    arr = as_float(image)
    nan = np.isnan(arr)
    finite = ~nan
    if not finite.any():
        return arr
    work = fill_nan(arr, float(np.median(arr[finite])))
    if light_background:
        work = -work
    background = _rolling_background(
        work, radius, paraboloid=sliding_paraboloid, smooth=not disable_smoothing
    )
    out = background if create_background else work - background
    if light_background:
        out = -out
    return restore_nan(out, arr)


def _rolling_background(
    image: NDArray[np.float32], radius: float, *, paraboloid: bool, smooth: bool
) -> NDArray[np.float32]:
    work = ndi.uniform_filter(image, size=3, mode="nearest") if smooth else image
    shrink = 1 if radius <= 10 else 2 if radius <= 30 else 4 if radius <= 100 else 8
    small = _block_min(work, shrink) if shrink > 1 else work
    r = max(radius / shrink, 1.0)
    k = int(np.ceil(r))
    yy, xx = np.mgrid[-k : k + 1, -k : k + 1].astype(np.float64)
    d2 = xx * xx + yy * yy
    footprint = d2 <= r * r
    if paraboloid:
        heights = -d2 / (2.0 * r)
    else:
        heights = np.sqrt(np.clip(r * r - d2, 0.0, None))
    heights = np.where(footprint, heights, 0.0)
    bg = ndi.grey_opening(small, footprint=footprint, structure=heights, mode="nearest")
    if shrink > 1:
        bg = transform.resize(
            bg, image.shape, order=1, mode="edge", preserve_range=True, anti_aliasing=False
        )
    return np.asarray(bg, dtype=np.float32)


def _block_min(image: NDArray[np.float32], factor: int) -> NDArray[np.float32]:
    h, w = image.shape
    ph, pw = (-h) % factor, (-w) % factor
    padded = np.pad(image, ((0, ph), (0, pw)), mode="edge")
    blocks = padded.reshape(padded.shape[0] // factor, factor, padded.shape[1] // factor, factor)
    return blocks.min(axis=(1, 3))


def enhance_local_contrast(
    image: NDArray,
    *,
    blocksize: int = 127,
    histogram_bins: int = 256,
    maximum_slope: float = 3.0,
) -> NDArray[np.float32]:
    """Process > Enhance Local Contrast (CLAHE).

    ``maximum_slope`` limits each block's histogram to that many times the
    average bin count (``skimage`` ``clip_limit = slope / bins``). The result
    keeps the input's intensity range. NaN stays NaN.
    """
    arr = as_float(image)
    finite = np.isfinite(arr)
    if not finite.any():
        return arr
    lo, hi = float(arr[finite].min()), float(arr[finite].max())
    if hi <= lo:
        return arr
    norm = np.clip(fill_nan((arr - lo) / (hi - lo), 0.0), 0.0, 1.0)
    kernel = max(2, min(int(blocksize), max(arr.shape)))
    out = exposure.equalize_adapthist(
        norm,
        kernel_size=kernel,
        clip_limit=float(maximum_slope) / float(histogram_bins),
        nbins=int(histogram_bins),
    )
    return restore_nan(out * (hi - lo) + lo, arr)
