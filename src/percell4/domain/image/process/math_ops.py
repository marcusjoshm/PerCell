"""Process > Math: per-pixel arithmetic with a constant, and unary functions.

Results are float32, following ImageJ's 32-bit rules: Square Root and Gamma
of a non-positive pixel give 0, Log of one gives NaN, division by zero gives
infinity, and NaN pixels stay NaN. AND, OR and
XOR work on the integer part of each pixel.
"""

from __future__ import annotations

import numpy as np
from numpy.typing import NDArray

from percell4.domain.image.process._util import as_float


def add(image: NDArray, *, value: float = 25.0) -> NDArray[np.float32]:
    """Process > Math > Add."""
    return (as_float(image) + np.float32(value)).astype(np.float32)


def subtract(image: NDArray, *, value: float = 25.0) -> NDArray[np.float32]:
    """Process > Math > Subtract."""
    return (as_float(image) - np.float32(value)).astype(np.float32)


def multiply(image: NDArray, *, value: float = 1.25) -> NDArray[np.float32]:
    """Process > Math > Multiply."""
    return (as_float(image) * np.float32(value)).astype(np.float32)


def divide(image: NDArray, *, value: float = 1.25) -> NDArray[np.float32]:
    """Process > Math > Divide (by zero gives +/- infinity, 0/0 NaN)."""
    with np.errstate(divide="ignore", invalid="ignore"):
        return (as_float(image) / np.float32(value)).astype(np.float32)


def _bitwise(image: NDArray, value: int, op) -> NDArray[np.float32]:
    arr = as_float(image)
    finite = np.isfinite(arr)
    ints = np.trunc(np.where(finite, arr, 0)).astype(np.int64)
    out = op(ints, np.int64(value)).astype(np.float32)
    out[~finite] = arr[~finite]
    return out


def bitwise_and(image: NDArray, *, value: int = 255) -> NDArray[np.float32]:
    """Process > Math > AND."""
    return _bitwise(image, value, np.bitwise_and)


def bitwise_or(image: NDArray, *, value: int = 0) -> NDArray[np.float32]:
    """Process > Math > OR."""
    return _bitwise(image, value, np.bitwise_or)


def bitwise_xor(image: NDArray, *, value: int = 0) -> NDArray[np.float32]:
    """Process > Math > XOR."""
    return _bitwise(image, value, np.bitwise_xor)


def min_value(image: NDArray, *, value: float = 0.0) -> NDArray[np.float32]:
    """Process > Math > Min: pixels below ``value`` are raised to it."""
    arr = as_float(image)
    return np.where(arr < value, np.float32(value), arr).astype(np.float32)


def max_value(image: NDArray, *, value: float = 255.0) -> NDArray[np.float32]:
    """Process > Math > Max: pixels above ``value`` are lowered to it."""
    arr = as_float(image)
    return np.where(arr > value, np.float32(value), arr).astype(np.float32)


def gamma(image: NDArray, *, value: float = 0.5) -> NDArray[np.float32]:
    """Process > Math > Gamma: ``pixel ** value``; non-positive pixels give 0."""
    arr = as_float(image)
    with np.errstate(divide="ignore", invalid="ignore"):
        out = np.where(arr > 0, np.power(np.where(arr > 0, arr, 1), value), 0)
    out = out.astype(np.float32)
    out[np.isnan(arr)] = np.nan
    return out


def set_value(image: NDArray, *, value: float = 25.0) -> NDArray[np.float32]:
    """Process > Math > Set: every pixel becomes ``value``."""
    return np.full(np.shape(image), value, dtype=np.float32)


def log(image: NDArray) -> NDArray[np.float32]:
    """Process > Math > Log: natural log; non-positive pixels give NaN."""
    arr = as_float(image)
    with np.errstate(divide="ignore", invalid="ignore"):
        out = np.where(arr > 0, np.log(np.where(arr > 0, arr, 1)), np.nan)
    return out.astype(np.float32)


def exp(image: NDArray) -> NDArray[np.float32]:
    """Process > Math > Exp."""
    with np.errstate(over="ignore"):
        return np.exp(as_float(image)).astype(np.float32)


def square(image: NDArray) -> NDArray[np.float32]:
    """Process > Math > Square."""
    arr = as_float(image)
    with np.errstate(over="ignore"):
        return (arr * arr).astype(np.float32)


def square_root(image: NDArray) -> NDArray[np.float32]:
    """Process > Math > Square Root; negative pixels give 0."""
    arr = as_float(image)
    out = np.sqrt(np.where(arr > 0, arr, 0)).astype(np.float32)
    out[np.isnan(arr)] = np.nan
    return out


def reciprocal(image: NDArray) -> NDArray[np.float32]:
    """Process > Math > Reciprocal: ``1 / pixel`` (zero gives infinity)."""
    with np.errstate(divide="ignore"):
        return (np.float32(1.0) / as_float(image)).astype(np.float32)


def nan_background(
    image: NDArray, *, lower: float = 0.0, upper: float = 65535.0
) -> NDArray[np.float32]:
    """Process > Math > NaN Background: pixels outside the threshold range
    ``[lower, upper]`` become NaN."""
    if upper < lower:
        raise ValueError(f"upper ({upper}) must be >= lower ({lower})")
    arr = as_float(image)
    with np.errstate(invalid="ignore"):
        outside = (arr < lower) | (arr > upper)
    arr[outside] = np.nan
    return arr


def absolute(image: NDArray) -> NDArray[np.float32]:
    """Process > Math > Abs."""
    return np.abs(as_float(image)).astype(np.float32)
