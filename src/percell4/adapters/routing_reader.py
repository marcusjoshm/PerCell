"""Routes in-file reads by source: OME-Zarr and TIFF natively, the rest to Bio-Formats.

Implements :class:`percell4.ports.image_reader.ImageReader`. The Bio-Formats
reader, and with it the JVM child, is built only when a path that needs it
shows up, so a selection of Zarr stores, OME-TIFF files and plain multipage
TIFFs never needs Java.

Routing is by the source itself: a Zarr store by its path
(:func:`percell4.domain.io.infile.is_zarr_path`), an OME-TIFF by the OME-XML
in its TIFF header (:func:`percell4.adapters.ometiff_reader.is_ome_tiff`), a
plain TIFF by tifffile reading it as one plain series
(:func:`percell4.adapters.ometiff_reader.is_plain_tiff`). ImageJ and other
TIFF flavours go to Bio-Formats.
The scheme file records each source's path, so a replayed scheme routes the
same way without any reader field.
"""

from __future__ import annotations

from collections.abc import Callable, Iterator, Sequence
from itertools import groupby
from pathlib import Path

from percell4.adapters.ometiff_reader import (
    OmeTiffReader,
    PlainTiffReader,
    is_ome_tiff,
    is_plain_tiff,
)
from percell4.adapters.omezarr_reader import OmeZarrReader, _never_cancelled
from percell4.domain.io.infile import FileProbe, ImportSource, is_zarr_path
from percell4.ports.image_reader import (
    ImageReader,
    IsCancelled,
    OnFile,
    OnPlane,
    ProjectedPlane,
    RawPlane,
)

ZARR = "zarr"
OME_TIFF = "ome-tiff"
PLAIN_TIFF = "plain-tiff"
BIOFORMATS = "bioformats"


def reader_kind(path: str | Path) -> str:
    """Which reader serves ``path``: :data:`ZARR`, :data:`OME_TIFF`,
    :data:`PLAIN_TIFF` or :data:`BIOFORMATS`."""
    path = Path(path)
    if is_zarr_path(path):
        return ZARR
    if is_ome_tiff(path):
        return OME_TIFF
    if is_plain_tiff(path):
        return PLAIN_TIFF
    return BIOFORMATS


def needs_bioformats(path: str | Path) -> bool:
    """True if reading ``path`` needs Bio-Formats, and so Java."""
    return reader_kind(path) == BIOFORMATS


def _bioformats_reader() -> ImageReader:
    """The real Bio-Formats reader. Seam for tests."""
    from percell4.adapters.bioformats_reader import BioformatsReader

    return BioformatsReader()


class RoutingReader:
    """One reader for a mixed selection: Zarr stores, OME-TIFFs, plain TIFFs and
    Bio-Formats files."""

    def __init__(
        self,
        bioformats_factory: Callable[[], ImageReader] | None = None,
        zarr_reader: ImageReader | None = None,
        ometiff_reader: ImageReader | None = None,
        plain_tiff_reader: ImageReader | None = None,
    ) -> None:
        self._bioformats_factory = bioformats_factory
        self._bioformats: ImageReader | None = None
        self._zarr = zarr_reader or OmeZarrReader()
        self._ometiff = ometiff_reader or OmeTiffReader()
        self._plain_tiff = plain_tiff_reader or PlainTiffReader()

    def _bioformats_reader(self) -> ImageReader:
        if self._bioformats is None:
            factory = self._bioformats_factory or _bioformats_reader
            self._bioformats = factory()
        return self._bioformats

    def _for(self, path: Path) -> ImageReader:
        return self._reader(reader_kind(path))

    def _reader(self, kind: str) -> ImageReader:
        if kind == ZARR:
            return self._zarr
        if kind == OME_TIFF:
            return self._ometiff
        if kind == PLAIN_TIFF:
            return self._plain_tiff
        return self._bioformats_reader()

    def probe(
        self,
        paths: Sequence[Path],
        on_file: OnFile | None = None,
        is_cancelled: IsCancelled | None = None,
    ) -> list[FileProbe]:
        """See :meth:`ImageReader.probe`.

        Consecutive paths of one kind go to their reader in one call, so
        records and ``on_file`` calls keep the input order.
        """
        cancelled = is_cancelled or _never_cancelled
        out: list[FileProbe] = []
        for kind, run in groupby((Path(p) for p in paths), key=reader_kind):
            if cancelled():
                break
            batch = list(run)
            reader = self._reader(kind)
            records = reader.probe(batch, on_file, cancelled)
            out.extend(records)
            if len(records) < len(batch):
                break
        return out

    def read_planes(
        self,
        source: ImportSource,
        on_plane: OnPlane | None = None,
        is_cancelled: IsCancelled | None = None,
    ) -> Iterator[RawPlane]:
        """See :meth:`ImageReader.read_planes`."""
        return self._for(Path(source.path)).read_planes(source, on_plane, is_cancelled)

    def read_projected(
        self,
        source: ImportSource,
        z_method: str,
        on_plane: OnPlane | None = None,
        is_cancelled: IsCancelled | None = None,
    ) -> Iterator[ProjectedPlane]:
        """See :meth:`ImageReader.read_projected`."""
        return self._for(Path(source.path)).read_projected(
            source, z_method, on_plane, is_cancelled
        )

    def close(self) -> None:
        """Close the readers that were built."""
        self._zarr.close()
        self._ometiff.close()
        self._plain_tiff.close()
        if self._bioformats is not None:
            self._bioformats.close()
