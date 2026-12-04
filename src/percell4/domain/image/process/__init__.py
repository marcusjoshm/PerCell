"""FIJI-style Process-menu image operations (pure, Qt-free).

``REGISTRY`` maps each operation's stable key to its :class:`Operation`: the
display name and FIJI menu group, typed parameters with defaults and ranges,
and whether it needs a 2D image, a 3D stack, a binary mask or a second image.
The Process task panel and the ``percell-batch-process`` CLI (part 2 of the
plan, ``docs/plans/2026-12-04-fiji-process-tools.md``) are built from it.

    from percell4.domain.image.process import REGISTRY, resolve_steps, run_chain

    steps = resolve_steps([("gaussian_blur", {"sigma": 2}), "find_edges"])
    edges = run_chain(image, steps)
"""

from percell4.domain.image.process.catalog import REGISTRY
from percell4.domain.image.process.chain import (
    NAME_SEPARATOR,
    ProcessStep,
    ResolvedStep,
    chain_needs_second_image,
    chain_needs_stack,
    get_operation,
    processed_channel_name,
    resolve_steps,
    run_chain,
    step_label,
)
from percell4.domain.image.process.provenance import (
    PROVENANCE_METADATA_KEY,
    build_record,
    parse_provenance,
    steps_from_record,
    with_record,
)
from percell4.domain.image.process.registry import GROUPS, Operation, Param


def operations_in_group(group: str) -> list[Operation]:
    """The operations of one menu group, in menu order."""
    return [op for op in REGISTRY.values() if op.group == group]


__all__ = [
    "GROUPS",
    "NAME_SEPARATOR",
    "PROVENANCE_METADATA_KEY",
    "REGISTRY",
    "Operation",
    "Param",
    "ProcessStep",
    "ResolvedStep",
    "build_record",
    "chain_needs_second_image",
    "chain_needs_stack",
    "get_operation",
    "operations_in_group",
    "parse_provenance",
    "processed_channel_name",
    "resolve_steps",
    "run_chain",
    "step_label",
    "steps_from_record",
    "with_record",
]
