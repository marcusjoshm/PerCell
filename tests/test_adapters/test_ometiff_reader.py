"""Native OME-TIFF import: a channel-axis stack becomes one named PerCell channel per OME channel.

Every file here is written with tifffile. The Bio-Formats factory raises
when called, so a passing test proves no Java was started.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest
import tifffile
from tests.fakes.fake_image_reader import FakeImageReader, probe_for
from tests.fakes.ometiff_fixture import DAPI_GFP_MCHERRY, channel_stack, write_ome_tiff

from percell4.adapters.importer import import_infile_dataset
from percell4.adapters.infile_scan import scan_selection
from percell4.adapters.ometiff_reader import OmeTiffReader, is_ome_tiff, read_plane
from percell4.adapters.routing_reader import RoutingReader, needs_bioformats
from percell4.domain.io.infile import REASON_MULTI_FILE, AxisMap, ImportSource
from percell4.domain.io.models import DiscoveryMode
from percell4.domain.io.projections import StorageChoice
from percell4.ports.image_reader import ImageReader
from percell4.store import DatasetStore


def _no_java():
    raise AssertionError("the Bio-Formats reader (and Java) must not be started")


def _reader() -> RoutingReader:
    return RoutingReader(bioformats_factory=_no_java)


def _scan(path: Path, reader: ImageReader | None = None):
    """Scan as the dialog and percell-import do: let stage one pick the mode."""
    outcome = scan_selection([path], reader_factory=lambda: reader or _reader())
    assert outcome.stage_one.suggested_mode is DiscoveryMode.INFILE
    assert outcome.scheme is not None
    return outcome.scheme


def _import(path: Path, tmp_path: Path, **kwargs) -> DatasetStore:
    reader = _reader()
    (source,) = _scan(path, reader).sources
    out = tmp_path / "out" / f"{source.output_name}.h5"
    out.parent.mkdir(exist_ok=True)
    import_infile_dataset(source, out, reader, **kwargs)
    return DatasetStore(out)


# ── the bug: CYX with OME channel names ───────────────────────────────


def test_cyx_imports_as_three_named_channels_with_their_pixels(tmp_path):
    data = channel_stack()
    path = write_ome_tiff(tmp_path / "cells.ome.tif", data, "CYX", DAPI_GFP_MCHERRY)

    store = _import(path, tmp_path)

    assert list(store.metadata["channel_names"]) == ["DAPI", "GFP", "mCherry"]
    assert store.metadata["n_channels"] == 3
    assert store.metadata["pixel_size_um"] == pytest.approx(0.25)
    intensity = store.read_array("intensity")
    assert intensity.shape == (3, 8, 10)
    for c in range(3):
        np.testing.assert_array_equal(intensity[c], data[c].astype(np.float32))


def test_a_plain_tif_suffix_with_ome_xml_is_read_natively(tmp_path):
    data = channel_stack(seed=4)
    path = write_ome_tiff(tmp_path / "cells.tif", data, "CYX", DAPI_GFP_MCHERRY)

    assert is_ome_tiff(path) and not needs_bioformats(path)
    store = _import(path, tmp_path)

    assert list(store.metadata["channel_names"]) == ["DAPI", "GFP", "mCherry"]
    np.testing.assert_array_equal(store.read_array("intensity")[2], data[2])


def test_probe_reports_the_ome_channels(tmp_path):
    path = write_ome_tiff(tmp_path / "cells.ome.tif", channel_stack(), "CYX", DAPI_GFP_MCHERRY)

    (probe,) = OmeTiffReader().probe([path])

    assert probe.error is None and probe.format_name == "OME-TIFF"
    assert probe.used_files == (path,)
    assert probe.size_bytes == path.stat().st_size
    (series,) = probe.series
    assert (series.size_t, series.size_c, series.size_z) == (1, 3, 1)
    assert series.channel_names == DAPI_GFP_MCHERRY
    (source,) = _scan(path).sources
    assert source.importable
    assert source.channel_names == DAPI_GFP_MCHERRY


# ── Z and T keep their handling ───────────────────────────────────────


def test_zcyx_splits_channels_and_projects_each_over_z(tmp_path):
    rng = np.random.default_rng(1)
    data = rng.integers(0, 4000, (4, 3, 8, 10)).astype(np.uint16)  # Z, C, Y, X
    path = write_ome_tiff(
        tmp_path / "zstack.ome.tif", data, "ZCYX", DAPI_GFP_MCHERRY, physical_z_um=0.5
    )

    store = _import(path, tmp_path, storage=StorageChoice(("max",), keep_zseries=True))

    assert list(store.metadata["channel_names"]) == ["DAPI", "GFP", "mCherry"]
    assert store.metadata["z_spacing_um"] == pytest.approx(0.5)
    assert store.zseries_shape() == (3, 4, 8, 10)
    np.testing.assert_array_equal(store.read_zseries_plane(0, 1, 2), data[2, 1])
    projected = store.read_array("projections/max")
    for c in range(3):
        np.testing.assert_array_equal(projected[c], data[:, c].max(axis=0).astype(np.float32))


def test_tcyx_keeps_time_and_names_each_channel(tmp_path):
    rng = np.random.default_rng(2)
    data = rng.integers(0, 4000, (2, 3, 8, 10)).astype(np.uint16)  # T, C, Y, X
    path = write_ome_tiff(tmp_path / "movie.ome.tif", data, "TCYX", DAPI_GFP_MCHERRY)

    store = _import(path, tmp_path)

    assert list(store.metadata["channel_names"]) == ["DAPI", "GFP", "mCherry"]
    assert store.metadata["n_timepoints"] == 2
    intensity = store.read_array("intensity")
    assert intensity.shape == (2, 3, 8, 10)
    np.testing.assert_array_equal(intensity, data.astype(np.float32))


def test_swapped_axes_read_file_t_as_z(tmp_path):
    rng = np.random.default_rng(3)
    data = rng.integers(0, 4000, (3, 2, 8, 10)).astype(np.uint16)  # T, C, Y, X
    path = write_ome_tiff(tmp_path / "movie.ome.tif", data, "TCYX", ("a", "b"))
    (source,) = _scan(path).sources
    source = ImportSource(**{**source.__dict__, "axis_map": AxisMap(z="T", t="Z")})

    planes = list(OmeTiffReader().read_planes(source))

    assert [(t, c, z) for t, c, z, _ in planes] == [
        (0, c, z) for c in range(2) for z in range(3)
    ]
    np.testing.assert_array_equal(planes[4][3], data[1, 1])


# ── names: fallback and duplicates ────────────────────────────────────


def test_missing_channel_name_falls_back_to_c_index(tmp_path):
    path = write_ome_tiff(tmp_path / "x.ome.tif", channel_stack(), "CYX", ("DAPI", "", "mCherry"))

    store = _import(path, tmp_path)

    assert list(store.metadata["channel_names"]) == ["DAPI", "C1", "mCherry"]


def test_no_channel_names_at_all_gives_c_index_names(tmp_path):
    path = write_ome_tiff(tmp_path / "x.ome.tif", channel_stack(), "CYX")

    store = _import(path, tmp_path)

    assert list(store.metadata["channel_names"]) == ["C0", "C1", "C2"]


def test_duplicate_channel_names_are_made_unique(tmp_path):
    data = channel_stack()
    path = write_ome_tiff(tmp_path / "x.ome.tif", data, "CYX", ("GFP", "GFP", "DAPI"))

    store = _import(path, tmp_path)

    assert list(store.metadata["channel_names"]) == ["GFP", "GFP_2", "DAPI"]
    np.testing.assert_array_equal(store.read_array("intensity")[1], data[1])


def test_unchecked_channel_is_left_out_with_the_others_named(tmp_path):
    data = channel_stack()
    path = write_ome_tiff(tmp_path / "x.ome.tif", data, "CYX", DAPI_GFP_MCHERRY)
    reader = _reader()
    (source,) = _scan(path, reader).sources
    source = ImportSource(**{**source.__dict__, "channel_indices": (0, 2)})

    import_infile_dataset(source, tmp_path / "x.h5", reader)

    store = DatasetStore(tmp_path / "x.h5")
    assert list(store.metadata["channel_names"]) == ["DAPI", "mCherry"]
    np.testing.assert_array_equal(store.read_array("intensity")[1], data[2])


# ── other shapes ──────────────────────────────────────────────────────


def test_rgb_ome_tiff_splits_samples_into_channels(tmp_path):
    rgb = np.random.default_rng(5).integers(0, 255, (8, 10, 3)).astype(np.uint8)
    path = tmp_path / "rgb.ome.tif"
    tifffile.imwrite(path, rgb, ome=True, photometric="rgb")
    (probe,) = OmeTiffReader().probe([path])
    source = ImportSource(path=path, channel_indices=(0, 1, 2), series=probe.series[0])

    for c in range(3):
        np.testing.assert_array_equal(read_plane(source, t=0, c=c, z=0), rgb[..., c])


def test_multi_image_ome_tiff_gives_one_source_per_series(tmp_path):
    a, b = channel_stack(seed=1), channel_stack(c=2, seed=2)
    path = tmp_path / "two.ome.tif"
    with tifffile.TiffWriter(path, ome=True) as w:
        w.write(a, metadata={"axes": "CYX", "Channel": {"Name": list(DAPI_GFP_MCHERRY)}})
        w.write(b, metadata={"axes": "CYX", "Channel": {"Name": ["Cy5", "BF"]}})

    scheme = _scan(path)

    assert [s.output_name for s in scheme.sources] == ["two_s00", "two_s01"]
    assert [s.channel_names for s in scheme.sources] == [DAPI_GFP_MCHERRY, ("Cy5", "BF")]
    np.testing.assert_array_equal(read_plane(scheme.sources[1], t=0, c=1, z=0), b[1])


def test_multi_file_ome_tiff_is_excluded(tmp_path):
    path = write_ome_tiff(tmp_path / "part1.ome.tif", channel_stack(), "CYX", DAPI_GFP_MCHERRY)
    with tifffile.TiffFile(path) as tif:
        xml = tif.ome_metadata
    xml = xml.replace(
        '<TiffData IFD="0" PlaneCount="3"/>',
        '<TiffData IFD="0" PlaneCount="1"><UUID FileName="part1.ome.tif">urn:uuid:1</UUID>'
        '</TiffData><TiffData IFD="0" FirstC="1" PlaneCount="2">'
        '<UUID FileName="part2.ome.tif">urn:uuid:2</UUID></TiffData>',
    )
    assert "part2" in xml
    other = tmp_path / "split.ome.tif"
    tifffile.imwrite(
        other, channel_stack(), description=xml, metadata=None, photometric="minisblack"
    )

    (probe,) = OmeTiffReader().probe([other])

    assert len(probe.used_files) > 1
    scheme = _scan(other)
    assert scheme.sources == ()
    assert [e.reason for e in scheme.excluded] == [REASON_MULTI_FILE]


# ── plain TIFFs are unchanged: they still go to Bio-Formats ───────────


@pytest.mark.parametrize("kind", ["imagej", "shaped"])
def test_non_ome_multipage_tiff_still_routes_to_bioformats(tmp_path, kind):
    # Four planes: tifffile reads a plain 3-page stack as one RGB plane.
    stack = np.random.default_rng(6).integers(0, 999, (1, 4, 1, 8, 8)).astype(np.uint16)
    path = tmp_path / "plain.tif"
    if kind == "imagej":
        tifffile.imwrite(path, stack[0, :, 0], imagej=True, metadata={"axes": "CYX"})
    else:
        tifffile.imwrite(path, stack[0, :, 0], photometric="minisblack")
    assert not is_ome_tiff(path) and needs_bioformats(path)
    built = []
    st = path.stat()
    probe = probe_for(path, stack)
    probe = probe.__class__(
        **{**probe.__dict__, "size_bytes": st.st_size, "mtime_ns": st.st_mtime_ns}
    )
    fake = FakeImageReader([probe], arrays={(path, 0): stack})

    def bioformats():
        built.append(1)
        return fake

    reader = RoutingReader(bioformats_factory=bioformats)
    outcome = scan_selection([path], reader_factory=lambda: reader)

    assert built == [1]
    (source,) = outcome.scheme.sources
    assert source.channel_names == ()  # index tokens, as before
    import_infile_dataset(source, tmp_path / "plain.h5", reader)
    assert list(DatasetStore(tmp_path / "plain.h5").metadata["channel_names"]) == [
        "ch0", "ch1", "ch2", "ch3"
    ]


def test_not_an_ome_tiff_probes_with_a_reason(tmp_path):
    path = tmp_path / "plain.tif"
    tifffile.imwrite(path, np.zeros((2, 4, 4), np.uint8), photometric="minisblack")

    (probe,) = OmeTiffReader().probe([path])

    assert probe.error and "not an OME-TIFF" in probe.error


def test_reader_satisfies_the_port():
    assert isinstance(OmeTiffReader(), ImageReader)


def test_series_axes_shape_works_without_get_axes():
    """Older tifffile releases have no get_axes/get_shape (Joshua, 2026-12-05)."""
    from types import SimpleNamespace

    from percell4.adapters.ometiff_reader import series_axes_shape

    private = SimpleNamespace(_axes_expanded="TZCYXS", _shape_expanded=(1, 1, 3, 8, 10, 1))
    assert series_axes_shape(private) == ("TZCYXS", (1, 1, 3, 8, 10, 1))
    squeezed = SimpleNamespace(axes="CYX", shape=(3, 8, 10))
    assert series_axes_shape(squeezed) == ("CYX", (3, 8, 10))


def test_cyx_probe_and_read_without_get_axes(tmp_path, monkeypatch):
    """The whole probe and read path works when tifffile lacks get_axes."""
    import numpy as np
    import tifffile

    from percell4.adapters.ometiff_reader import OmeTiffReader

    data = np.stack([np.full((8, 10), v, np.uint16) for v in (100, 200, 300)])
    path = tmp_path / "old.ome.tif"
    tifffile.imwrite(
        path, data, metadata={"axes": "CYX", "Channel": {"Name": ["DAPI", "GFP", "mCherry"]}}
    )
    monkeypatch.delattr(tifffile.TiffPageSeries, "get_axes")
    monkeypatch.delattr(tifffile.TiffPageSeries, "get_shape")
    (probe,) = OmeTiffReader().probe([path])
    assert probe.error is None
    assert probe.series[0].size_c == 3
