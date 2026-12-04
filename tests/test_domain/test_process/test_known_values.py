"""One known-value check per Process operation.

``CASES`` maps every registry key to a check; the coverage test fails when an
operation is added to the registry without one.
"""

from __future__ import annotations

import math

import numpy as np
import pytest
from scipy import ndimage as ndi

from percell4.domain.image.process import REGISTRY


def run(key, image, operand=None, **params):
    return REGISTRY[key].apply(np.asarray(image, dtype=np.float32), params, operand)


def impulse(shape=(7, 7), value=1.0):
    a = np.zeros(shape, np.float32)
    a[tuple(s // 2 for s in shape)] = value
    return a


def square_mask(n=9, side=5, offset=2):
    a = np.zeros((n, n), np.float32)
    a[offset : offset + side, offset : offset + side] = 255
    return a


def disk(shape, centre, radius):
    yy, xx = np.mgrid[: shape[0], : shape[1]]
    return ((yy - centre[0]) ** 2 + (xx - centre[1]) ** 2) <= radius**2


# ── Process (top level) ───────────────────────────────────────


def check_smooth():
    out = run("smooth", impulse((5, 5), 9.0))
    assert out[2, 2] == pytest.approx(1.0)
    assert out[1, 1] == pytest.approx(1.0)
    assert out[0, 0] == 0


def check_sharpen():
    out = run("sharpen", impulse((5, 5), 4.0))
    assert out[2, 2] == pytest.approx(12.0)
    assert out[1, 2] == pytest.approx(-1.0)
    np.testing.assert_allclose(run("sharpen", np.full((4, 4), 7.0)), 7.0, rtol=1e-6)


def check_find_edges():
    img = np.zeros((5, 6), np.float32)
    img[:, 3:] = 10
    out = run("find_edges", img)
    assert out[2, 2] == pytest.approx(40.0)
    assert out[2, 0] == 0


def check_find_maxima():
    shape = (21, 41)
    yy, xx = np.mgrid[: shape[0], : shape[1]]
    img = 100 * np.exp(-((yy - 10) ** 2 + (xx - 10) ** 2) / 8.0)
    img += 50 * np.exp(-((yy - 10) ** 2 + (xx - 30) ** 2) / 8.0)
    out = run("find_maxima", img, prominence=10)
    assert set(zip(*np.nonzero(out), strict=True)) == {(10, 10), (10, 30)}
    out = run("find_maxima", img, prominence=60)
    assert set(zip(*np.nonzero(out), strict=True)) == {(10, 10)}


def check_enhance_contrast():
    ramp = np.arange(100, dtype=np.float32).reshape(10, 10)
    out = run("enhance_contrast", ramp, saturated=0.0)
    np.testing.assert_allclose(out, ramp / 99.0, atol=1e-6)
    eq = run("enhance_contrast", ramp, equalize=True)
    assert eq.min() == pytest.approx(0, abs=1) and eq.max() == pytest.approx(99)
    assert np.all(np.diff(eq.ravel()) >= 0)


def check_subtract_background():
    flat = np.full((41, 41), 100.0, np.float32)
    np.testing.assert_allclose(run("subtract_background", flat, radius=5), 0, atol=1e-4)
    spot = flat.copy()
    spot[19:22, 19:22] += 50
    out = run("subtract_background", spot, radius=5)
    assert abs(out[0, 0]) < 1e-3
    assert out[20, 20] > 30


def check_enhance_local_contrast():
    flat = np.full((32, 32), 5.0, np.float32)
    np.testing.assert_array_equal(run("enhance_local_contrast", flat), flat)
    rng = np.random.default_rng(0)
    img = (rng.random((64, 64)) * 100).astype(np.float32)
    out = run("enhance_local_contrast", img, blocksize=31)
    assert out.min() >= img.min() - 1e-3 and out.max() <= img.max() + 1e-3


def check_image_calculator():
    a = np.array([[1.0, 2.0, 6.0]])
    b = np.array([[3.0, 0.0, 2.0]], np.float32)
    np.testing.assert_allclose(run("image_calculator", a, b, operation="difference"), [[2, 2, 4]])
    np.testing.assert_allclose(run("image_calculator", a, b, operation="average"), [[2, 1, 4]])
    np.testing.assert_allclose(
        run("image_calculator", a, b, operation="transparent_zero"), [[3, 2, 2]]
    )
    np.testing.assert_allclose(run("image_calculator", a, b, operation="copy"), b)
    assert np.isinf(run("image_calculator", a, b, operation="divide")[0, 1])


# ── Noise ─────────────────────────────────────────────────────


def check_add_noise():
    out = run("add_noise", np.zeros((300, 300)), seed=1)
    assert out.std() == pytest.approx(25.0, rel=0.03)
    assert abs(out.mean()) < 0.5
    np.testing.assert_array_equal(out, run("add_noise", np.zeros((300, 300)), seed=1))


def check_add_specified_noise():
    out = run("add_specified_noise", np.zeros((300, 300)), standard_deviation=5.0)
    assert out.std() == pytest.approx(5.0, rel=0.03)
    img = np.full((4, 4), 3.0)
    np.testing.assert_array_equal(run("add_specified_noise", img, standard_deviation=0), img)


def check_salt_and_pepper():
    img = np.arange(1, 10001, dtype=np.float32).reshape(100, 100)
    out = run("salt_and_pepper", img, percent=10)
    changed = out != img
    assert 998 <= changed.sum() <= 1000
    assert set(np.unique(out[changed])) <= {1.0, 10000.0}


def check_despeckle():
    np.testing.assert_array_equal(run("despeckle", impulse((7, 7), 100)), 0)


def check_remove_outliers():
    img = np.full((9, 9), 10.0, np.float32)
    img[4, 4] = 100
    assert run("remove_outliers", img, threshold=50)[4, 4] == 10
    assert run("remove_outliers", img, threshold=200)[4, 4] == 100
    assert run("remove_outliers", img, threshold=50, which="dark")[4, 4] == 100


def check_remove_nans():
    img = np.full((5, 5), 7.0, np.float32)
    img[2, 2] = np.nan
    out = run("remove_nans", img)
    assert out[2, 2] == 7.0 and not np.isnan(out).any()


def check_rof_denoise():
    flat = np.full((16, 16), 50.0)
    np.testing.assert_allclose(run("rof_denoise", flat), 50.0, atol=1e-4)
    rng = np.random.default_rng(3)
    noisy = 100 + rng.normal(0, 20, (64, 64))
    assert run("rof_denoise", noisy, theta=25).std() < 0.5 * noisy.std()


# ── Filters ───────────────────────────────────────────────────


def check_convolve():
    rng = np.random.default_rng(1)
    img = rng.random((8, 8)).astype(np.float32)
    ident = ((0, 0, 0), (0, 1, 0), (0, 0, 0))
    np.testing.assert_allclose(run("convolve", img, kernel=ident), img, rtol=1e-6)
    # FIJI's default kernel sums to zero, so a flat image goes to zero.
    np.testing.assert_allclose(run("convolve", np.full((9, 9), 5.0)), 0, atol=1e-4)


def check_gaussian_blur():
    rng = np.random.default_rng(2)
    img = rng.random((16, 16)).astype(np.float32)
    expected = ndi.gaussian_filter(img, 1.5, mode="nearest")
    np.testing.assert_allclose(run("gaussian_blur", img, sigma=1.5), expected, rtol=1e-5)


def check_median():
    np.testing.assert_array_equal(run("median", impulse((9, 9), 50), radius=2), 0)


def check_mean():
    out = run("mean", impulse((7, 7), 9.0), radius=1)
    assert out[3, 3] == pytest.approx(1.0)
    img = np.full((7, 7), 4.0, np.float32)
    img[3, 3] = np.nan
    out = run("mean", img, radius=1)
    assert out[3, 3] == pytest.approx(4.0) and not np.isnan(out).any()


def check_minimum():
    img = np.full((7, 7), 10.0, np.float32)
    img[3, 3] = 0
    out = run("minimum", img, radius=1)
    assert (out == 0).sum() == 9


def check_maximum():
    out = run("maximum", impulse((7, 7)), radius=1)
    assert out.sum() == 9


def check_unsharp_mask():
    np.testing.assert_allclose(run("unsharp_mask", np.full((8, 8), 12.0)), 12.0, rtol=1e-5)
    out = run("unsharp_mask", impulse((9, 9), 10.0), sigma=1.0, weight=0.6)
    assert out[4, 4] > 10.0


def check_variance():
    np.testing.assert_allclose(run("variance", np.full((6, 6), 3.0)), 0, atol=1e-5)
    board = (np.indices((7, 7)).sum(axis=0) % 2 * 2).astype(np.float32)
    assert board[3, 3] == 0
    assert run("variance", board, radius=1)[3, 3] == pytest.approx(80 / 81, rel=1e-5)


def check_top_hat():
    img = np.full((11, 11), 10.0, np.float32)
    img[5, 5] = 20
    out = run("top_hat", img, radius=2)
    assert out[5, 5] == pytest.approx(10.0)
    assert out[0, 0] == 0


def check_gaussian_blur_3d():
    img = impulse((15, 15, 15))
    out = run("gaussian_blur_3d", img, sigma_x=1, sigma_y=1, sigma_z=1)
    np.testing.assert_allclose(out, ndi.gaussian_filter(img, 1.0, mode="nearest"), atol=1e-7)
    assert out.sum() == pytest.approx(1.0, rel=1e-4)


def check_median_3d():
    np.testing.assert_array_equal(run("median_3d", impulse((7, 7, 7), 9)), 0)


def check_mean_3d():
    out = run("mean_3d", impulse((5, 5, 5), 7.0), x_radius=1, y_radius=1, z_radius=1)
    assert out[2, 2, 2] == pytest.approx(1.0)


def check_minimum_3d():
    img = np.full((5, 5, 5), 10.0, np.float32)
    img[2, 2, 2] = 0
    out = run("minimum_3d", img, x_radius=1, y_radius=1, z_radius=1)
    assert (out == 0).sum() == 7


def check_maximum_3d():
    out = run("maximum_3d", impulse((5, 5, 5)), x_radius=1, y_radius=1, z_radius=1)
    assert out.sum() == 7


def check_variance_3d():
    np.testing.assert_allclose(run("variance_3d", np.full((4, 6, 6), 2.0)), 0, atol=1e-5)


def check_kuwahara():
    step = np.zeros((10, 10), np.float32)
    step[:, 5:] = 10
    np.testing.assert_allclose(run("kuwahara", step, size=5), step)


# ── Binary ────────────────────────────────────────────────────


def check_make_binary():
    img = np.full((6, 6), 10.0, np.float32)
    img[1:3, 1:4] = 100
    out = run("make_binary", img)
    np.testing.assert_array_equal(out, np.where(img == 100, 255, 0))
    inverted = run("make_binary", img, dark_background=False)
    np.testing.assert_array_equal(inverted, np.where(img == 100, 0, 255))


def check_convert_to_mask():
    img = np.full((6, 6), 10.0, np.float32)
    img[2:4, 2:4] = 200
    np.testing.assert_array_equal(run("convert_to_mask", img, method="otsu"),
                                  np.where(img == 200, 255, 0))


def check_erode():
    out = run("erode", square_mask())
    np.testing.assert_array_equal(out, square_mask(side=3, offset=3))


def check_dilate():
    out = run("dilate", impulse((7, 7), 255))
    assert (out == 255).sum() == 9


def check_open():
    img = square_mask(n=11)
    img[9, 9] = 255
    out = run("open", img)
    np.testing.assert_array_equal(out, square_mask(n=11))


def check_close():
    img = square_mask(n=11, offset=3)
    img[5, 5] = 0
    out = run("close", img)
    np.testing.assert_array_equal(out, square_mask(n=11, offset=3))


def check_binary_median():
    img = square_mask(n=11)
    img[9, 9] = 255
    out = run("binary_median", img)
    assert out[9, 9] == 0 and out[4, 4] == 255


def check_outline():
    out = run("outline", square_mask())
    assert (out == 255).sum() == 16
    assert out[4, 4] == 0


def check_fill_holes():
    ring = square_mask()
    ring[3:6, 3:6] = 0
    np.testing.assert_array_equal(run("fill_holes", ring), square_mask())


def check_skeletonize():
    bar = np.zeros((7, 15), np.float32)
    bar[2:5, 2:13] = 255
    out = run("skeletonize", bar)
    # One pixel thick along the middle row (ends may spur toward the corners).
    np.testing.assert_array_equal(out[:, 4:11], np.where(np.arange(7)[:, None] == 3, 255, 0)
                                  * np.ones((1, 7)))


def check_distance_map():
    out = run("distance_map", square_mask())
    assert out[4, 4] == pytest.approx(3.0)
    assert out[2, 2] == pytest.approx(1.0)
    assert out[0, 0] == 0


def check_ultimate_points():
    img = np.zeros((9, 17), np.float32)
    img[2:7, 2:7] = 255
    img[2:7, 10:15] = 255
    out = run("ultimate_points", img)
    assert set(zip(*np.nonzero(out), strict=True)) == {(4, 4), (4, 12)}
    assert out[4, 4] == pytest.approx(3.0)


def check_watershed():
    shape = (30, 50)
    img = (disk(shape, (15, 15), 9) | disk(shape, (15, 32), 9)).astype(np.float32) * 255
    assert ndi.label(img > 0)[1] == 1
    out = run("watershed", img)
    assert ndi.label(out > 0)[1] == 2


def check_voronoi():
    img = np.zeros((21, 31), np.float32)
    img[10, 5] = img[10, 25] = 255
    out = run("voronoi", img)
    cols = np.nonzero(out)[1]
    assert cols.size and set(cols) <= {14, 15, 16}


# ── Math ──────────────────────────────────────────────────────


def check_add():
    np.testing.assert_array_equal(run("add", [[1.0, -2.0]], value=3), [[4, 1]])


def check_subtract():
    np.testing.assert_array_equal(run("subtract", [[1.0, 5.0]], value=3), [[-2, 2]])


def check_multiply():
    np.testing.assert_array_equal(run("multiply", [[2.0, -1.5]], value=2), [[4, -3]])


def check_divide():
    np.testing.assert_array_equal(run("divide", [[3.0, 1.0]], value=2), [[1.5, 0.5]])
    assert np.isinf(run("divide", [[1.0]], value=0)[0, 0])


def check_and():
    np.testing.assert_array_equal(run("and", [[7.0, 12.9]], value=5), [[5, 4]])


def check_or():
    np.testing.assert_array_equal(run("or", [[1.0, 2.0]], value=4), [[5, 6]])


def check_xor():
    np.testing.assert_array_equal(run("xor", [[7.0]], value=2), [[5]])


def check_min():
    np.testing.assert_array_equal(run("min", [[-1.0, 5.0]], value=0), [[0, 5]])


def check_max():
    np.testing.assert_array_equal(run("max", [[-1.0, 5.0]], value=3), [[-1, 3]])


def check_gamma():
    np.testing.assert_allclose(run("gamma", [[4.0, -1.0, 0.0]], value=0.5), [[2, 0, 0]])


def check_set():
    np.testing.assert_array_equal(run("set", np.zeros((2, 3)), value=25), np.full((2, 3), 25))


def check_log():
    out = run("log", [[math.e, 0.0, -1.0]])
    assert out[0, 0] == pytest.approx(1.0)
    assert np.isnan(out[0, 1]) and np.isnan(out[0, 2])


def check_exp():
    np.testing.assert_allclose(run("exp", [[0.0, 1.0]]), [[1, math.e]], rtol=1e-6)


def check_square():
    np.testing.assert_array_equal(run("square", [[-3.0, 2.0]]), [[9, 4]])


def check_square_root():
    np.testing.assert_array_equal(run("square_root", [[9.0, -4.0]]), [[3, 0]])


def check_reciprocal():
    out = run("reciprocal", [[4.0, 0.0]])
    assert out[0, 0] == 0.25 and np.isinf(out[0, 1])


def check_nan_background():
    out = run("nan_background", [[1.0, 5.0, 10.0]], lower=2, upper=8)
    assert np.isnan(out[0, 0]) and out[0, 1] == 5 and np.isnan(out[0, 2])


def check_abs():
    np.testing.assert_array_equal(run("abs", [[-2.5, 3.0]]), [[2.5, 3]])


# ── FFT ───────────────────────────────────────────────────────


def check_fft():
    rng = np.random.default_rng(4)
    img = (rng.random((16, 16)) + 10).astype(np.float32)
    out = run("fft", img)
    assert np.unravel_index(np.argmax(out), out.shape) == (8, 8)  # DC at the centre
    assert out.max() == pytest.approx(253.0) and out.min() == pytest.approx(1.0)


def check_inverse_fft():
    rng = np.random.default_rng(5)
    img = (rng.random((16, 20)) * 100).astype(np.float32)
    spectrum = run("fft", img)
    np.testing.assert_allclose(run("inverse_fft", img, spectrum), img, atol=1e-3)
    only_dc = np.zeros_like(spectrum)
    only_dc[8, 10] = 255  # keep only the zero frequency
    np.testing.assert_allclose(run("inverse_fft", img, only_dc), img.mean(), rtol=1e-4)


def check_bandpass_filter():
    flat = np.full((32, 32), 40.0, np.float32)
    np.testing.assert_allclose(run("bandpass_filter", flat), 40.0, rtol=1e-5)
    board = flat + 10 * (np.indices((32, 32)).sum(axis=0) % 2)
    out = run("bandpass_filter", board, autoscale=False)
    assert out[4:-4, 4:-4].std() < 0.05 * board.std()


def check_swap_quadrants():
    img = np.arange(16, dtype=np.float32).reshape(4, 4)
    out = run("swap_quadrants", img)
    assert out[0, 0] == img[2, 2] and out[2, 2] == img[0, 0]
    np.testing.assert_array_equal(run("swap_quadrants", out), img)


def check_custom_filter():
    rng = np.random.default_rng(6)
    img = (rng.random((12, 12)) * 50).astype(np.float32)
    ones = np.full_like(img, 255)
    np.testing.assert_allclose(run("custom_filter", img, ones), img, atol=1e-3)
    dc = np.zeros_like(img)
    dc[6, 6] = 255
    np.testing.assert_allclose(run("custom_filter", img, dc), img.mean(), rtol=1e-4)


# ── Gray Morphology ───────────────────────────────────────────


def check_gray_morphology():
    dot = impulse((7, 7))
    assert run("gray_morphology", dot, operator="dilate", element="square", radius=1).sum() == 9
    assert run("gray_morphology", dot, operator="dilate", element="cross", radius=1).sum() == 5
    flat = np.full((7, 7), 3.0)
    flat[3, 3] = 0
    eroded = run("gray_morphology", flat, operator="erode", element="circle", radius=1)
    assert (eroded == 0).sum() == 5


CASES = {
    name.removeprefix("check_"): fn
    for name, fn in dict(globals()).items()
    if name.startswith("check_") and callable(fn)
}


def test_every_operation_has_a_known_value_check():
    assert sorted(set(REGISTRY) - set(CASES)) == []
    assert sorted(set(CASES) - set(REGISTRY)) == []


@pytest.mark.parametrize("key", list(REGISTRY))
def test_known_value(key):
    CASES[key]()
