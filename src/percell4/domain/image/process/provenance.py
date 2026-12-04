"""How a processed channel records where it came from.

Channels are slices of the dataset's intensity arrays, so a channel has no
HDF5 attributes of its own. The record goes in ``/metadata`` instead, as one
JSON object under :data:`PROVENANCE_METADATA_KEY` mapping each processed
channel's name to its record (the same JSON-in-an-attribute form the stitch
provenance uses)::

    {"GFP · Gaussian Blur sigma=2": {
        "kind": "process",
        "source": "GFP", "source_kind": "channel",
        "operand": null, "operand_kind": null,
        "steps": [{"op": "gaussian_blur", "params": {"sigma": 2.0}}],
        "created_at": "2026-12-04T10:00:00+00:00",
        "percell_version": "..."}}

:func:`steps_from_record` turns a record back into steps, so the result can
be reproduced. Pure: no I/O.
"""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from typing import Any

from percell4.domain.image.process.chain import ProcessStep, ResolvedStep

#: The ``/metadata`` attribute holding every processed channel's record.
PROVENANCE_METADATA_KEY = "channel_provenance"

#: ``kind`` of a record written by the Process use case.
PROCESS_KIND = "process"


def build_record(
    *,
    source: str,
    source_kind: str,
    steps: Sequence[ResolvedStep],
    operand: str | None = None,
    operand_kind: str | None = None,
    created_at: str | None = None,
    percell_version: str | None = None,
) -> dict[str, Any]:
    """The provenance record of one processed channel."""
    return {
        "kind": PROCESS_KIND,
        "source": source,
        "source_kind": source_kind,
        "operand": operand,
        "operand_kind": operand_kind if operand else None,
        "steps": [s.to_record() for s in steps],
        "created_at": created_at,
        "percell_version": percell_version,
    }


def parse_provenance(raw: Any) -> dict[str, dict[str, Any]]:
    """The stored ``{channel: record}`` map; an absent or unreadable value is ``{}``."""
    if raw is None:
        return {}
    if isinstance(raw, bytes):
        raw = raw.decode(errors="replace")
    if isinstance(raw, Mapping):
        return {str(k): dict(v) for k, v in raw.items() if isinstance(v, Mapping)}
    try:
        data = json.loads(str(raw))
    except (TypeError, ValueError):
        return {}
    if not isinstance(data, dict):
        return {}
    return {str(k): v for k, v in data.items() if isinstance(v, dict)}


def with_record(raw: Any, channel: str, record: Mapping[str, Any]) -> str:
    """The stored map with ``channel``'s record added, as the JSON to write back."""
    data = parse_provenance(raw)
    data[channel] = dict(record)
    return json.dumps(data, ensure_ascii=False, sort_keys=True)


def steps_from_record(record: Mapping[str, Any]) -> list[ProcessStep]:
    """The steps a record describes, ready for ``resolve_steps`` / the use case."""
    return [ProcessStep.coerce(step) for step in record.get("steps", [])]
