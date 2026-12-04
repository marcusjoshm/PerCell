"""Running one operation or a short chain, and naming the result.

A chain is a sequence of :class:`ProcessStep` (an operation key plus the
parameters given). :func:`resolve_steps` validates it against the registry
up front, so a bad parameter fails before any pixel is touched;
:func:`run_chain` feeds each step's output to the next. The result channel
is named ``<source> · <operation> <key params>``, one ``·`` segment per step.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

import numpy as np
from numpy.typing import NDArray

from percell4.domain.image.process.catalog import REGISTRY
from percell4.domain.image.process.registry import Operation

#: Separator between a source channel and each step in a result name.
NAME_SEPARATOR = " · "


@dataclass(frozen=True)
class ProcessStep:
    """One requested step: an operation key and the parameters given for it."""

    op: str
    params: Mapping[str, Any] = field(default_factory=dict)

    @classmethod
    def coerce(cls, step: ProcessStep | str | Mapping | Sequence) -> ProcessStep:
        """Accept a ``ProcessStep``, a bare key, ``{"op": .., "params": {..}}``
        or a ``(key, params)`` pair (the forms a CLI or a provenance record give)."""
        if isinstance(step, ProcessStep):
            return step
        if isinstance(step, str):
            return cls(step)
        if isinstance(step, Mapping):
            return cls(str(step["op"]), dict(step.get("params") or {}))
        key, params = step
        return cls(str(key), dict(params or {}))


@dataclass(frozen=True)
class ResolvedStep:
    """A validated step: the operation and every parameter's value."""

    op: Operation
    params: dict[str, Any]

    def to_record(self) -> dict[str, Any]:
        """JSON-ready form, as stored in provenance."""
        return {"op": self.op.key, "params": _jsonable(self.params)}


def get_operation(key: str) -> Operation:
    """The registered operation ``key``, or ``KeyError`` naming the choices."""
    try:
        return REGISTRY[key]
    except KeyError:
        raise KeyError(f"unknown Process operation {key!r}") from None


def resolve_steps(steps: Iterable[ProcessStep | str | Mapping | Sequence]) -> list[ResolvedStep]:
    """Validate every step; raises ``ValueError`` / ``KeyError`` on the first bad one."""
    resolved = []
    for raw in steps:
        step = ProcessStep.coerce(raw)
        op = get_operation(step.op)
        resolved.append(ResolvedStep(op, op.resolve_params(step.params)))
    if not resolved:
        raise ValueError("a Process chain needs at least one step")
    return resolved


def chain_needs_second_image(steps: Sequence[ResolvedStep]) -> bool:
    return any(s.op.needs_second_image for s in steps)


def chain_needs_stack(steps: Sequence[ResolvedStep]) -> bool:
    return any(s.op.dims == "3d" for s in steps)


def run_chain(
    image: NDArray, steps: Sequence[ResolvedStep], operand: NDArray | None = None
) -> NDArray[np.float32]:
    """Apply ``steps`` in order; ``operand`` goes to every step that takes a
    second image. Returns float32 (a mask result as 0/255). ``image`` is not
    modified."""
    current = np.asarray(image)
    for step in steps:
        other = operand if step.op.needs_second_image else None
        current = step.op.apply(current, step.params, other)
    return np.asarray(current, dtype=np.float32)


def _format_value(value: Any) -> str:
    if isinstance(value, bool):
        return "on" if value else "off"
    if isinstance(value, float):
        return f"{value:g}"
    return str(value)


def step_label(step: ResolvedStep) -> str:
    """``"Gaussian Blur sigma=2"``: the menu label plus its key parameters."""
    shown = [f"{name}={_format_value(step.params[name])}" for name in step.op.name_params]
    return " ".join([step.op.menu_label, *shown])


def processed_channel_name(source: str, steps: Sequence[ResolvedStep]) -> str:
    """``"GFP · Gaussian Blur sigma=2 · Find Edges"``."""
    return NAME_SEPARATOR.join([source, *(step_label(s) for s in steps)])


def _jsonable(value: Any) -> Any:
    if isinstance(value, Mapping):
        return {str(k): _jsonable(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_jsonable(v) for v in value]
    if isinstance(value, np.generic):
        return value.item()
    return value
