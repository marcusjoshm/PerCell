"""Process > Binary: thresholding to a mask and binary morphology.

Inputs are binary images: every pixel above zero is foreground (NaN is
background). Mask results are uint8 0/255, as FIJI's 8-bit masks; Distance
Map and Ultimate Points return float32 distances.

Pixels outside the image count as background, as FIJI does with
"Pad edges when eroding" off, so erosion eats in from the image border.
"""

from __future__ import annotations

import numpy as np
from numpy.typing import NDArray
from scipy import ndimage as ndi
from skimage import filters, morphology, segmentation

from percell4.domain.image.process._util import (
    as_bool_mask,
    as_float,
    reduce_to_points,
    to_mask_u8,
)

#: Threshold methods offered by Make Binary / Convert to Mask. ``default`` is
#: IsoData, the method FIJI's "Default" is a variant of.
THRESHOLD_METHODS: tuple[str, ...] = (
    "default", "isodata", "li", "mean", "minimum", "otsu", "triangle", "yen",
)

_EIGHT = np.ones((3, 3), dtype=bool)
_NEIGHBOURS = np.array([[1, 1, 1], [1, 0, 1], [1, 1, 1]], dtype=np.int32)


def threshold_value(values: NDArray, method: str) -> float:
    """The threshold ``method`` picks for the finite ``values``."""
    values = values[np.isfinite(values)]
    if values.size == 0 or values.min() == values.max():
        return float(values.min()) if values.size else 0.0
    if method in ("default", "isodata"):
        return float(filters.threshold_isodata(values))
    fn = {
        "li": filters.threshold_li,
        "mean": filters.threshold_mean,
        "minimum": filters.threshold_minimum,
        "otsu": filters.threshold_otsu,
        "triangle": filters.threshold_triangle,
        "yen": filters.threshold_yen,
    }[method]
    return float(fn(values))


def make_binary(
    image: NDArray, *, method: str = "default", dark_background: bool = True
) -> NDArray[np.uint8]:
    """Process > Binary > Make Binary: threshold to a 0/255 mask.

    With ``dark_background`` the objects are the pixels above the threshold,
    otherwise the pixels at or below it. NaN pixels are background.
    """
    arr = as_float(image)
    t = threshold_value(arr, method)
    finite = np.isfinite(arr)
    with np.errstate(invalid="ignore"):
        fg = arr > t if dark_background else arr <= t
    return to_mask_u8(fg & finite)


def convert_to_mask(
    image: NDArray, *, method: str = "default", dark_background: bool = True
) -> NDArray[np.uint8]:
    """Process > Binary > Convert to Mask. Pixel for pixel the same as
    Make Binary; FIJI differs only in the lookup table it attaches."""
    return make_binary(image, method=method, dark_background=dark_background)


def _erode_once(fg: NDArray[np.bool_], count: int) -> NDArray[np.bool_]:
    background = ndi.correlate((~fg).astype(np.int32), _NEIGHBOURS, mode="constant", cval=1)
    return fg & (background < count)


def _dilate_once(fg: NDArray[np.bool_], count: int) -> NDArray[np.bool_]:
    foreground = ndi.correlate(fg.astype(np.int32), _NEIGHBOURS, mode="constant", cval=0)
    return fg | (foreground >= count)


def _erode(fg: NDArray[np.bool_], iterations: int, count: int) -> NDArray[np.bool_]:
    for _ in range(iterations):
        fg = _erode_once(fg, count)
    return fg


def _dilate(fg: NDArray[np.bool_], iterations: int, count: int) -> NDArray[np.bool_]:
    for _ in range(iterations):
        fg = _dilate_once(fg, count)
    return fg


def erode(image: NDArray, *, iterations: int = 1, count: int = 1) -> NDArray[np.uint8]:
    """Process > Binary > Erode: a foreground pixel with at least ``count``
    background neighbours (of 8) becomes background, ``iterations`` times."""
    return to_mask_u8(_erode(as_bool_mask(image), iterations, count))


def dilate(image: NDArray, *, iterations: int = 1, count: int = 1) -> NDArray[np.uint8]:
    """Process > Binary > Dilate: a background pixel with at least ``count``
    foreground neighbours becomes foreground, ``iterations`` times."""
    return to_mask_u8(_dilate(as_bool_mask(image), iterations, count))


def binary_open(image: NDArray, *, iterations: int = 1, count: int = 1) -> NDArray[np.uint8]:
    """Process > Binary > Open: erode, then dilate."""
    fg = _erode(as_bool_mask(image), iterations, count)
    return to_mask_u8(_dilate(fg, iterations, count))


def binary_close(image: NDArray, *, iterations: int = 1, count: int = 1) -> NDArray[np.uint8]:
    """Process > Binary > Close-: dilate, then erode."""
    fg = _dilate(as_bool_mask(image), iterations, count)
    return to_mask_u8(_erode(fg, iterations, count))


def binary_median(image: NDArray) -> NDArray[np.uint8]:
    """Process > Binary > Median: 3x3 majority (at least 5 of 9 pixels set)."""
    fg = as_bool_mask(image).astype(np.int32)
    total = ndi.correlate(fg, np.ones((3, 3), dtype=np.int32), mode="constant", cval=0)
    return to_mask_u8(total >= 5)


def outline(image: NDArray) -> NDArray[np.uint8]:
    """Process > Binary > Outline: the one-pixel-wide boundary of each object
    (foreground pixels with a background 4-neighbour)."""
    fg = as_bool_mask(image)
    cross = ndi.generate_binary_structure(2, 1)
    inner = ndi.binary_erosion(fg, structure=cross, border_value=0)
    return to_mask_u8(fg & ~inner)


def fill_holes(image: NDArray) -> NDArray[np.uint8]:
    """Process > Binary > Fill Holes: background regions not connected to the
    image border become foreground."""
    return to_mask_u8(ndi.binary_fill_holes(as_bool_mask(image)))


def skeletonize(image: NDArray) -> NDArray[np.uint8]:
    """Process > Binary > Skeletonize: thin each object to a one-pixel line."""
    return to_mask_u8(morphology.skeletonize(as_bool_mask(image)))


def _edm(fg: NDArray[np.bool_]) -> NDArray[np.float64]:
    """Euclidean distance of each foreground pixel to the nearest background
    pixel, outside the image counting as background."""
    padded = np.pad(fg, 1, mode="constant", constant_values=False)
    return ndi.distance_transform_edt(padded)[1:-1, 1:-1]


def distance_map(image: NDArray) -> NDArray[np.float32]:
    """Process > Binary > Distance Map (32-bit output)."""
    return _edm(as_bool_mask(image)).astype(np.float32)


def _ultimate_points(fg: NDArray[np.bool_], edm: NDArray) -> NDArray[np.bool_]:
    if not fg.any():
        return np.zeros(fg.shape, dtype=bool)
    peaks = morphology.h_maxima(edm, 0.5).astype(bool) & fg
    return reduce_to_points(peaks)


def ultimate_points(image: NDArray) -> NDArray[np.float32]:
    """Process > Binary > Ultimate Points: the ultimate eroded points (maxima
    of the distance map), each holding its distance value; zero elsewhere."""
    fg = as_bool_mask(image)
    edm = _edm(fg)
    points = _ultimate_points(fg, edm)
    return np.where(points, edm, 0.0).astype(np.float32)


def watershed(image: NDArray) -> NDArray[np.uint8]:
    """Process > Binary > Watershed: split touching objects along one-pixel
    lines, seeded at the distance-map maxima."""
    fg = as_bool_mask(image)
    if not fg.any():
        return to_mask_u8(fg)
    edm = _edm(fg)
    markers, _ = ndi.label(morphology.h_maxima(edm, 0.5).astype(bool) & fg, structure=_EIGHT)
    labels = segmentation.watershed(-edm, markers, mask=fg, watershed_line=True)
    return to_mask_u8(labels > 0)


def voronoi(image: NDArray) -> NDArray[np.uint8]:
    """Process > Binary > Voronoi: lines of equal distance between neighbouring
    objects (the zones of influence), drawn on the background."""
    fg = as_bool_mask(image)
    markers, n = ndi.label(fg, structure=_EIGHT)
    if n < 2:
        return np.zeros(fg.shape, dtype=np.uint8)
    distance = ndi.distance_transform_edt(~fg)
    labels = segmentation.watershed(distance, markers, watershed_line=True)
    return to_mask_u8((labels == 0) & ~fg)
