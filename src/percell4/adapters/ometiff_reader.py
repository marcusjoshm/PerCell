"""Native TIFF readers: implement :class:`percell4.ports.image_reader.ImageReader`.

:class:`OmeTiffReader` reads OME-TIFF files and :class:`PlainTiffReader`
plain multipage TIFFs, in-process through tifffile, with no Bio-Formats and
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

Only files whose header carries OME-XML go to :class:`OmeTiffReader`
(:func:`is_ome_tiff`). :class:`PlainTiffReader` takes a TIFF tifffile reads
as one plain series (:func:`is_plain_tiff`): no OME-XML, no ImageJ or other
format header, every page of one shape. Its pages carry no axis names, so
tifffile gives them a generic axis (``I``, or ``Q`` from tifffile's own
shape metadata); the probe reports that axis as assumed and the scheme reads
it as channels. ImageJ and other TIFF flavours stay with Bio-Formats.
"""

from __future__ import annotations

from collections.abc import Iterator, Sequence
from itertools import chain
from pathlib import Path
from typing import Any

import numpy as np

from percell4.adapters.bioformats_host import project_planes
from percell4.domain.errors import OmeTiffReadError
from percell4.domain.io.infile import TIFF_SUFFIXES, AxisPlanes, FileProbe, ImportSource
from percell4.domain.io.ometiff import (
    FORMAT_NAME,
    IGNORED_AXIS,
    PLAIN_TIFF_FORMAT,
    OmeImage,
    parse_ome_images,
    referenced_files,
    resolve_axes,
    series_probe,
    tiff_pixel_size_um,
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


#: tifffile series kinds a plain TIFF may have: pages with no format header
#: (``generic``, ``uniform``) or with tifffile's own shape metadata (``shaped``).
_PLAIN_KINDS = frozenset({"generic", "uniform", "shaped"})

#: tifffile format flags a plain TIFF may carry; any other (ImageJ, OME,
#: MicroManager, FluoView, ...) means a format Bio-Formats reads better.
_PLAIN_FLAGS = frozenset({"shaped", "uniform"})


def _is_plain(tif: Any) -> bool:
    """True if an open TiffFile is a plain TIFF :class:`PlainTiffReader` reads."""
    if tif.is_ome or tif.is_imagej:
        return False
    flags = getattr(tif, "flags", None)
    if flags is not None and not set(flags) <= _PLAIN_FLAGS:
        return False
    series = list(tif.series)
    if len(series) != 1:
        return False
    (s,) = series
    if str(getattr(s, "kind", "")).lower() not in _PLAIN_KINDS:
        return False
    axes, shape = series_axes_shape(s)
    planes = 1
    for axis, size in zip(axes, shape):
        if axis not in "YXS":
            planes *= size
    try:
        resolve_axes(axes, shape)
    except ValueError:
        return False
    return len(s.pages) == planes


def is_plain_tiff(path: str | Path) -> bool:
    """True if ``path`` is a plain TIFF that :class:`PlainTiffReader` reads natively.

    A TIFF suffix, no OME-XML, no ImageJ or other format header tifffile
    knows, and one series whose pages each hold one plane. A missing or
    unreadable file is not one.
    """
    import tifffile

    path = Path(path)
    if path.suffix.lower() not in TIFF_SUFFIXES or not path.is_file():
        return False
    try:
        with tifffile.TiffFile(path) as tif:
            return _is_plain(tif)
    except Exception:  # noqa: BLE001 - any failure means "leave it to Bio-Formats"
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
    """Where each ``(t, c, z)`` plane of one series sits in its page list.

    Axes are read by role (:func:`~percell4.domain.io.ometiff.resolve_axes`),
    so a generic stack axis is the file's Z. Several axes of one role are
    indexed as one, in order.
    """

    def __init__(self, series: Any) -> None:
        self.series = series
        axes, self.shape = series_axes_shape(series)
        self.axes, _ = resolve_axes(axes, self.shape)
        self.page_axes = [
            (a, n) for a, n in zip(self.axes, self.shape) if a not in "YXS"
        ]
        self.samples = self.size("S")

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
        digits: dict[str, list[int]] = {}
        for role in {a for a, _ in self.page_axes}:
            sizes = [n for a, n in self.page_axes if a == role]
            wanted = where.get(role, 0) if role != IGNORED_AXIS else 0
            digits[role] = [int(i) for i in np.unravel_index(wanted, sizes)]
        index = 0
        for axis, size in self.page_axes:
            index = index * size + digits[axis].pop(0)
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


class _NativeTiffReader:
    """Shared probe and read code of the native TIFF readers. Holds no state."""

    #: ``FileProbe.format_name`` of the files this reader serves.
    format_name = FORMAT_NAME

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
    def _accepts(tif: Any) -> str:
        """``""`` if this reader serves the open file, else why not."""
        raise NotImplementedError

    @staticmethod
    def _images(tif: Any, series: list[Any]) -> tuple[list[OmeImage | None], tuple[str, ...]]:
        """Per-series image metadata, and the other files the dataset uses."""
        raise NotImplementedError

    def _probe_one(self, path: Path) -> FileProbe:
        import tifffile

        def failed(reason: str) -> FileProbe:
            return FileProbe(path=path, format_name=self.format_name, error=reason)

        try:
            st = path.stat()
            with tifffile.TiffFile(path) as tif:
                reason = self._accepts(tif)
                if reason:
                    return failed(reason)
                series = list(tif.series)
                images, other_files = self._images(tif, series)
                probes = []
                for i, s in enumerate(series):
                    try:
                        axes, shape = series_axes_shape(s)
                        probes.append(
                            series_probe(i, axes, shape, np.dtype(s.dtype).name, images[i])
                        )
                    except ValueError as exc:
                        return failed(f"series {i}: {exc}")
        except Exception as exc:  # noqa: BLE001 - probe failures become reasons
            return failed(f"unreadable: {exc}")
        others = [path.parent / name for name in other_files if name != path.name]
        return FileProbe(
            path=path,
            size_bytes=int(st.st_size),
            mtime_ns=int(st.st_mtime_ns),
            format_name=self.format_name,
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

        The axis map is applied first (:class:`AxisPlanes`): with Z and T
        swapped, the file's T index runs as the effective Z and its Z index
        as the effective T; an axis read as channels gives one channel per
        plane. This matches the Bio-Formats reader.
        """
        cancelled = is_cancelled or _never_cancelled
        for t, c, stack in _stacks(source, on_plane, cancelled, self._accepts):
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
        for t, c, stack in _stacks(source, on_plane, cancelled, self._accepts):
            first = next(stack, None)
            if first is None:  # cancelled before the stack's first plane
                return
            projected = project_planes(chain((first,), stack), z_method)
            if cancelled():
                return
            yield t, c, projected

    def close(self) -> None:
        """Nothing to release; kept for the port."""


def _ome_accepts(tif: Any) -> str:
    return "" if tif.is_ome else "not an OME-TIFF (no OME-XML in the header)"


def _plain_accepts(tif: Any) -> str:
    return "" if _is_plain(tif) else "not a plain multipage TIFF"


class OmeTiffReader(_NativeTiffReader):
    """In-process reader for OME-TIFF files. Holds no state between calls."""

    format_name = FORMAT_NAME
    _accepts = staticmethod(_ome_accepts)

    @staticmethod
    def _images(tif: Any, series: list[Any]) -> tuple[list[OmeImage | None], tuple[str, ...]]:
        xml = tif.ome_metadata
        images = parse_ome_images(xml)
        if len(images) != len(series):
            return [None] * len(series), referenced_files(xml)
        return list(images), referenced_files(xml)


class PlainTiffReader(_NativeTiffReader):
    """In-process reader for plain multipage TIFFs (:func:`is_plain_tiff`).

    The pages carry no axis names, so they probe as an assumed stack axis,
    which the scheme reads as channels. X/Y calibration comes from the
    XResolution tag when ResolutionUnit is inch or centimeter.
    """

    format_name = PLAIN_TIFF_FORMAT
    _accepts = staticmethod(_plain_accepts)

    @staticmethod
    def _images(tif: Any, series: list[Any]) -> tuple[list[OmeImage | None], tuple[str, ...]]:
        out: list[OmeImage | None] = []
        for s in series:
            page = getattr(s, "keyframe", None) or (s.pages[0] if len(s.pages) else None)
            tags = page.tags if page is not None else {}
            size_um = None
            resolution = tags.get("XResolution") if tags else None
            if resolution is not None:
                unit = tags.get("ResolutionUnit")
                unit_value = int(unit.value) if unit is not None else 2  # TIFF default: inch
                value = resolution.value
                try:
                    pixels_per_unit = value[0] / value[1] if isinstance(value, tuple) else value
                except ZeroDivisionError:
                    pixels_per_unit = None
                size_um = tiff_pixel_size_um(pixels_per_unit, unit_value)
            out.append(OmeImage(physical_x_um=size_um, physical_y_um=size_um))
        return out, ()


def read_plane(source: ImportSource, *, t: int, c: int, z: int) -> np.ndarray:
    """One raw plane at the file's own ``(t, c, z)``. For checks and tools."""
    import tifffile

    with tifffile.TiffFile(source.path) as tif:
        accepts = _ome_accepts if tif.is_ome else _plain_accepts
        return _layout(tif, source, accepts).plane(t, c, z)


def _layout(tif: Any, source: ImportSource, accepts=_ome_accepts) -> _Layout:
    name = Path(source.path).name
    reason = accepts(tif)
    if reason:
        raise OmeTiffReadError(f"{name}: can no longer be read natively ({reason})")
    index = int(source.series_index)
    if not 0 <= index < len(tif.series):
        raise OmeTiffReadError(f"{name}: file has no series {index}")
    return _Layout(tif.series[index])


def _stacks(
    source: ImportSource, on_plane: OnPlane | None, cancelled: IsCancelled, accepts=_ome_accepts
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
        layout = _layout(tif, source, accepts)
        rgb = layout.samples > 1
        index = AxisPlanes(
            source.axis_map,
            file_t=layout.size("T"),
            file_c=layout.samples if rgb else layout.size("C"),
            file_z=layout.size("Z"),
        )
        channels = tuple(int(c) for c in source.channel_indices) or tuple(range(index.size_c))

        def planes(t: int, c: int) -> Iterator[np.ndarray]:
            for z in range(index.size_z):
                if cancelled():
                    return
                file_t, file_c, file_z = index.file_tcz(t, c, z)
                try:
                    yield layout.plane(file_t, file_c, file_z)
                except OmeTiffReadError:
                    raise
                except Exception as exc:  # noqa: BLE001 - a bad page is a read error
                    raise OmeTiffReadError(
                        f"{path.name}: plane t={file_t} c={file_c} z={file_z} "
                        f"cannot be read ({exc})"
                    ) from exc

        for t in range(index.size_t):
            for c in channels:
                if cancelled():
                    return
                if on_plane is not None:
                    on_plane(t, c)
                yield t, c, planes(t, c)
