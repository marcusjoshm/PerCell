"""Process > Filters: convolution, Gaussian, rank filters, unsharp mask, top hat,
their 3D variants, and Kuwahara.

Rank filters use FIJI's circular kernel (:func:`circular_footprint`); the 3D
variants an ellipsoid. Gaussian, Mean and Variance skip NaN pixels.
"""

from __future__ import annotations

import numpy as np
from numpy.typing import NDArray
from scipy import ndimage as ndi

from percell4.domain.image.gaussian import nan_safe_gaussian_filter
from percell4.domain.image.process._util import (
    as_float,
    circular_footprint,
    ellipsoid_footprint,
    nan_safe_footprint_mean,
)

#: FIJI's default Convolve kernel (a 5x5 Laplacian-like edge enhancer).
DEFAULT_KERNEL: tuple[tuple[float, ...], ...] = tuple(
    tuple(24.0 if (r, c) == (2, 2) else -1.0 for c in range(5)) for r in range(5)
)


def convolve(
    image: NDArray,
    *,
    kernel: tuple[tuple[float, ...], ...] = DEFAULT_KERNEL,
    normalize: bool = True,
) -> NDArray[np.float32]:
    """Process > Filters > Convolve with a custom kernel.

    ``normalize`` divides the kernel by its sum (when the sum is not zero).
    The kernel is applied as written (no flip), as ImageJ's Convolver does.
    """
    k = np.asarray(kernel, dtype=np.float64)
    if normalize and k.sum() != 0:
        k = k / k.sum()
    return ndi.correlate(as_float(image), k.astype(np.float32), mode="nearest")


def gaussian_blur(image: NDArray, *, sigma: float = 2.0) -> NDArray[np.float32]:
    """Process > Filters > Gaussian Blur (NaN-safe)."""
    return nan_safe_gaussian_filter(as_float(image), sigma, mode="nearest")


def median(image: NDArray, *, radius: float = 2.0) -> NDArray[np.float32]:
    """Process > Filters > Median over a circular kernel."""
    return ndi.median_filter(as_float(image), footprint=circular_footprint(radius), mode="nearest")


def mean(image: NDArray, *, radius: float = 2.0) -> NDArray[np.float32]:
    """Process > Filters > Mean over a circular kernel (NaN-safe)."""
    return nan_safe_footprint_mean(image, circular_footprint(radius))


def minimum(image: NDArray, *, radius: float = 2.0) -> NDArray[np.float32]:
    """Process > Filters > Minimum (grey erosion) over a circular kernel."""
    return ndi.minimum_filter(as_float(image), footprint=circular_footprint(radius), mode="nearest")


def maximum(image: NDArray, *, radius: float = 2.0) -> NDArray[np.float32]:
    """Process > Filters > Maximum (grey dilation) over a circular kernel."""
    return ndi.maximum_filter(as_float(image), footprint=circular_footprint(radius), mode="nearest")


def variance(image: NDArray, *, radius: float = 2.0) -> NDArray[np.float32]:
    """Process > Filters > Variance: ``mean(x²) - mean(x)²`` (NaN-safe)."""
    return _variance(image, circular_footprint(radius))


def _variance(image: NDArray, footprint: NDArray[np.bool_]) -> NDArray[np.float32]:
    arr = as_float(image).astype(np.float64)
    m = nan_safe_footprint_mean(arr, footprint).astype(np.float64)
    m2 = nan_safe_footprint_mean(arr * arr, footprint).astype(np.float64)
    return np.clip(m2 - m * m, 0.0, None).astype(np.float32)


def unsharp_mask(
    image: NDArray, *, sigma: float = 1.0, weight: float = 0.6
) -> NDArray[np.float32]:
    """Process > Filters > Unsharp Mask: ``(image - w·blur) / (1 - w)``."""
    arr = as_float(image)
    blurred = nan_safe_gaussian_filter(arr, sigma, mode="nearest")
    return ((arr - weight * blurred) / (1.0 - weight)).astype(np.float32)


def top_hat(
    image: NDArray,
    *,
    radius: float = 2.0,
    light_background: bool = False,
    dont_subtract: bool = False,
) -> NDArray[np.float32]:
    """Process > Filters > Top Hat: the image minus its grey opening.

    ``light_background`` uses the closing instead (dark objects on a bright
    background); ``dont_subtract`` returns the opening (or closing) itself.
    """
    arr = as_float(image)
    fp = circular_footprint(radius)
    if light_background:
        background = ndi.grey_closing(arr, footprint=fp, mode="nearest")
        return background if dont_subtract else (background - arr).astype(np.float32)
    background = ndi.grey_opening(arr, footprint=fp, mode="nearest")
    return background if dont_subtract else (arr - background).astype(np.float32)


# ── 3D variants: (Z, Y, X) stacks ──────────────────────────────


def gaussian_blur_3d(
    image: NDArray, *, sigma_x: float = 2.0, sigma_y: float = 2.0, sigma_z: float = 2.0
) -> NDArray[np.float32]:
    """Process > Filters > Gaussian Blur 3D (NaN-safe)."""
    return nan_safe_gaussian_filter(as_float(image), (sigma_z, sigma_y, sigma_x), mode="nearest")


def median_3d(
    image: NDArray, *, x_radius: float = 2.0, y_radius: float = 2.0, z_radius: float = 2.0
) -> NDArray[np.float32]:
    """Process > Filters > Median 3D over an ellipsoid."""
    fp = ellipsoid_footprint(x_radius, y_radius, z_radius)
    return ndi.median_filter(as_float(image), footprint=fp, mode="nearest")


def mean_3d(
    image: NDArray, *, x_radius: float = 2.0, y_radius: float = 2.0, z_radius: float = 2.0
) -> NDArray[np.float32]:
    """Process > Filters > Mean 3D over an ellipsoid (NaN-safe)."""
    return nan_safe_footprint_mean(image, ellipsoid_footprint(x_radius, y_radius, z_radius))


def minimum_3d(
    image: NDArray, *, x_radius: float = 2.0, y_radius: float = 2.0, z_radius: float = 2.0
) -> NDArray[np.float32]:
    """Process > Filters > Minimum 3D over an ellipsoid."""
    fp = ellipsoid_footprint(x_radius, y_radius, z_radius)
    return ndi.minimum_filter(as_float(image), footprint=fp, mode="nearest")


def maximum_3d(
    image: NDArray, *, x_radius: float = 2.0, y_radius: float = 2.0, z_radius: float = 2.0
) -> NDArray[np.float32]:
    """Process > Filters > Maximum 3D over an ellipsoid."""
    fp = ellipsoid_footprint(x_radius, y_radius, z_radius)
    return ndi.maximum_filter(as_float(image), footprint=fp, mode="nearest")


def variance_3d(
    image: NDArray, *, x_radius: float = 2.0, y_radius: float = 2.0, z_radius: float = 2.0
) -> NDArray[np.float32]:
    """Process > Filters > Variance 3D over an ellipsoid (NaN-safe)."""
    return _variance(image, ellipsoid_footprint(x_radius, y_radius, z_radius))


# ── Kuwahara ───────────────────────────────────────────────────


def kuwahara(image: NDArray, *, size: int = 5) -> NDArray[np.float32]:
    """Process > Filters > Kuwahara: edge-preserving smoothing.

    Each pixel takes the mean of whichever of its four overlapping
    ``(size+1)/2``-square quadrants has the lowest variance. ``size`` is
    the odd sampling-window width.
    """
    if size < 3 or size % 2 == 0:
        raise ValueError(f"Kuwahara size must be an odd number >= 3, got {size}")
    arr = as_float(image).astype(np.float64)
    a = (size - 1) // 2
    s = a + 1
    padded = np.pad(arr, a, mode="reflect")
    integral = np.pad(padded, ((1, 0), (1, 0))).cumsum(0).cumsum(1)
    integral2 = np.pad(padded * padded, ((1, 0), (1, 0))).cumsum(0).cumsum(1)
    h, w = arr.shape
    best_mean = np.zeros_like(arr)
    best_var = np.full_like(arr, np.inf)
    for dy in (0, a):
        for dx in (0, a):
            # Quadrant rows y-a+dy .. y+dy in image coordinates -> padded rows y+dy .. y+dy+a.
            r0, c0 = dy, dx
            total = _box(integral, r0, c0, s, h, w)
            total2 = _box(integral2, r0, c0, s, h, w)
            m = total / (s * s)
            v = total2 / (s * s) - m * m
            better = v < best_var
            best_var = np.where(better, v, best_var)
            best_mean = np.where(better, m, best_mean)
    return best_mean.astype(np.float32)


def _box(integral: NDArray, r0: int, c0: int, s: int, h: int, w: int) -> NDArray:
    """Sum of every ``s x s`` box whose top-left corner is at padded ``(y+r0, x+c0)``."""
    return (
        integral[r0 + s : r0 + s + h, c0 + s : c0 + s + w]
        - integral[r0 : r0 + h, c0 + s : c0 + s + w]
        - integral[r0 + s : r0 + s + h, c0 : c0 + w]
        + integral[r0 : r0 + h, c0 : c0 + w]
    )
