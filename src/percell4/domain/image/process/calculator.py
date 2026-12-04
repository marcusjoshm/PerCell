"""Process > Image Calculator: combine two images pixel by pixel."""

from __future__ import annotations

import numpy as np
from numpy.typing import NDArray

from percell4.domain.image.process._util import as_float

#: The Image Calculator's operations, in FIJI's order.
CALCULATOR_OPERATIONS: tuple[str, ...] = (
    "add", "subtract", "multiply", "divide", "and", "or", "xor",
    "min", "max", "average", "difference", "copy", "transparent_zero",
)


def _bitwise(a: NDArray, b: NDArray, op) -> NDArray:
    finite = np.isfinite(a) & np.isfinite(b)
    ia = np.trunc(np.where(finite, a, 0)).astype(np.int64)
    ib = np.trunc(np.where(finite, b, 0)).astype(np.int64)
    return np.where(finite, op(ia, ib).astype(np.float32), np.float32(np.nan))


def image_calculator(
    image: NDArray,
    operand: NDArray,
    *,
    operation: str = "add",
    float_result: bool = True,
) -> NDArray[np.float32]:
    """``image <operation> operand``.

    ``difference`` is ``|a - b|``; ``copy`` returns the second image;
    ``transparent_zero`` copies the second image except where it is zero.
    Division by zero gives infinity. Without ``float_result`` the result is
    rounded and clipped to the first image's integer type when it has one
    (FIJI's "32-bit (float) result" unchecked); a float image is unaffected.
    The result is always returned as float32, PerCell's channel type.
    """
    a = as_float(image)
    b = as_float(operand)
    with np.errstate(divide="ignore", invalid="ignore", over="ignore"):
        if operation == "add":
            out = a + b
        elif operation == "subtract":
            out = a - b
        elif operation == "multiply":
            out = a * b
        elif operation == "divide":
            out = a / b
        elif operation == "and":
            out = _bitwise(a, b, np.bitwise_and)
        elif operation == "or":
            out = _bitwise(a, b, np.bitwise_or)
        elif operation == "xor":
            out = _bitwise(a, b, np.bitwise_xor)
        elif operation == "min":
            out = np.minimum(a, b)
        elif operation == "max":
            out = np.maximum(a, b)
        elif operation == "average":
            out = (a + b) / 2.0
        elif operation == "difference":
            out = np.abs(a - b)
        elif operation == "copy":
            out = b.copy()
        elif operation == "transparent_zero":
            out = np.where(b == 0, a, b)
        else:
            raise ValueError(
                f"unknown Image Calculator operation {operation!r}; "
                f"expected one of {CALCULATOR_OPERATIONS}"
            )
    src = np.asarray(image)
    if not float_result and np.issubdtype(src.dtype, np.integer):
        info = np.iinfo(src.dtype)
        out = np.clip(np.rint(np.nan_to_num(out)), info.min, info.max)
    return np.asarray(out, dtype=np.float32)
