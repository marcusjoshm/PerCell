"""Use case: run a Process operation (or a short chain) and save the result as a
new channel next to the original.

The original channel is never changed: the result is appended as one more
channel slice in every stored intensity projection, the same path Compute
Lifetime and the Add Layer dialog use (``rewrite_projections`` +
``channel_names`` / ``n_channels`` in ``/metadata``). Each projection gets the
result computed from its own copy of the source channel, so the ``max``
projection holds the processed max image and the ``mean`` projection the
processed mean image. The z-series is untouched (a derived channel has no Z
axis, as with every channel added after import).

The new channel is named ``<source> · <operation> <key params>`` and its
operation and parameters are recorded in ``/metadata`` under
``channel_provenance`` (see :mod:`percell4.domain.image.process.provenance`),
so it can be reproduced.

The work is done in two passes over the projections: the first computes
every result without writing, the second appends them. A bad parameter or
an operation error therefore leaves the dataset untouched.

Processing runs on the stored, full-resolution arrays, never on a binned view.
Part 2's Process task panel and ``percell-batch-process`` CLI call this.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any, Literal

import numpy as np
from numpy.typing import NDArray

from percell4.application.session import Session
from percell4.domain.errors import (
    NoChannelError,
    NoDatasetError,
    NoMaskError,
    ProcessChannelError,
)
from percell4.domain.image.process import (
    PROVENANCE_METADATA_KEY,
    ProcessStep,
    ResolvedStep,
    build_record,
    chain_needs_second_image,
    chain_needs_stack,
    processed_channel_name,
    resolve_steps,
    run_chain,
    with_record,
)
from percell4.domain.io.channel_stack import append_channel, extract_channel
from percell4.ports.dataset_repository import DatasetRepository

SourceKind = Literal["channel", "mask"]
StepLike = ProcessStep | str | Mapping | Sequence


@dataclass(frozen=True)
class ProcessChannelResult:
    """What :meth:`ProcessChannel.execute` wrote."""

    channel_name: str
    source: str
    steps: list[ResolvedStep]
    record: dict[str, Any]
    channel_names: list[str]


def _now_iso() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def _percell_version() -> str | None:
    try:
        from percell4 import __version__
    except Exception:  # noqa: BLE001 - provenance must not block the write
        return None
    return str(__version__)


class ProcessChannel:
    """Runs Process operations on the Session's dataset."""

    def __init__(
        self,
        repo: DatasetRepository,
        session: Session,
        *,
        clock: Callable[[], str] = _now_iso,
    ) -> None:
        self._repo = repo
        self._session = session
        self._clock = clock

    def execute(
        self,
        source: str,
        steps: Iterable[StepLike],
        *,
        source_kind: SourceKind = "channel",
        operand: str | None = None,
        operand_kind: SourceKind = "channel",
        name: str | None = None,
    ) -> ProcessChannelResult:
        """Process ``source`` through ``steps`` and add the result as a channel.

        ``source`` is a channel name, or a mask name with ``source_kind="mask"``
        (binary operations treat every pixel above zero as foreground).
        ``operand`` names the second image for steps that take one (Image
        Calculator, Inverse FFT, Custom Filter). ``name`` overrides the
        generated channel name. 3D steps run on a time-lapse channel's
        ``(T, H, W)`` stack; a single-timepoint dataset has no stack for them.

        Raises :class:`NoDatasetError`, :class:`NoChannelError` /
        :class:`NoMaskError` (unknown source or operand),
        :class:`ProcessChannelError` (name taken, operand missing or not
        wanted, stack needed) or ``ValueError`` / ``KeyError`` (unknown
        operation or bad parameter), always with the dataset unchanged.
        """
        handle = self._session.dataset
        if handle is None:
            raise NoDatasetError("No dataset loaded")
        resolved = resolve_steps(steps)

        meta = self._repo.read_metadata(handle)
        names = list(meta.get("channel_names") or [])
        n_timepoints = int(meta.get("n_timepoints", 1) or 1)

        if chain_needs_second_image(resolved) and operand is None:
            raise ProcessChannelError(
                "This operation needs a second image; choose one."
            )
        if operand is not None and not chain_needs_second_image(resolved):
            raise ProcessChannelError("None of these operations takes a second image.")
        if chain_needs_stack(resolved) and n_timepoints <= 1:
            raise ProcessChannelError(
                "3D filters need a stack: this dataset has a single timepoint, so its "
                "channels are 2D images. Use the 2D filter instead."
            )

        source_input = self._input(handle, source, source_kind, names, n_timepoints)
        operand_input = (
            None if operand is None
            else self._input(handle, operand, operand_kind, names, n_timepoints)
        )

        channel_name = name.strip() if name else processed_channel_name(source, resolved)
        if not channel_name:
            raise ProcessChannelError("The new channel needs a name.")
        if channel_name in names:
            raise ProcessChannelError(
                f"A channel named {channel_name!r} already exists; choose another name."
            )

        def compute(existing: NDArray | None) -> NDArray[np.float32]:
            image = source_input(existing)
            other = None if operand_input is None else operand_input(existing)
            return run_chain(image, resolved, other)

        # Pass 1: compute every projection's result, writing nothing (returning
        # the array it was given leaves a projection untouched; returning None
        # for a dataset without intensity writes nothing).
        results: list[NDArray[np.float32]] = []
        had_intensity = False

        def _compute_only(existing: NDArray | None):
            nonlocal had_intensity
            results.append(compute(existing))
            if existing is None:
                return None
            had_intensity = True
            return existing, {}

        self._repo.rewrite_projections(handle, _compute_only)

        # Pass 2: append the results, in the same projection order.
        pending = iter(results)

        def _append(existing: NDArray | None):
            stacked, dims = append_channel(existing, next(pending), n_timepoints)
            return stacked, {"dims": dims}

        self._repo.rewrite_projections(handle, _append)
        new_names = [*names, channel_name] if had_intensity else [channel_name]

        record = build_record(
            source=source,
            source_kind=source_kind,
            steps=resolved,
            operand=operand,
            operand_kind=operand_kind,
            created_at=self._clock(),
            percell_version=_percell_version(),
        )
        provenance = with_record(meta.get(PROVENANCE_METADATA_KEY), channel_name, record)
        self._repo.write_metadata(
            handle,
            {
                "channel_names": new_names,
                "n_channels": len(new_names),
                PROVENANCE_METADATA_KEY: provenance,
            },
        )
        handle.metadata[PROVENANCE_METADATA_KEY] = provenance
        self._session.refresh_resource_lists(channel_names=list(new_names))
        return ProcessChannelResult(
            channel_name=channel_name,
            source=source,
            steps=resolved,
            record=record,
            channel_names=list(new_names),
        )

    def _input(
        self,
        handle,
        name: str,
        kind: SourceKind,
        channel_names: list[str],
        n_timepoints: int,
    ) -> Callable[[NDArray | None], NDArray[np.float32]]:
        """A function giving the named channel or mask for one projection."""
        if kind == "channel":
            if name not in channel_names:
                raise NoChannelError(f"This dataset has no channel {name!r}.")
            index = channel_names.index(name)

            def _channel(existing: NDArray | None) -> NDArray[np.float32]:
                if existing is None:
                    raise NoChannelError(f"This dataset holds no image for channel {name!r}.")
                return extract_channel(existing, index, n_timepoints)

            return _channel
        if kind == "mask":
            if name not in self._repo.list_masks(handle):
                raise NoMaskError(f"This dataset has no mask {name!r}.")
            mask = np.asarray(self._repo.read_mask(handle, name), dtype=np.float32)
            if n_timepoints > 1 and mask.ndim == 2:
                mask = np.broadcast_to(mask, (n_timepoints, *mask.shape)).copy()
            return lambda _existing: mask
        raise ValueError(f"source kind must be 'channel' or 'mask', got {kind!r}")
