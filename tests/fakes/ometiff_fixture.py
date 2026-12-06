"""Write small OME-TIFF files with tifffile for the native-reader tests.

``write_ome_tiff`` takes an array in the order ``axes`` names and writes it
with OME-XML channel names, so a test can build the channel-stack files
Joshua imports (``CYX``, ``ZCYX``, ``TCYX``) without Bio-Formats::

    data = channel_stack()                      # (3, 8, 10) uint16, CYX
    write_ome_tiff(tmp_path / "cells.ome.tif", data, "CYX", DAPI_GFP_MCHERRY)

Every plane holds distinct values, so a test can tell planes apart.
"""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path

import numpy as np
import tifffile

DAPI_GFP_MCHERRY = ("DAPI", "GFP", "mCherry")


def channel_stack(c: int = 3, h: int = 8, w: int = 10, *, seed: int = 0) -> np.ndarray:
    """``(C, Y, X)`` uint16 whose channel ``i`` holds values in ``[1000 * (i + 1), +999]``."""
    rng = np.random.default_rng(seed)
    return np.stack(
        [rng.integers(0, 1000, (h, w)) + 1000 * (i + 1) for i in range(c)]
    ).astype(np.uint16)


def write_ome_tiff(
    path: Path,
    data: np.ndarray,
    axes: str,
    channel_names: Sequence[str] | None = None,
    *,
    physical_size_um: float | None = 0.25,
    physical_z_um: float | None = None,
    **kwargs,
) -> Path:
    """Write ``data`` (in ``axes`` order) as an OME-TIFF with channel names."""
    metadata: dict = {"axes": axes}
    if channel_names is not None:
        metadata["Channel"] = {"Name": list(channel_names)}
    if physical_size_um is not None:
        metadata["PhysicalSizeX"] = physical_size_um
        metadata["PhysicalSizeY"] = physical_size_um
    if physical_z_um is not None:
        metadata["PhysicalSizeZ"] = physical_z_um
    tifffile.imwrite(path, data, ome=True, metadata=metadata, **kwargs)
    return path
