"""Native OME-TIFF reader: implements :class:`percell4.ports.image_reader.ImageReader`.

Reads OME-TIFF files in-process through tifffile, with no Bio-Formats and
no Java. Metadata parsing lives in :mod:`percell4.domain.io.ometiff`; this
module does the file access.

* Probing reads the TIFF header and the OME-XML only. It never decodes a
  page.
* tifffile gives one series per OME ``Image``, with its pages in the order
  of the series' non-plane axes. A ``(t, c, z)`` plane is one page, found
  by its position in that order, so a read decodes one page at a time.
  RGB samples are split into channels.
* Each read call opens the file again, so a scheme replayed in a new
  process needs nothing from an earlier probe.
* A multi-file OME-TIFF (``TiffData`` pointing at other files) probes with
  every file it names in ``used_files``, so the scheme excludes it as a
  multi-file dataset, as it does for Bio-Formats.
* Planes are returned in native byte order, as the Bio-Formats reader does.

Only files whose header carries OME-XML go here
(:func:`is_ome_tiff`); plain and ImageJ TIFFs stay with Bio-Formats.
"""

from __future__ import annotations

from collections.abc import Iterator, Sequence
from itertools import chain
from pathlib import Path
from typing import Any

import numpy as np

from percell4.adapters.bioformats_host import project_planes
from percell4.domain.errors import OmeTiffReadError
from percell4.domain.io.infile import TIFF_SUFFIXES, FileProbe, ImportSource
from percell4.domain.io.ometiff import (
    FORMAT_NAME,
    parse_ome_images,
    referenced_files,
    series_probe,
)
from percell4.ports.image_reader import (
    IsCancelled,
    OnFile,
    OnPlane,
    ProjectedPlane,
    RawPlane,
)


def _never_cancelled() -> bool:
    return False


def is_ome_tiff(path: str | Path) -> bool:
    """True if ``path`` is a TIFF file whose header carries OME-XML.

    Reads the first page's description only. A missing or unreadable file
    is not an OME-TIFF.
    """
    import tifffile

    path = Path(path)
    if path.suffix.lower() not in TIFF_SUFFIXES or not path.is_file():
        return False
    try:
        with tifffile.TiffFile(path) as tif:
            return bool(tif.is_ome)
    except Exception:  # noqa: BLE001 - any failure means "not readable as OME-TIFF"
        return False


def series_axes_shape(series: Any) -> tuple[str, tuple[int, ...]]:
    """A series' unsqueezed axes and shape, on any tifffile version.

    ``get_axes(False)`` / ``get_shape(False)`` give them up to tifffile
    2026.3; tifffile 2026.11.26 removed both (and ``_axes_expanded``). The
    private ``_axes_expanded`` / ``_shape_expanded`` are tried next, and
    failing those the squeezed ``axes`` / ``shape`` still work, because
    size-one axes change nothing downstream.
    """
    if hasattr(series, "get_axes") and hasattr(series, "get_shape"):
        axes, shape = series.get_axes(False), series.get_shape(False)
    elif hasattr(series, "_axes_expanded") and hasattr(series, "_shape_expanded"):
        axes, shape = series._axes_expanded, series._shape_expanded
    else:
        axes, shape = series.axes, series.shape
    return str(axes), tuple(int(n) for n in shape)


class _Layout:
    """Where each ``(t, c, z)`` plane of one series sits in its page list."""

    def __init__(self, series: Any) -> None:
        self.series = series
        self.axes, self.shape = series_axes_shape(series)
        self.page_axes = [(a, n) for a, n in zip(self.axes, self.shape) if a not in "YXS"]
        self.samples = dict(zip(self.axes, self.shape)).get("S", 1)

    def size(self, axis: str) -> int:
        out = 1
        for a, n in zip(self.axes, self.shape):
            if a == axis:
                out *= n
        return out

    def plane(self, t: int, c: int, z: int) -> np.ndarray:
        """The raw ``(Y, X)`` plane at the file's own ``(t, c, z)``."""
        rgb = self.samples > 1
        where = {"T": t, "Z": z, "C": 0 if rgb else c}
        index = 0
        for axis, size in self.page_axes:
            index = index * size + (where.get(axis, 0) if size > 1 else 0)
        page = self.series.pages[index]
        height, width = self.size("Y"), self.size("X")
        if page is None:  # a plane the OME-XML lists but the file lacks
            return np.zeros((height, width), dtype=self.series.dtype.newbyteorder("="))
        data = np.asarray(page.asarray())
        if rgb:
            data = data.reshape(height, width, self.samples)[..., c]
        else:
            data = data.reshape(height, width)
        if not data.dtype.isnative:
            data = data.astype(data.dtype.newbyteorder("="))
        return data


class OmeTiffReader:
    """In-process reader for OME-TIFF files. Holds no state between calls."""

    def probe(
        self,
        paths: Sequence[Path],
        on_file: OnFile | None = None,
        is_cancelled: IsCancelled | None = None,
    ) -> list[FileProbe]:
        """See :meth:`ImageReader.probe`. Reads the header and OME-XML only."""
        cancelled = is_cancelled or _never_cancelled
        out: list[FileProbe] = []
        for raw in paths:
            if cancelled():
                break
            record = self._probe_one(Path(raw))
            out.append(record)
            if on_file is not None:
                on_file(record)
        return out

    @staticmethod
    def _probe_one(path: Path) -> FileProbe:
        import tifffile

        def failed(reason: str) -> FileProbe:
            return FileProbe(path=path, format_name=FORMAT_NAME, error=reason)

        try:
            st = path.stat()
            with tifffile.TiffFile(path) as tif:
                if not tif.is_ome:
                    return failed("not an OME-TIFF (no OME-XML in the header)")
                xml = tif.ome_metadata
                images = parse_ome_images(xml)
                series = list(tif.series)
                probes = []
                for i, s in enumerate(series):
                    image = images[i] if len(images) == len(series) else None
                    try:
                        axes, shape = series_axes_shape(s)
                        probes.append(
                            series_probe(
                                i,
                                axes,
                                shape,
                                np.dtype(s.dtype).name,
                                image,
                            )
                        )
                    except ValueError as exc:
                        return failed(f"series {i}: {exc}")
        except Exception as exc:  # noqa: BLE001 - probe failures become reasons
            return failed(f"unreadable: {exc}")
        others = [path.parent / name for name in referenced_files(xml) if name != path.name]
        return FileProbe(
            path=path,
            size_bytes=int(st.st_size),
            mtime_ns=int(st.st_mtime_ns),
            format_name=FORMAT_NAME,
            series=tuple(probes),
            used_files=(path, *others),
        )

    def read_planes(
        self,
        source: ImportSource,
        on_plane: OnPlane | None = None,
        is_cancelled: IsCancelled | None = None,
    ) -> Iterator[RawPlane]:
        """See :meth:`ImageReader.read_planes`.

        The axis map is applied first: with Z and T swapped, the file's T
        index runs as the effective Z and its Z index as the effective T,
        matching the Bio-Formats reader.
        """
        cancelled = is_cancelled or _never_cancelled
        for t, c, stack in _stacks(source, on_plane, cancelled):
            for z, plane in enumerate(stack):
                yield t, c, z, plane

    def read_projected(
        self,
        source: ImportSource,
        z_method: str,
        on_plane: OnPlane | None = None,
        is_cancelled: IsCancelled | None = None,
    ) -> Iterator[ProjectedPlane]:
        """See :meth:`ImageReader.read_projected`. Same rules as the Bio-Formats host."""
        cancelled = is_cancelled or _never_cancelled
        for t, c, stack in _stacks(source, on_plane, cancelled):
            first = next(stack, None)
            if first is None:  # cancelled before the stack's first plane
                return
            projected = project_planes(chain((first,), stack), z_method)
            if cancelled():
                return
            yield t, c, projected

    def close(self) -> None:
        """Nothing to release; kept for the port."""


def read_plane(source: ImportSource, *, t: int, c: int, z: int) -> np.ndarray:
    """One raw plane at the file's own ``(t, c, z)``. For checks and tools."""
    import tifffile

    with tifffile.TiffFile(source.path) as tif:
        return _layout(tif, source).plane(t, c, z)


def _layout(tif: Any, source: ImportSource) -> _Layout:
    name = Path(source.path).name
    if not tif.is_ome:
        raise OmeTiffReadError(f"{name}: no longer an OME-TIFF")
    index = int(source.series_index)
    if not 0 <= index < len(tif.series):
        raise OmeTiffReadError(f"{name}: file has no series {index}")
    return _Layout(tif.series[index])


def _stacks(
    source: ImportSource, on_plane: OnPlane | None, cancelled: IsCancelled
) -> Iterator[tuple[int, int, Iterator[np.ndarray]]]:
    """``(t, c, planes)`` per effective stack, in t then c order.

    ``planes`` is a lazy iterator over the stack's z-planes that ends early
    on cancel; the caller must consume it before asking for the next stack.
    The file stays open until the last stack is read.
    """
    import tifffile

    path = Path(source.path)
    try:
        tif = tifffile.TiffFile(path)
    except Exception as exc:  # noqa: BLE001 - any open failure is a read error
        raise OmeTiffReadError(f"{path.name}: cannot open ({exc})") from exc
    with tif:
        layout = _layout(tif, source)
        swap = not source.axis_map.is_identity
        rgb = layout.samples > 1
        n_z, n_t = (
            (layout.size("T"), layout.size("Z"))
            if swap
            else (layout.size("Z"), layout.size("T"))
        )
        n_c = layout.samples if rgb else layout.size("C")
        channels = tuple(int(c) for c in source.channel_indices) or tuple(range(n_c))

        def planes(t: int, c: int) -> Iterator[np.ndarray]:
            for z in range(n_z):
                if cancelled():
                    return
                file_t, file_z = (z, t) if swap else (t, z)
                try:
                    yield layout.plane(file_t, c, file_z)
                except OmeTiffReadError:
                    raise
                except Exception as exc:  # noqa: BLE001 - a bad page is a read error
                    raise OmeTiffReadError(
                        f"{path.name}: plane t={file_t} c={c} z={file_z} "
                        f"cannot be read ({exc})"
                    ) from exc

        for t in range(n_t):
            for c in channels:
                if cancelled():
                    return
                if on_plane is not None:
                    on_plane(t, c)
                yield t, c, planes(t, c)
