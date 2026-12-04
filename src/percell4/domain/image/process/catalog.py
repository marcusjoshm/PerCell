"""The catalog: one :class:`Operation` per entry of FIJI's Process menu, in menu order.

This is the single list part 2 builds the Process task panel and the
``percell-batch-process`` CLI from. Adding an operation means writing its
pure function and one entry here; the registry checks the entry at import.
"""

from __future__ import annotations

from percell4.domain.image.process import (
    basic,
    binary,
    calculator,
    fft,
    filters,
    math_ops,
    morphology,
    noise,
)
from percell4.domain.image.process.registry import Operation, Param, build_registry


def _radius(default: float = 2.0, *, name: str = "radius", label: str = "") -> Param:
    return Param(name, "float", default, label=label or "Radius (pixels)",
                 minimum=0.0, maximum=1000.0)


def _xyz_radii() -> tuple[Param, ...]:
    return tuple(
        Param(f"{axis}_radius", "float", 2.0, label=f"{axis.upper()} radius (pixels)",
              minimum=0.0, maximum=100.0)
        for axis in ("x", "y", "z")
    )


def _seed() -> Param:
    return Param("seed", "int", 0, label="Random seed", minimum=0, maximum=2**31 - 1,
                 help="Fixes the noise so a recorded result can be reproduced.")


def _binary_options() -> tuple[Param, ...]:
    return (
        Param("iterations", "int", 1, minimum=1, maximum=100),
        Param("count", "int", 1, minimum=1, maximum=8,
              help="Neighbours (of 8) needed to remove or add a pixel."),
    )


def _threshold_params() -> tuple[Param, ...]:
    return (
        Param("method", "choice", "default", choices=binary.THRESHOLD_METHODS),
        Param("dark_background", "bool", True),
    )


def _value(default: float, *, kind: str = "float") -> Param:
    if kind == "int":
        return Param("value", "int", int(default), minimum=-(2**31), maximum=2**31 - 1)
    return Param("value", "float", default)


_PROCESS = [
    Operation("smooth", "Smooth", "Process", basic.smooth,
              description="3x3 mean."),
    Operation("sharpen", "Sharpen", "Process", basic.sharpen,
              description="3x3 sharpening kernel."),
    Operation("find_edges", "Find Edges", "Process", basic.find_edges,
              description="Sobel gradient magnitude."),
    Operation(
        "find_maxima", "Find Maxima...", "Process", basic.find_maxima,
        params=(
            Param("prominence", "float", 10.0, label="Prominence >", minimum=0.0),
            Param("strict", "bool", False),
            Param("exclude_edges", "bool", False, label="Exclude edge maxima"),
            Param("light_background", "bool", False),
        ),
        output_kind="mask",
        description="Local maxima standing out by more than the prominence, as single points.",
    ),
    Operation(
        "enhance_contrast", "Enhance Contrast...", "Process", basic.enhance_contrast,
        params=(
            Param("saturated", "float", 0.35, label="Saturated pixels (%)",
                  minimum=0.0, maximum=99.0),
            Param("normalize", "bool", True),
            Param("equalize", "bool", False, label="Equalize histogram"),
        ),
        nan_safe=True,
        description="Stretch (normalize) or equalize the intensity histogram.",
    ),
    Operation(
        "subtract_background", "Subtract Background...", "Process",
        basic.subtract_background,
        params=(
            _radius(50.0, label="Rolling ball radius (pixels)"),
            Param("light_background", "bool", False),
            Param("sliding_paraboloid", "bool", False),
            Param("disable_smoothing", "bool", False),
            Param("create_background", "bool", False, label="Create background (don't subtract)"),
        ),
        nan_safe=True,
        description="Rolling-ball or sliding-paraboloid background subtraction.",
    ),
    Operation(
        "enhance_local_contrast", "Enhance Local Contrast (CLAHE)", "Process",
        basic.enhance_local_contrast,
        params=(
            Param("blocksize", "int", 127, minimum=3, maximum=4096),
            Param("histogram_bins", "int", 256, minimum=2, maximum=65536),
            Param("maximum_slope", "float", 3.0, minimum=1.0, maximum=100.0),
        ),
        nan_safe=True,
        description="Contrast-limited adaptive histogram equalization.",
    ),
    Operation(
        "image_calculator", "Image Calculator...", "Process", calculator.image_calculator,
        params=(
            Param("operation", "choice", "add", choices=calculator.CALCULATOR_OPERATIONS),
            Param("float_result", "bool", True, label="32-bit (float) result"),
        ),
        needs_second_image=True,
        nan_safe=True,
        description="Combine this image with a second one, pixel by pixel.",
    ),
]

_NOISE = [
    Operation("add_noise", "Add Noise", "Noise", noise.add_noise, params=(_seed(),),
              nan_safe=True, description="Gaussian noise, standard deviation 25."),
    Operation(
        "add_specified_noise", "Add Specified Noise...", "Noise", noise.add_specified_noise,
        params=(Param("standard_deviation", "float", 25.0, minimum=0.0), _seed()),
        nan_safe=True,
        description="Gaussian noise with a chosen standard deviation.",
    ),
    Operation(
        "salt_and_pepper", "Salt and Pepper", "Noise", noise.salt_and_pepper,
        params=(Param("percent", "float", 2.5, label="Pixels changed (%)",
                      minimum=0.0, maximum=100.0), _seed()),
        description="Sets random pixels to the image maximum and minimum.",
    ),
    Operation("despeckle", "Despeckle", "Noise", noise.despeckle,
              description="Radius-1 median."),
    Operation(
        "remove_outliers", "Remove Outliers...", "Noise", noise.remove_outliers,
        params=(
            _radius(2.0),
            Param("threshold", "float", 50.0, minimum=0.0),
            Param("which", "choice", "bright", choices=("bright", "dark")),
        ),
        description="Replace pixels deviating from the local median by more than the threshold.",
    ),
    Operation(
        "remove_nans", "Remove NaNs...", "Noise", noise.remove_nans,
        params=(_radius(2.0),), nan_safe=True,
        description="Replace NaN pixels by the median of their finite neighbours.",
    ),
    Operation(
        "rof_denoise", "ROF Denoise...", "Noise", noise.rof_denoise,
        params=(
            Param("theta", "float", 25.0, minimum=0.0),
            Param("iterations", "int", 200, minimum=1, maximum=10000),
        ),
        nan_safe=True, name_params=("theta",),
        description="Rudin-Osher-Fatemi total-variation denoising.",
    ),
]

_FILTERS = [
    Operation(
        "convolve", "Convolve...", "Filters", filters.convolve,
        params=(
            Param("kernel", "kernel", filters.DEFAULT_KERNEL,
                  help="Rows on lines, values separated by spaces; odd width and height."),
            Param("normalize", "bool", True, label="Normalize kernel"),
        ),
        description="Convolve with a custom kernel.",
    ),
    Operation("gaussian_blur", "Gaussian Blur...", "Filters", filters.gaussian_blur,
              params=(Param("sigma", "float", 2.0, label="Sigma (radius)",
                            minimum=0.0, maximum=1000.0),),
              nan_safe=True, description="Gaussian smoothing."),
    Operation("median", "Median...", "Filters", filters.median, params=(_radius(),),
              description="Median over a circular kernel."),
    Operation("mean", "Mean...", "Filters", filters.mean, params=(_radius(),),
              nan_safe=True, description="Mean over a circular kernel."),
    Operation("minimum", "Minimum...", "Filters", filters.minimum, params=(_radius(),),
              description="Minimum over a circular kernel."),
    Operation("maximum", "Maximum...", "Filters", filters.maximum, params=(_radius(),),
              description="Maximum over a circular kernel."),
    Operation(
        "unsharp_mask", "Unsharp Mask...", "Filters", filters.unsharp_mask,
        params=(
            Param("sigma", "float", 1.0, label="Radius (sigma)", minimum=0.0, maximum=1000.0),
            Param("weight", "float", 0.6, label="Mask weight", minimum=0.1, maximum=0.9),
        ),
        nan_safe=True,
        description="Sharpen by subtracting a blurred copy.",
    ),
    Operation("variance", "Variance...", "Filters", filters.variance, params=(_radius(),),
              nan_safe=True, description="Local variance over a circular kernel."),
    Operation(
        "top_hat", "Top Hat...", "Filters", filters.top_hat,
        params=(
            _radius(),
            Param("light_background", "bool", False),
            Param("dont_subtract", "bool", False, label="Don't subtract (grayscale open)"),
        ),
        description="Image minus its grey opening: keeps features smaller than the radius.",
    ),
    Operation(
        "gaussian_blur_3d", "Gaussian Blur 3D...", "Filters", filters.gaussian_blur_3d,
        params=tuple(
            Param(f"sigma_{axis}", "float", 2.0, label=f"{axis.upper()} sigma",
                  minimum=0.0, maximum=100.0)
            for axis in ("x", "y", "z")
        ),
        dims="3d", nan_safe=True,
        description="Gaussian smoothing across a stack.",
    ),
    Operation("median_3d", "Median 3D...", "Filters", filters.median_3d,
              params=_xyz_radii(), dims="3d", description="Median over an ellipsoid."),
    Operation("mean_3d", "Mean 3D...", "Filters", filters.mean_3d,
              params=_xyz_radii(), dims="3d", nan_safe=True,
              description="Mean over an ellipsoid."),
    Operation("minimum_3d", "Minimum 3D...", "Filters", filters.minimum_3d,
              params=_xyz_radii(), dims="3d", description="Minimum over an ellipsoid."),
    Operation("maximum_3d", "Maximum 3D...", "Filters", filters.maximum_3d,
              params=_xyz_radii(), dims="3d", description="Maximum over an ellipsoid."),
    Operation("variance_3d", "Variance 3D...", "Filters", filters.variance_3d,
              params=_xyz_radii(), dims="3d", nan_safe=True,
              description="Local variance over an ellipsoid."),
    Operation(
        "kuwahara", "Kuwahara Filter...", "Filters", filters.kuwahara,
        params=(Param("size", "int", 5, label="Sampling window width (odd)",
                      minimum=3, maximum=101),),
        description="Edge-preserving smoothing.",
    ),
]

_BINARY = [
    Operation("make_binary", "Make Binary", "Binary", binary.make_binary,
              params=_threshold_params(), output_kind="mask", nan_safe=True,
              name_params=("method",),
              description="Threshold to a 0/255 mask."),
    Operation("convert_to_mask", "Convert to Mask", "Binary", binary.convert_to_mask,
              params=_threshold_params(), output_kind="mask", nan_safe=True,
              name_params=("method",),
              description="Threshold to a 0/255 mask."),
    Operation("erode", "Erode", "Binary", binary.erode, params=_binary_options(),
              input_kind="mask", output_kind="mask", description="Binary erosion."),
    Operation("dilate", "Dilate", "Binary", binary.dilate, params=_binary_options(),
              input_kind="mask", output_kind="mask", description="Binary dilation."),
    Operation("open", "Open", "Binary", binary.binary_open, params=_binary_options(),
              input_kind="mask", output_kind="mask", description="Erode, then dilate."),
    Operation("close", "Close-", "Binary", binary.binary_close, params=_binary_options(),
              input_kind="mask", output_kind="mask", description="Dilate, then erode."),
    Operation("binary_median", "Median", "Binary", binary.binary_median,
              input_kind="mask", output_kind="mask", description="3x3 majority filter."),
    Operation("outline", "Outline", "Binary", binary.outline,
              input_kind="mask", output_kind="mask", description="One-pixel object outlines."),
    Operation("fill_holes", "Fill Holes", "Binary", binary.fill_holes,
              input_kind="mask", output_kind="mask", description="Fill enclosed background."),
    Operation("skeletonize", "Skeletonize", "Binary", binary.skeletonize,
              input_kind="mask", output_kind="mask", description="Thin objects to lines."),
    Operation("distance_map", "Distance Map", "Binary", binary.distance_map,
              input_kind="mask", description="Euclidean distance to the background."),
    Operation("ultimate_points", "Ultimate Points", "Binary", binary.ultimate_points,
              input_kind="mask",
              description="Ultimate eroded points, holding their distance values."),
    Operation("watershed", "Watershed", "Binary", binary.watershed,
              input_kind="mask", output_kind="mask",
              description="Split touching objects along watershed lines."),
    Operation("voronoi", "Voronoi", "Binary", binary.voronoi,
              input_kind="mask", output_kind="mask",
              description="Lines dividing the background into zones of influence."),
]

_MATH = [
    Operation("add", "Add...", "Math", math_ops.add, params=(_value(25.0),), nan_safe=True),
    Operation("subtract", "Subtract...", "Math", math_ops.subtract, params=(_value(25.0),),
              nan_safe=True),
    Operation("multiply", "Multiply...", "Math", math_ops.multiply, params=(_value(1.25),),
              nan_safe=True),
    Operation("divide", "Divide...", "Math", math_ops.divide, params=(_value(1.25),),
              nan_safe=True),
    Operation("and", "AND...", "Math", math_ops.bitwise_and,
              params=(_value(255, kind="int"),), nan_safe=True),
    Operation("or", "OR...", "Math", math_ops.bitwise_or,
              params=(_value(0, kind="int"),), nan_safe=True),
    Operation("xor", "XOR...", "Math", math_ops.bitwise_xor,
              params=(_value(0, kind="int"),), nan_safe=True),
    Operation("min", "Min...", "Math", math_ops.min_value, params=(_value(0.0),),
              nan_safe=True, description="Raise pixels below the value to it."),
    Operation("max", "Max...", "Math", math_ops.max_value, params=(_value(255.0),),
              nan_safe=True, description="Lower pixels above the value to it."),
    Operation("gamma", "Gamma...", "Math", math_ops.gamma,
              params=(Param("value", "float", 0.5, minimum=0.05, maximum=5.0),),
              nan_safe=True),
    Operation("set", "Set...", "Math", math_ops.set_value, params=(_value(25.0),)),
    Operation("log", "Log", "Math", math_ops.log, nan_safe=True),
    Operation("exp", "Exp", "Math", math_ops.exp, nan_safe=True),
    Operation("square", "Square", "Math", math_ops.square, nan_safe=True),
    Operation("square_root", "Square Root", "Math", math_ops.square_root, nan_safe=True),
    Operation("reciprocal", "Reciprocal", "Math", math_ops.reciprocal, nan_safe=True),
    Operation(
        "nan_background", "NaN Background", "Math", math_ops.nan_background,
        params=(Param("lower", "float", 0.0, label="Lower threshold"),
                Param("upper", "float", 65535.0, label="Upper threshold")),
        nan_safe=True,
        description="Set pixels outside the threshold range to NaN.",
    ),
    Operation("abs", "Abs", "Math", math_ops.absolute, nan_safe=True),
]

_FFT = [
    Operation("fft", "FFT", "FFT", fft.fft_power_spectrum, nan_safe=True,
              description="Log power spectrum, zero frequency at the centre."),
    Operation("inverse_fft", "Inverse FFT", "FFT", fft.inverse_fft,
              needs_second_image=True, nan_safe=True,
              description="Back-transform using an (edited) power spectrum as the second "
                          "image: 0 removes a frequency, 255 keeps only marked ones."),
    Operation(
        "bandpass_filter", "Bandpass Filter...", "FFT", fft.bandpass_filter,
        params=(
            Param("filter_large", "float", 40.0, label="Filter large structures down to (px)",
                  minimum=0.0),
            Param("filter_small", "float", 3.0, label="Filter small structures up to (px)",
                  minimum=0.0),
            Param("suppress_stripes", "choice", "none", choices=fft.STRIPE_CHOICES),
            Param("tolerance", "float", 5.0, label="Tolerance of direction (%)",
                  minimum=0.0, maximum=100.0),
            Param("autoscale", "bool", True, label="Autoscale after filtering"),
            Param("saturate", "bool", False, label="Saturate image when autoscaling"),
        ),
        nan_safe=True, name_params=("filter_large", "filter_small"),
        description="Remove large and small structures in the frequency domain.",
    ),
    Operation("swap_quadrants", "Swap Quadrants", "FFT", fft.swap_quadrants,
              description="Exchange diagonal quadrants."),
    Operation("custom_filter", "Custom Filter...", "FFT", fft.custom_filter,
              needs_second_image=True, nan_safe=True,
              description="Multiply the transform by a centred filter image (the second "
                          "image), scaled to a maximum of 1."),
]

_MORPHOLOGY = [
    Operation(
        "gray_morphology", "Gray Morphology", "Morphology", morphology.gray_morphology,
        params=(
            _radius(2.0, label="Radius of the structuring element (pixels)"),
            Param("element", "choice", "circle", choices=morphology.ELEMENTS,
                  label="Type of structuring element"),
            Param("operator", "choice", "erode", choices=morphology.GRAY_OPERATORS),
        ),
        name_params=("operator", "element", "radius"),
        description="Grey-scale erode, dilate, open or close.",
    ),
]

#: Every Process operation, keyed by its stable ``key``, in menu order.
REGISTRY: dict[str, Operation] = build_registry(
    [*_PROCESS, *_NOISE, *_FILTERS, *_BINARY, *_MATH, *_FFT, *_MORPHOLOGY]
)
