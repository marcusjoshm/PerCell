"""Process > Noise: add noise, despeckle, remove outliers and NaNs, ROF denoise.

Random operations take a ``seed`` so a recorded result can be reproduced.
"""

from __future__ import annotations

import warnings

import numpy as np
from numpy.typing import NDArray
from scipy import ndimage as ndi
from skimage.restoration import denoise_tv_chambolle

from percell4.domain.image.process._util import (
    as_float,
    circular_footprint,
    fill_nan,
    restore_nan,
)


def add_noise(image: NDArray, *, seed: int = 0) -> NDArray[np.float32]:
    """Process > Noise > Add Noise: Gaussian noise, standard deviation 25."""
    return add_specified_noise(image, standard_deviation=25.0, seed=seed)


def add_specified_noise(
    image: NDArray, *, standard_deviation: float = 25.0, seed: int = 0
) -> NDArray[np.float32]:
    """Process > Noise > Add Specified Noise: Gaussian noise of a chosen SD."""
    arr = as_float(image)
    rng = np.random.default_rng(int(seed))
    return (arr + rng.normal(0.0, standard_deviation, arr.shape)).astype(np.float32)


def salt_and_pepper(
    image: NDArray, *, percent: float = 2.5, seed: int = 0
) -> NDArray[np.float32]:
    """Process > Noise > Salt and Pepper.

    Sets ``percent`` of the pixels, half to the image maximum (salt) and half
    to the minimum (pepper); FIJI's 8-bit version uses 255 and 0.
    """
    arr = as_float(image)
    finite = np.isfinite(arr)
    if not finite.any():
        return arr
    hi, lo = float(arr[finite].max()), float(arr[finite].min())
    n = int(round(arr.size * percent / 100.0))
    rng = np.random.default_rng(int(seed))
    picks = rng.choice(arr.size, size=min(n, arr.size), replace=False)
    flat = arr.reshape(-1)
    half = len(picks) // 2
    flat[picks[:half]] = hi
    flat[picks[half:]] = lo
    return arr


def despeckle(image: NDArray) -> NDArray[np.float32]:
    """Process > Noise > Despeckle: a radius-1 (3x3) median."""
    return ndi.median_filter(as_float(image), footprint=circular_footprint(1.0), mode="nearest")


def remove_outliers(
    image: NDArray,
    *,
    radius: float = 2.0,
    threshold: float = 50.0,
    which: str = "bright",
) -> NDArray[np.float32]:
    """Process > Noise > Remove Outliers.

    A pixel is replaced by the median of its ``radius`` neighbourhood when it
    lies more than ``threshold`` above it (``bright``) or below it (``dark``).
    """
    arr = as_float(image)
    med = ndi.median_filter(arr, footprint=circular_footprint(radius), mode="nearest")
    deviation = arr - med if which == "bright" else med - arr
    with np.errstate(invalid="ignore"):
        outlier = deviation > threshold
    return np.where(outlier, med, arr).astype(np.float32)


def remove_nans(image: NDArray, *, radius: float = 2.0) -> NDArray[np.float32]:
    """Process > Noise > Remove NaNs: NaN pixels become the median of their
    finite neighbours within ``radius``. A NaN with no finite neighbour stays NaN.
    """
    arr = as_float(image)
    nan = np.isnan(arr)
    if not nan.any():
        return arr
    fp = circular_footprint(radius)
    k = fp.shape[0] // 2
    padded = np.pad(arr, k, mode="constant", constant_values=np.nan)
    windows = np.lib.stride_tricks.sliding_window_view(padded, fp.shape)
    rows, cols = np.nonzero(nan)
    neighbours = windows[rows, cols][:, fp]
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)
        arr[rows, cols] = np.nanmedian(neighbours, axis=1)
    return arr


def rof_denoise(
    image: NDArray, *, theta: float = 25.0, iterations: int = 200
) -> NDArray[np.float32]:
    """Process > Noise > ROF Denoise: Rudin-Osher-Fatemi total-variation
    denoising (Chambolle's algorithm). ``theta`` is the regularisation weight
    in intensity units: larger smooths more. NaN stays NaN.
    """
    arr = as_float(image)
    if not np.isfinite(arr).any():
        return arr
    out = denoise_tv_chambolle(
        fill_nan(arr).astype(np.float64), weight=float(theta), max_num_iter=int(iterations)
    )
    return restore_nan(out, arr)
