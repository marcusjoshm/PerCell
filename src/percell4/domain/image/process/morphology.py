"""Process > Morphology > Gray Morphology: grey-scale erode, dilate, open, close."""

from __future__ import annotations

import numpy as np
from numpy.typing import NDArray
from scipy import ndimage as ndi

from percell4.domain.image.process._util import as_float

ELEMENTS: tuple[str, ...] = ("circle", "square", "cross")
GRAY_OPERATORS: tuple[str, ...] = ("erode", "dilate", "open", "close")


def structuring_element(element: str, radius: float) -> NDArray[np.bool_]:
    """A flat structuring element of ``radius`` pixels: a disk, a
    ``(2r+1)``-square, or a plus sign with arms ``r`` long."""
    k = int(np.floor(radius))
    yy, xx = np.mgrid[-k : k + 1, -k : k + 1]
    if element == "circle":
        return (xx * xx + yy * yy) <= radius * radius
    if element == "square":
        return np.ones(yy.shape, dtype=bool)
    if element == "cross":
        return (xx == 0) | (yy == 0)
    raise ValueError(f"element must be one of {ELEMENTS}, got {element!r}")


def gray_morphology(
    image: NDArray,
    *,
    radius: float = 2.0,
    element: str = "circle",
    operator: str = "erode",
) -> NDArray[np.float32]:
    """Grey-scale ``operator`` with a flat ``element`` of ``radius`` pixels."""
    fp = structuring_element(element, radius)
    arr = as_float(image)
    fn = {
        "erode": ndi.grey_erosion,
        "dilate": ndi.grey_dilation,
        "open": ndi.grey_opening,
        "close": ndi.grey_closing,
    }.get(operator)
    if fn is None:
        raise ValueError(f"operator must be one of {GRAY_OPERATORS}, got {operator!r}")
    return fn(arr, footprint=fp, mode="nearest").astype(np.float32)
