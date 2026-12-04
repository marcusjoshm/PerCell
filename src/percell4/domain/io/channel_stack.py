"""Reading one channel out of an intensity array and appending a new one.

An intensity array (each named projection, or a legacy ``/intensity``) is
``(H, W)``, ``(C, H, W)``, ``(T, H, W)`` or ``(T, C, H, W)``; the dataset's
``n_timepoints`` tells a time axis from a channel axis. These helpers are the
pure core of writing a derived channel: :func:`extract_channel` gives a
channel as ``(H, W)`` or, on a time-lapse dataset, ``(T, H, W)``;
:func:`append_channel` returns a **new** array with one more channel and its
``dims`` (the input is never modified). Same contract as the Add Layer
dialog's channel branch (``gui/_add_layer_logic.build_added_channel_intensity``).

Pure numpy.
"""

from __future__ import annotations

import numpy as np
from numpy.typing import NDArray


def channel_count(shape: tuple[int, ...], n_timepoints: int) -> int:
    """Number of channels in an intensity array of ``shape``."""
    if int(n_timepoints or 1) > 1:
        return shape[1] if len(shape) == 4 else 1
    return shape[0] if len(shape) == 3 else 1


def extract_channel(
    intensity: NDArray, index: int, n_timepoints: int
) -> NDArray[np.float32]:
    """Channel ``index`` of ``intensity``: ``(H, W)``, or ``(T, H, W)`` on a
    time-lapse dataset. A float32 copy."""
    arr = np.asarray(intensity)
    nt = int(n_timepoints or 1)
    count = channel_count(tuple(arr.shape), nt)
    if not 0 <= index < count:
        raise IndexError(f"channel index {index} out of range for {count} channel(s)")
    if nt > 1:
        plane = arr if arr.ndim == 3 else arr[:, index]
    else:
        plane = arr if arr.ndim == 2 else arr[index]
    return np.array(plane, dtype=np.float32, copy=True)


def append_channel(
    intensity: NDArray | None, channel: NDArray, n_timepoints: int
) -> tuple[NDArray[np.float32], list[str]]:
    """``intensity`` with ``channel`` appended on the C axis, and its ``dims``.

    ``channel`` is ``(H, W)``, or on a time-lapse dataset ``(T, H, W)`` (a 2D
    channel is repeated for every timepoint). ``intensity`` is ``None`` for a
    dataset with no channel yet.
    """
    new = np.asarray(channel, dtype=np.float32)
    nt = int(n_timepoints or 1)
    if nt <= 1:
        if new.ndim != 2:
            raise ValueError(f"a single-timepoint channel must be 2D, got {new.ndim}D")
        if intensity is None:
            return new.copy(), ["H", "W"]
        existing = np.asarray(intensity, dtype=np.float32)
        if existing.shape[-2:] != new.shape:
            raise ValueError(f"channel {new.shape} does not match images {existing.shape[-2:]}")
        if existing.ndim == 2:
            return np.stack([existing, new], axis=0), ["C", "H", "W"]
        return np.concatenate([existing, new[np.newaxis]], axis=0), ["C", "H", "W"]
    if new.ndim == 2:
        new = np.broadcast_to(new, (nt, *new.shape))
    if new.ndim != 3 or new.shape[0] != nt:
        raise ValueError(f"a time-lapse channel must be ({nt}, H, W), got {new.shape}")
    new = np.array(new, dtype=np.float32, copy=True)
    if intensity is None:
        return new, ["T", "H", "W"]
    existing = np.asarray(intensity, dtype=np.float32)
    if existing.shape[-2:] != new.shape[-2:]:
        raise ValueError(f"channel {new.shape} does not match images {existing.shape}")
    if existing.ndim == 3:
        existing = existing[:, np.newaxis]
    elif existing.ndim != 4:
        raise ValueError(f"unexpected intensity rank {existing.ndim} on a time-lapse dataset")
    return np.concatenate([existing, new[:, np.newaxis]], axis=1), ["T", "C", "H", "W"]
