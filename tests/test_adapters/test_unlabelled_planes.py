"""Unlabelled layers import as channels; any Z or T axis can be read as channels.

Joshua, 2026-12-05: "even if the metadata doesn't say "channels" if the shape
is still T1 C7 Z1 or something like that those 7 layers are still identified
as "channels"".

Every file here is written with tifffile and read natively. The Bio-Formats
factory raises when called, so a passing test proves no Java was started.
"""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import numpy as np
import pytest
import tifffile
from tests.fakes.ometiff_fixture import DAPI_GFP_MCHERRY, write_ome_tiff

from percell4.adapters.importer import import_infile_dataset
from percell4.adapters.infile_scan import scan_selection
from percell4.adapters.ometiff_reader import PlainTiffReader, is_plain_tiff
from percell4.adapters.routing_reader import (
    PLAIN_TIFF,
    RoutingReader,
    needs_bioformats,
    reader_kind,
)
from percell4.domain.io.infile import (
    AXIS_ASSUMED,
    REASON_ASSUMED_AXES,
    AxisMap,
    ImportSource,
    confirm_source,
    reassign_axes,
)
from percell4.domain.io.models import DiscoveryMode
from percell4.domain.io.projections import StorageChoice
from percell4.store import DatasetStore


def _no_java():
    raise AssertionError("the Bio-Formats reader (and Java) must not be started")


def _reader() -> RoutingReader:
    return RoutingReader(bioformats_factory=_no_java)


def _layers(n: int = 7, h: int = 8, w: int = 10, *, seed: int = 0) -> np.ndarray:
    """``(n, Y, X)`` uint16 whose layer ``i`` holds values in ``[1000 * (i + 1), +999]``."""
    rng = np.random.default_rng(seed)
    return np.stack(
        [rng.integers(0, 1000, (h, w)) + 1000 * (i + 1) for i in range(n)]
    ).astype(np.uint16)


def _source(path: Path) -> ImportSource:
    outcome = scan_selection([path], reader_factory=_reader)
    assert outcome.stage_one.suggested_mode is DiscoveryMode.INFILE
    (source,) = outcome.scheme.sources
    return source


def _import(source: ImportSource, tmp_path: Path, **kwargs) -> DatasetStore:
    out = tmp_path / "out" / f"{source.output_name}.h5"
    out.parent.mkdir(exist_ok=True)
    import_infile_dataset(source, out, _reader(), **kwargs)
    return DatasetStore(out)


def _assert_seven_channels(store: DatasetStore, data: np.ndarray, names=None) -> None:
    names = names or [f"C{i}" for i in range(len(data))]
    assert list(store.metadata["channel_names"]) == names
    assert store.metadata["n_channels"] == len(data)
    assert store.metadata["n_timepoints"] == 1
    assert "z_projection" in store.metadata  # no Z axis: imported as is
    intensity = store.read_array("intensity")
    assert intensity.shape == data.shape
    np.testing.assert_array_equal(intensity, data.astype(np.float32))


# ── a plain 7-page TIFF: C7 Z1 T1, natively ───────────────────────────


@pytest.mark.parametrize(
    "metadata", [None, {}], ids=["pages-without-description", "tifffile-shape-json"]
)
def test_plain_seven_page_tiff_imports_as_seven_channels_without_java(tmp_path, metadata):
    data = _layers()
    path = tmp_path / "plain.tif"
    kwargs = {"metadata": None} if metadata is None else {}
    tifffile.imwrite(path, data, photometric="minisblack", **kwargs)
    assert is_plain_tiff(path) and not needs_bioformats(path)
    assert reader_kind(path) == PLAIN_TIFF

    source = _source(path)

    assert source.series.axis_source == AXIS_ASSUMED
    assert source.axis_map == AxisMap(z="C")
    effective = source.effective
    assert (effective.size_t, effective.channel_count, effective.size_z) == (1, 7, 1)
    assert source.channel_indices == tuple(range(7))
    assert source.stored_channel_names == tuple(f"C{i}" for i in range(7))
    # Still flagged, so the review table shows the layers were assumed.
    assert source.needs_confirmation == REASON_ASSUMED_AXES
    assert "channels" in REASON_ASSUMED_AXES

    store = _import(confirm_source(source), tmp_path)

    _assert_seven_channels(store, data)


def test_plain_tiff_layers_can_still_be_read_as_a_z_stack(tmp_path):
    data = _layers()
    path = tmp_path / "plain.tif"
    tifffile.imwrite(path, data, photometric="minisblack", metadata=None)

    source = reassign_axes(_source(path), AxisMap())  # "As read"

    assert source.channel_indices == (0,)
    assert source.stored_channel_names == ()
    store = _import(source, tmp_path, storage=StorageChoice(("max",), keep_zseries=True))
    assert list(store.metadata["channel_names"]) == ["ch0"]
    assert store.zseries_shape() == (1, 7, 8, 10)
    np.testing.assert_array_equal(
        store.read_array("projections/max"), data.max(axis=0).astype(np.float32)
    )


def test_plain_tiff_calibration_comes_from_its_resolution_tags(tmp_path):
    path = tmp_path / "calibrated.tif"
    # 40000 pixels per cm = 0.25 µm per pixel.
    tifffile.imwrite(
        path, _layers(), photometric="minisblack", resolution=(40000, 40000),
        resolutionunit="CENTIMETER",
    )
    uncalibrated = tmp_path / "bare.tif"
    tifffile.imwrite(uncalibrated, _layers(), photometric="minisblack", metadata=None)

    (probe,) = PlainTiffReader().probe([path])
    (bare,) = PlainTiffReader().probe([uncalibrated])

    assert probe.format_name == "Tagged Image File Format"
    assert probe.series[0].physical_x_um == pytest.approx(0.25)
    assert bare.series[0].physical_x_um is None


def test_plain_tiff_reads_on_tifffile_without_get_axes(tmp_path, monkeypatch):
    """tifffile 2026.11.26 removed TiffPageSeries.get_axes/get_shape."""
    data = _layers()
    path = tmp_path / "plain.tif"
    tifffile.imwrite(path, data, photometric="minisblack", metadata=None)
    monkeypatch.delattr(tifffile.TiffPageSeries, "get_axes")
    monkeypatch.delattr(tifffile.TiffPageSeries, "get_shape")

    source = _source(path)

    assert source.effective.channel_count == 7
    _assert_seven_channels(_import(confirm_source(source), tmp_path), data)


def test_shaped_tiff_with_named_axes_keeps_its_z(tmp_path):
    path = tmp_path / "named.tif"
    tifffile.imwrite(path, _layers(), photometric="minisblack", metadata={"axes": "ZYX"})

    source = _source(path)

    assert source.series.axis_source != AXIS_ASSUMED
    assert source.axis_map == AxisMap()
    assert (source.effective.channel_count, source.effective.size_z) == (1, 7)
    assert source.needs_confirmation == ""


def test_imagej_tiffs_are_not_plain(tmp_path):
    path = tmp_path / "ij.tif"
    tifffile.imwrite(path, _layers(), imagej=True, metadata={"axes": "ZYX"})

    assert not is_plain_tiff(path) and needs_bioformats(path)


# ── an OME-TIFF with an unlabelled (generic) stack axis ───────────────


def test_ome_tiff_with_a_generic_stack_axis_imports_as_seven_channels(tmp_path):
    data = _layers(seed=3)
    path = tmp_path / "generic.ome.tif"
    tifffile.imwrite(path, data, ome=True, metadata={"axes": "QYX"}, photometric="minisblack")
    with tifffile.TiffFile(path) as tif:
        assert tif.is_ome and "Q" in tif.series[0].axes

    source = _source(path)

    assert source.series.axis_source == AXIS_ASSUMED
    assert source.axis_map == AxisMap(z="C")
    assert (source.effective.size_t, source.effective.channel_count) == (1, 7)
    assert source.effective.size_z == 1
    _assert_seven_channels(_import(confirm_source(source), tmp_path), data)


# ── labelled axes keep their roles, and can be reassigned to channels ─


def test_labelled_z_stack_keeps_z_and_reassigns_to_channels(tmp_path):
    data = _layers(seed=5)
    path = write_ome_tiff(tmp_path / "zstack.ome.tif", data, "ZYX", physical_z_um=0.5)

    source = _source(path)
    assert source.axis_map == AxisMap()
    assert source.needs_confirmation == ""
    assert (source.effective.channel_count, source.effective.size_z) == (1, 7)

    source = reassign_axes(source, AxisMap(z="C"))

    assert source.channel_indices == tuple(range(7))
    assert source.effective.size_z == 1
    assert source.effective.physical_z_um is None
    store = _import(source, tmp_path)
    _assert_seven_channels(store, data)
    assert "z_spacing_um" not in store.metadata


def test_labelled_time_series_reassigns_to_channels(tmp_path):
    data = _layers(seed=6)
    path = write_ome_tiff(tmp_path / "movie.ome.tif", data, "TYX")

    source = _source(path)
    assert source.effective.size_t == 7

    store = _import(reassign_axes(source, AxisMap(t="C")), tmp_path)

    _assert_seven_channels(store, data)


def test_named_channels_with_z_reassigned_get_a_channel_per_plane(tmp_path):
    rng = np.random.default_rng(7)
    data = rng.integers(0, 4000, (2, 3, 8, 10)).astype(np.uint16)  # Z, C, Y, X
    path = write_ome_tiff(tmp_path / "zc.ome.tif", data, "ZCYX", DAPI_GFP_MCHERRY)

    source = reassign_axes(_source(path), AxisMap(z="C"))
    store = _import(source, tmp_path)

    assert list(store.metadata["channel_names"]) == [
        "DAPI_z0", "DAPI_z1", "GFP_z0", "GFP_z1", "mCherry_z0", "mCherry_z1"
    ]
    intensity = store.read_array("intensity")
    for c in range(3):
        for z in range(2):
            np.testing.assert_array_equal(intensity[2 * c + z], data[z, c])


def test_unchecked_layer_is_left_out(tmp_path):
    data = _layers()
    path = tmp_path / "plain.tif"
    tifffile.imwrite(path, data, photometric="minisblack", metadata=None)
    source = replace(confirm_source(_source(path)), channel_indices=(1, 4))

    store = _import(source, tmp_path)

    assert list(store.metadata["channel_names"]) == ["C1", "C4"]
    np.testing.assert_array_equal(store.read_array("intensity")[1], data[4])


@pytest.mark.parametrize("ome", [False, True], ids=["plain", "ome-generic-axis"])
def test_squeezed_axes_alone_are_enough(tmp_path, monkeypatch, ome):
    """tifffile 2026.11.26 also dropped ``_axes_expanded``: then only the
    squeezed ``axes``/``shape`` are left, and the layers still read as channels."""
    import percell4.adapters.ometiff_reader as reader_module

    data = _layers(seed=8)
    path = tmp_path / ("generic.ome.tif" if ome else "plain.tif")
    if ome:
        tifffile.imwrite(path, data, ome=True, metadata={"axes": "QYX"}, photometric="minisblack")
    else:
        tifffile.imwrite(path, data, photometric="minisblack", metadata=None)
    monkeypatch.setattr(
        reader_module,
        "series_axes_shape",
        lambda s: (str(s.axes), tuple(int(n) for n in s.shape)),
    )

    source = _source(path)

    assert source.effective.channel_count == 7
    _assert_seven_channels(_import(confirm_source(source), tmp_path), data)
