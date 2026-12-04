"""The schema every Process operation is described by: parameters and operations.

An :class:`Operation` names one entry of FIJI's Process menu: its stable
``key`` (used by the CLI and recorded in provenance), the ``display_name`` and
``group`` a menu or task panel shows it under, its :class:`Param` list, and what
input it needs (2D or 3D, an image or a mask, a second image). The catalog
(:mod:`percell4.domain.image.process.catalog`) holds one ``Operation`` per menu
entry; part 2's Process task panel and ``percell-batch-process`` CLI build their
widgets and flags from it, so nothing here may import Qt or argparse.

Pure: numpy only.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any, Literal

import numpy as np
from numpy.typing import NDArray

ParamKind = Literal["int", "float", "bool", "choice", "kernel"]
Dims = Literal["2d", "3d"]
InputKind = Literal["image", "mask"]
OutputKind = Literal["image", "mask"]

#: Menu groups in FIJI's order. "Process" is the top level of the menu (Smooth,
#: Sharpen, ..., Image Calculator); the rest are its submenus. Gray Morphology
#: sits under Process > Morphology in FIJI.
GROUPS: tuple[str, ...] = (
    "Process",
    "Noise",
    "Filters",
    "Binary",
    "Math",
    "FFT",
    "Morphology",
)

_KEY_RE = re.compile(r"[a-z][a-z0-9_]*")


@dataclass(frozen=True)
class Param:
    """One operation parameter.

    ``minimum`` / ``maximum`` bound ``int`` and ``float`` values (inclusive);
    ``choices`` lists the values of a ``choice``. A ``kernel`` is a rectangular
    matrix of numbers with odd sides, given as nested sequences or as text
    (rows on lines, values separated by spaces or commas).
    """

    name: str
    kind: ParamKind
    default: Any
    label: str = ""
    minimum: float | None = None
    maximum: float | None = None
    choices: tuple[str, ...] = ()
    help: str = ""

    def __post_init__(self) -> None:
        if not _KEY_RE.fullmatch(self.name):
            raise ValueError(f"parameter name {self.name!r} must be snake_case")
        if self.kind == "choice" and not self.choices:
            raise ValueError(f"choice parameter {self.name!r} needs choices")
        if not self.label:
            object.__setattr__(self, "label", self.name.replace("_", " ").capitalize())
        # The default must itself be valid, so a bad catalog fails at import.
        object.__setattr__(self, "default", self.coerce(self.default))

    def coerce(self, value: Any) -> Any:
        """``value`` converted to this parameter's type, or ``ValueError``."""
        if self.kind == "bool":
            return _to_bool(self.name, value)
        if self.kind == "choice":
            text = str(value)
            if text not in self.choices:
                raise ValueError(
                    f"{self.name} must be one of {self.choices}, got {value!r}"
                )
            return text
        if self.kind == "kernel":
            return _to_kernel(self.name, value)
        if isinstance(value, bool):
            raise ValueError(f"{self.name} must be a number, got {value!r}")
        try:
            number = float(value)
        except (TypeError, ValueError):
            raise ValueError(f"{self.name} must be a number, got {value!r}") from None
        if not np.isfinite(number):
            raise ValueError(f"{self.name} must be finite, got {value!r}")
        if self.kind == "int":
            if number != int(number):
                raise ValueError(f"{self.name} must be a whole number, got {value!r}")
            number = int(number)
        if self.minimum is not None and number < self.minimum:
            raise ValueError(f"{self.name} must be >= {self.minimum}, got {value!r}")
        if self.maximum is not None and number > self.maximum:
            raise ValueError(f"{self.name} must be <= {self.maximum}, got {value!r}")
        return number


def _to_bool(name: str, value: Any) -> bool:
    if isinstance(value, (bool, np.bool_)):
        return bool(value)
    if isinstance(value, str):
        text = value.strip().lower()
        if text in ("true", "yes", "on", "1"):
            return True
        if text in ("false", "no", "off", "0"):
            return False
    if isinstance(value, (int, np.integer)) and value in (0, 1):
        return bool(value)
    raise ValueError(f"{name} must be true or false, got {value!r}")


def _to_kernel(name: str, value: Any) -> tuple[tuple[float, ...], ...]:
    if isinstance(value, str):
        rows = [r for r in value.strip().splitlines() if r.strip()]
        value = [[float(v) for v in re.split(r"[\s,]+", r.strip())] for r in rows]
    try:
        matrix = np.asarray(value, dtype=np.float64)
    except (TypeError, ValueError):
        raise ValueError(f"{name} must be a rectangular matrix of numbers") from None
    if matrix.ndim != 2 or matrix.size == 0:
        raise ValueError(f"{name} must be a 2D matrix, got shape {matrix.shape}")
    if matrix.shape[0] % 2 == 0 or matrix.shape[1] % 2 == 0:
        raise ValueError(f"{name} must have odd width and height, got {matrix.shape}")
    if not np.isfinite(matrix).all():
        raise ValueError(f"{name} must hold finite numbers")
    return tuple(tuple(float(v) for v in row) for row in matrix)


@dataclass(frozen=True)
class Operation:
    """One Process-menu operation.

    ``fn`` is called as ``fn(image, **params)``, or ``fn(image, operand,
    **params)`` when ``needs_second_image``. It returns a new array: float32
    for an ``image`` output, uint8 0/255 for a ``mask`` output.

    ``dims`` is ``"2d"`` for a plane operation (a 3D input is processed plane
    by plane, as FIJI processes a stack) or ``"3d"`` for a stack operation
    (a 2D input is refused). ``input_kind == "mask"`` means the operation
    works on a binary image: every pixel above zero is foreground.
    ``name_params`` are the parameters shown in a result channel's name.
    """

    key: str
    display_name: str
    group: str
    fn: Callable[..., NDArray]
    params: tuple[Param, ...] = ()
    dims: Dims = "2d"
    input_kind: InputKind = "image"
    output_kind: OutputKind = "image"
    needs_second_image: bool = False
    nan_safe: bool = False
    description: str = ""
    name_params: tuple[str, ...] | None = None
    _param_map: dict[str, Param] = field(init=False, repr=False, compare=False)

    def __post_init__(self) -> None:
        if not _KEY_RE.fullmatch(self.key):
            raise ValueError(f"operation key {self.key!r} must be snake_case")
        if self.group not in GROUPS:
            raise ValueError(f"{self.key}: unknown group {self.group!r}")
        names = [p.name for p in self.params]
        if len(set(names)) != len(names):
            raise ValueError(f"{self.key}: duplicate parameter names {names}")
        object.__setattr__(self, "_param_map", {p.name: p for p in self.params})
        if self.name_params is None:
            shown = tuple(
                p.name for p in self.params
                if p.kind in ("int", "float", "choice") and p.name != "seed"
            )
            object.__setattr__(self, "name_params", shown)
        unknown = set(self.name_params) - set(names)
        if unknown:
            raise ValueError(f"{self.key}: name_params {sorted(unknown)} are not parameters")

    @property
    def menu_label(self) -> str:
        """The display name without FIJI's trailing ellipsis."""
        return self.display_name.rstrip(".").rstrip()

    def param(self, name: str) -> Param:
        return self._param_map[name]

    def defaults(self) -> dict[str, Any]:
        return {p.name: p.default for p in self.params}

    def resolve_params(self, params: Mapping[str, Any] | None = None) -> dict[str, Any]:
        """Every parameter's value: ``params`` validated, the rest defaulted."""
        params = dict(params or {})
        unknown = set(params) - set(self._param_map)
        if unknown:
            allowed = ", ".join(self._param_map) or "none"
            raise ValueError(
                f"{self.display_name}: unknown parameter(s) {sorted(unknown)}; "
                f"allowed: {allowed}"
            )
        resolved = {}
        for p in self.params:
            try:
                resolved[p.name] = p.coerce(params[p.name]) if p.name in params else p.default
            except ValueError as exc:
                raise ValueError(f"{self.display_name}: {exc}") from None
        return resolved

    def apply(
        self,
        image: NDArray,
        params: Mapping[str, Any] | None = None,
        operand: NDArray | None = None,
    ) -> NDArray:
        """Run this operation on ``image``; the input is never modified.

        A plane operation given a 3D stack runs once per plane (a ``seed``
        advances by one per plane, so planes get different noise).
        """
        resolved = self.resolve_params(params)
        image = np.asarray(image)
        if image.ndim not in (2, 3):
            raise ValueError(f"{self.display_name} needs a 2D or 3D image, got {image.ndim}D")
        if self.needs_second_image:
            if operand is None:
                raise ValueError(f"{self.display_name} needs a second image")
            operand = np.asarray(operand)
            if operand.shape != image.shape:
                raise ValueError(
                    f"{self.display_name}: the second image {operand.shape} "
                    f"does not match {image.shape}"
                )
        elif operand is not None:
            raise ValueError(f"{self.display_name} takes no second image")
        if self.dims == "3d":
            if image.ndim != 3:
                raise ValueError(
                    f"{self.display_name} is a 3D filter and needs a stack, got a 2D image"
                )
            return self._call(image, operand, resolved)
        if image.ndim == 2:
            return self._call(image, operand, resolved)
        planes = []
        for i in range(image.shape[0]):
            plane_params = dict(resolved)
            if "seed" in plane_params:
                plane_params["seed"] = int(plane_params["seed"]) + i
            other = None if operand is None else operand[i]
            planes.append(self._call(image[i], other, plane_params))
        return np.stack(planes, axis=0)

    def _call(self, image: NDArray, operand: NDArray | None, params: dict) -> NDArray:
        if self.needs_second_image:
            return self.fn(image, operand, **params)
        return self.fn(image, **params)


def build_registry(operations: Sequence[Operation]) -> dict[str, Operation]:
    """Operations keyed by ``key`` in menu order; duplicate keys or names raise."""
    registry: dict[str, Operation] = {}
    labels: set[tuple[str, str]] = set()
    for op in operations:
        if op.key in registry:
            raise ValueError(f"duplicate operation key {op.key!r}")
        label = (op.group, op.display_name)
        if label in labels:
            raise ValueError(f"duplicate menu entry {label}")
        registry[op.key] = op
        labels.add(label)
    return registry
