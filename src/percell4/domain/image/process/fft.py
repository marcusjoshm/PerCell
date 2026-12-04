"""Process > FFT: power spectrum, inverse, bandpass, swap quadrants, custom filter.

PerCell stores channels as real float32 images, so the complex transform
never leaves a function: :func:`fft_power_spectrum` returns what FIJI shows
(the log-scaled power spectrum, zero frequency at the centre), and
:func:`inverse_fft` takes the original image plus that spectrum, edited or
not, and transforms back with the edits applied as a frequency mask. FIJI
pads to a power of two before transforming; here the spectrum has the
image's own shape so it stays aligned with it as a channel. NaN pixels are
filled with the image mean for the transform and restored afterwards.
"""

from __future__ import annotations

import numpy as np
from numpy.typing import NDArray

from percell4.domain.image.process._util import as_float, fill_nan, restore_nan

#: Power-spectrum display range. FIJI keeps 0 and 255 free in its 8-bit
#: spectrum so a region filled black (remove) or white (keep) can be told apart.
SPECTRUM_MIN = 1.0
SPECTRUM_MAX = 253.0

STRIPE_CHOICES: tuple[str, ...] = ("none", "horizontal", "vertical")


def fft_power_spectrum(image: NDArray) -> NDArray[np.float32]:
    """Process > FFT > FFT: the log power spectrum scaled to 1..253, quadrants
    swapped so the zero frequency sits at the centre."""
    arr = fill_nan(as_float(image))
    power = np.abs(np.fft.fft2(arr.astype(np.float64))) ** 2
    logp = np.fft.fftshift(np.log1p(power))
    lo, hi = float(logp.min()), float(logp.max())
    if hi <= lo:
        return np.full(arr.shape, SPECTRUM_MIN, dtype=np.float32)
    scaled = SPECTRUM_MIN + (logp - lo) * (SPECTRUM_MAX - SPECTRUM_MIN) / (hi - lo)
    return scaled.astype(np.float32)


def _point_symmetric(mask_unshifted: NDArray[np.bool_]) -> NDArray[np.bool_]:
    """``mask[-i mod n, -j mod m]``: the frequency each pixel is conjugate to."""
    return np.roll(np.flip(mask_unshifted, axis=(0, 1)), 1, axis=(0, 1))


def inverse_fft(image: NDArray, spectrum: NDArray) -> NDArray[np.float32]:
    """Process > FFT > Inverse FFT, with FIJI's spectrum-editing rules.

    ``spectrum`` is the power spectrum of ``image`` (centred, as
    :func:`fft_power_spectrum` returns it), possibly edited: frequencies
    where it is 0 (filled black) are removed; if any pixel is 255 (filled
    white) only those frequencies are kept. Both masks are made symmetric
    so the result stays real. An unedited spectrum gives back ``image``.
    """
    arr = as_float(image)
    spec = np.asarray(spectrum, dtype=np.float32)
    keep = np.ones(arr.shape, dtype=bool)
    white = np.fft.ifftshift(spec >= 255)
    black = np.fft.ifftshift(spec <= 0)
    if white.any():
        keep = white | _point_symmetric(white)
    if black.any():
        keep &= ~(black | _point_symmetric(black))
    f = np.fft.fft2(fill_nan(arr).astype(np.float64))
    out = np.real(np.fft.ifft2(f * keep))
    return restore_nan(out, arr)


def swap_quadrants(image: NDArray) -> NDArray[np.float32]:
    """Process > FFT > Swap Quadrants: exchange diagonal quadrants (fftshift)."""
    return np.fft.fftshift(as_float(image)).astype(np.float32)


def custom_filter(image: NDArray, filter_image: NDArray) -> NDArray[np.float32]:
    """Process > FFT > Custom Filter.

    ``filter_image`` is a centred frequency-domain filter with the image's
    shape; it is scaled so its maximum is 1 (FIJI scales an 8-bit filter by
    1/255) and multiplied with the image's transform. An all-equal filter
    returns the image.
    """
    arr = as_float(image)
    filt = np.nan_to_num(np.asarray(filter_image, dtype=np.float64), nan=0.0)
    peak = float(filt.max())
    weights = filt / peak if peak > 0 else np.zeros_like(filt)
    f = np.fft.fft2(fill_nan(arr).astype(np.float64))
    out = np.real(np.fft.ifft2(f * np.fft.ifftshift(weights)))
    return restore_nan(out, arr)


def bandpass_filter(
    image: NDArray,
    *,
    filter_large: float = 40.0,
    filter_small: float = 3.0,
    suppress_stripes: str = "none",
    tolerance: float = 5.0,
    autoscale: bool = True,
    saturate: bool = False,
) -> NDArray[np.float32]:
    """Process > FFT > Bandpass Filter.

    Removes structures larger than ``filter_large`` and smaller than
    ``filter_small`` pixels with ImageJ's Gaussian frequency filter, on an
    image mirror-padded to a power of two at least 1.5 times its size.
    ``suppress_stripes`` also removes horizontal or vertical stripes within
    ``tolerance`` percent of that direction. The mean (zero frequency) is
    kept. ``autoscale`` stretches the result back to the input's range
    (``saturate`` allows 1% of pixels to saturate while doing so).
    """
    if suppress_stripes not in STRIPE_CHOICES:
        raise ValueError(f"suppress_stripes must be one of {STRIPE_CHOICES}")
    arr = as_float(image)
    finite = np.isfinite(arr)
    if not finite.any():
        return arr
    work = fill_nan(arr).astype(np.float64)
    h, w = work.shape
    n = 2
    while n < 1.5 * max(h, w):
        n *= 2
    pad_top, pad_left = (n - h) // 2, (n - w) // 2
    padded = np.pad(
        work, ((pad_top, n - h - pad_top), (pad_left, n - w - pad_left)), mode="symmetric"
    )
    freq = np.fft.fftfreq(n) * n  # frequency index, -n/2 .. n/2
    rows, cols = np.meshgrid(freq, freq, indexing="ij")
    r2 = rows * rows + cols * cols
    scale_large = (2.0 * filter_large / n) ** 2
    scale_small = (2.0 * filter_small / n) ** 2
    factor = (1.0 - np.exp(-r2 * scale_large)) * np.exp(-r2 * scale_small)
    if suppress_stripes != "none":
        tol = max(tolerance, 1e-3) / 100.0
        # Horizontal stripes vary along y only: their energy lies on the
        # column-0 axis of the spectrum (along = rows). Suppress frequencies
        # within ``tol`` of that direction.
        across, along = (cols, rows) if suppress_stripes == "horizontal" else (rows, cols)
        with np.errstate(divide="ignore", invalid="ignore"):
            ratio = np.where(along != 0, across / (tol * np.abs(along)), np.inf)
        factor *= 1.0 - np.exp(-(ratio * ratio))
    factor[0, 0] = 1.0
    filtered = np.real(np.fft.ifft2(np.fft.fft2(padded) * factor))
    out = filtered[pad_top : pad_top + h, pad_left : pad_left + w]
    if autoscale:
        src = work[finite]
        lo_in, hi_in = float(src.min()), float(src.max())
        vals = out[finite]
        if saturate:
            lo_out, hi_out = np.percentile(vals, [0.5, 99.5])
        else:
            lo_out, hi_out = float(vals.min()), float(vals.max())
        if hi_out > lo_out and hi_in > lo_in:
            out = (out - lo_out) * (hi_in - lo_in) / (hi_out - lo_out) + lo_in
            if saturate:
                out = np.clip(out, lo_in, hi_in)
    return restore_nan(out, arr)
