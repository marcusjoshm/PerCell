"""The Process registry: coverage of the card's operation list, the parameter
schema, and the contract every operation keeps (shape, dtype, no mutation)."""

from __future__ import annotations

import numpy as np
import pytest

from percell4.domain.image.process import (
    GROUPS,
    REGISTRY,
    Operation,
    Param,
    operations_in_group,
)
from percell4.domain.image.process.registry import build_registry

# Every operation the task card lists, mapped to its registry key. Image
# Calculator and Gray Morphology are one dialog each in FIJI, with the
# arithmetic operation / morphological operator as a parameter.
CARD_OPERATIONS: dict[str, str] = {
    # Top level
    "Smooth": "smooth",
    "Sharpen": "sharpen",
    "Find Edges": "find_edges",
    "Find Maxima": "find_maxima",
    "Enhance Contrast": "enhance_contrast",
    "Subtract Background": "subtract_background",
    "Enhance Local Contrast (CLAHE)": "enhance_local_contrast",
    # Noise
    "Add Noise": "add_noise",
    "Add Specified Noise": "add_specified_noise",
    "Salt and Pepper": "salt_and_pepper",
    "Despeckle": "despeckle",
    "Remove Outliers": "remove_outliers",
    "Remove NaNs": "remove_nans",
    "ROF Denoise": "rof_denoise",
    # Filters
    "Convolve": "convolve",
    "Gaussian Blur": "gaussian_blur",
    "Median": "median",
    "Mean": "mean",
    "Minimum": "minimum",
    "Maximum": "maximum",
    "Unsharp Mask": "unsharp_mask",
    "Variance": "variance",
    "Top Hat": "top_hat",
    "Gaussian Blur 3D": "gaussian_blur_3d",
    "Median 3D": "median_3d",
    "Mean 3D": "mean_3d",
    "Minimum 3D": "minimum_3d",
    "Maximum 3D": "maximum_3d",
    "Variance 3D": "variance_3d",
    "Kuwahara": "kuwahara",
    # Binary
    "Make Binary": "make_binary",
    "Convert to Mask": "convert_to_mask",
    "Erode": "erode",
    "Dilate": "dilate",
    "Open": "open",
    "Close": "close",
    "Binary Median": "binary_median",
    "Outline": "outline",
    "Fill Holes": "fill_holes",
    "Skeletonize": "skeletonize",
    "Distance Map": "distance_map",
    "Ultimate Points": "ultimate_points",
    "Watershed": "watershed",
    "Voronoi": "voronoi",
    # Math
    "Add": "add",
    "Subtract": "subtract",
    "Multiply": "multiply",
    "Divide": "divide",
    "AND": "and",
    "OR": "or",
    "XOR": "xor",
    "Min": "min",
    "Max": "max",
    "Gamma": "gamma",
    "Set": "set",
    "Log": "log",
    "Exp": "exp",
    "Square": "square",
    "Square Root": "square_root",
    "Reciprocal": "reciprocal",
    "NaN Background": "nan_background",
    "Abs": "abs",
    # Image Calculator
    "Image Calculator": "image_calculator",
    # FFT
    "FFT": "fft",
    "Inverse FFT": "inverse_fft",
    "Bandpass Filter": "bandpass_filter",
    "Swap Quadrants": "swap_quadrants",
    "Custom Filter": "custom_filter",
    # Gray Morphology
    "Gray Morphology": "gray_morphology",
}

LEFT_OUT = ("Shadows", "Batch", "Repeat Command", "Calculator Plus", "FFT Options",
            "Frangi", "Linear Kuwahara", "Show Circular Masks")


def test_registry_covers_every_card_operation():
    assert set(CARD_OPERATIONS.values()) == set(REGISTRY)
    assert len(REGISTRY) == len(CARD_OPERATIONS) == 69


def test_left_out_operations_are_absent():
    labels = {op.menu_label for op in REGISTRY.values()}
    assert not labels & set(LEFT_OUT)


def test_image_calculator_offers_the_extra_operations():
    choices = REGISTRY["image_calculator"].param("operation").choices
    for extra in ("difference", "average", "copy", "transparent_zero"):
        assert extra in choices
    assert REGISTRY["image_calculator"].param("float_result").kind == "bool"


def test_gray_morphology_offers_each_element_and_operator():
    op = REGISTRY["gray_morphology"]
    assert op.param("element").choices == ("circle", "square", "cross")
    assert op.param("operator").choices == ("erode", "dilate", "open", "close")


def test_every_operation_is_grouped_and_described_for_the_panel():
    for op in REGISTRY.values():
        assert op.group in GROUPS
        assert op.display_name
        assert op.dims in ("2d", "3d")
        assert op.input_kind in ("image", "mask")
        assert op.output_kind in ("image", "mask")
    assert sum(len(operations_in_group(g)) for g in GROUPS) == len(REGISTRY)


def test_three_d_operations_are_flagged():
    three_d = {k for k, op in REGISTRY.items() if op.dims == "3d"}
    assert three_d == {"gaussian_blur_3d", "median_3d", "mean_3d", "minimum_3d",
                       "maximum_3d", "variance_3d"}


def test_second_image_operations_are_flagged():
    two = {k for k, op in REGISTRY.items() if op.needs_second_image}
    assert two == {"image_calculator", "inverse_fft", "custom_filter"}


def test_every_param_default_is_in_range_and_typed():
    for op in REGISTRY.values():
        for p in op.params:
            assert p.coerce(p.default) == p.default
            if p.kind in ("int", "float"):
                assert p.minimum is None or p.default >= p.minimum
                assert p.maximum is None or p.default <= p.maximum
            if p.kind == "choice":
                assert p.default in p.choices


def test_resolve_params_fills_defaults_and_validates():
    op = REGISTRY["gaussian_blur"]
    assert op.resolve_params() == {"sigma": 2.0}
    assert op.resolve_params({"sigma": "3"}) == {"sigma": 3.0}
    with pytest.raises(ValueError, match="unknown parameter"):
        op.resolve_params({"radius": 1})
    with pytest.raises(ValueError, match=">= 0"):
        op.resolve_params({"sigma": -1})
    with pytest.raises(ValueError, match="must be a number"):
        op.resolve_params({"sigma": True})


def test_param_coercion_of_each_kind():
    assert Param("n", "int", 1).coerce("4") == 4
    with pytest.raises(ValueError, match="whole number"):
        Param("n", "int", 1).coerce(1.5)
    assert Param("b", "bool", False).coerce("yes") is True
    with pytest.raises(ValueError):
        Param("b", "bool", False).coerce("maybe")
    with pytest.raises(ValueError, match="one of"):
        Param("c", "choice", "a", choices=("a", "b")).coerce("z")
    kernel = Param("k", "kernel", ((1.0,),))
    assert kernel.coerce("0 1 0\n1 2 1\n0 1 0") == ((0, 1, 0), (1, 2, 1), (0, 1, 0))
    with pytest.raises(ValueError, match="odd"):
        kernel.coerce([[1, 2], [3, 4]])


def test_bad_default_fails_at_definition():
    with pytest.raises(ValueError):
        Param("x", "float", 5.0, maximum=1.0)


def test_duplicate_keys_are_refused():
    op = REGISTRY["smooth"]
    with pytest.raises(ValueError, match="duplicate"):
        build_registry([op, op])


def test_operation_refuses_unknown_group():
    with pytest.raises(ValueError, match="group"):
        Operation("x", "X", "Nowhere", lambda a: a)


# ── The contract every operation keeps ─────────────────────────


def _inputs(op: Operation):
    rng = np.random.default_rng(7)
    shape = (5, 24, 28) if op.dims == "3d" else (24, 28)
    image = (rng.random(shape) * 200 + 1).astype(np.float32)
    if op.input_kind == "mask":
        image = np.where(image > 100, 255, 0).astype(np.float32)
    operand = (rng.random(shape) * 200 + 1).astype(np.float32) if op.needs_second_image else None
    return image, operand


@pytest.mark.parametrize("key", list(REGISTRY))
def test_shape_dtype_and_no_mutation(key):
    op = REGISTRY[key]
    image, operand = _inputs(op)
    image_before = image.copy()
    operand_before = None if operand is None else operand.copy()

    out = op.apply(image, None, operand)

    assert out.shape == image.shape
    assert out.dtype == (np.uint8 if op.output_kind == "mask" else np.float32)
    assert out is not image
    np.testing.assert_array_equal(image, image_before)
    if operand is not None:
        np.testing.assert_array_equal(operand, operand_before)
    if op.output_kind == "mask":
        assert set(np.unique(out)) <= {0, 255}


@pytest.mark.parametrize("key", [k for k, op in REGISTRY.items() if op.nan_safe])
def test_nan_safe_operations_do_not_spread_nan(key):
    op = REGISTRY[key]
    image, operand = _inputs(op)
    centre = tuple(s // 2 for s in image.shape)
    image[centre] = np.nan
    if operand is not None:
        operand[centre] = np.nan
    out = op.apply(image, None, operand)
    assert np.count_nonzero(np.isnan(out)) <= 1


@pytest.mark.parametrize("key", [k for k, op in REGISTRY.items() if op.dims == "2d"][:6])
def test_plane_operations_run_on_each_plane_of_a_stack(key):
    op = REGISTRY[key]
    image, operand = _inputs(op)
    stack = np.stack([image, image * 2])
    other = None if operand is None else np.stack([operand, operand])
    out = op.apply(stack, None, other)
    np.testing.assert_allclose(out[0], op.apply(image, None, operand), rtol=1e-6)
    np.testing.assert_allclose(out[1], op.apply(image * 2, None, operand), rtol=1e-6)


def test_seeded_noise_differs_per_plane_and_repeats_per_run():
    op = REGISTRY["add_noise"]
    stack = np.zeros((2, 16, 16), np.float32)
    first = op.apply(stack)
    assert not np.array_equal(first[0], first[1])
    np.testing.assert_array_equal(first, op.apply(stack))


def test_three_d_operation_refuses_a_plane():
    with pytest.raises(ValueError, match="needs a stack"):
        REGISTRY["median_3d"].apply(np.zeros((8, 8), np.float32))


def test_second_image_is_required_and_must_match():
    op = REGISTRY["image_calculator"]
    with pytest.raises(ValueError, match="second image"):
        op.apply(np.zeros((4, 4)))
    with pytest.raises(ValueError, match="does not match"):
        op.apply(np.zeros((4, 4)), None, np.zeros((4, 5)))
    with pytest.raises(ValueError, match="takes no second image"):
        REGISTRY["smooth"].apply(np.zeros((4, 4)), None, np.zeros((4, 4)))
