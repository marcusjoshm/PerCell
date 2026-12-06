"""The workflow dialog turns an in-file scheme into one pending entry per source."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

from percell4.domain.io import scheme_json
from percell4.domain.io.infile import ImportScheme, ImportSource, SeriesProbe
from percell4.gui.workflows.single_cell import config_dialog as cdlg


def _source(path, series_index=0, channels=(0, 1, 2), name="a", flag=""):
    return ImportSource(
        path=Path(path), series_index=series_index, channel_indices=tuple(channels),
        output_name=name, needs_confirmation=flag,
        series=SeriesProbe(index=series_index, size_c=3, size_z=4),
    )


def test_infile_pending_entries_one_per_importable_source(tmp_path):
    scheme = ImportScheme(
        z_method="mean",
        sources=(
            _source(tmp_path / "f.tif", 0, name="f_s00"),
            _source(tmp_path / "f.tif", 1, channels=(0, 2), name="f_s01"),
            _source(tmp_path / "g.tif", name="g", flag="possible T stored as Z"),
        ),
    )
    cfg = SimpleNamespace(infile_scheme=scheme, output_dir=tmp_path / "out", creation_bin=2)

    pending = cdlg._infile_pending_datasets(cfg)

    assert [p.display_name for p in pending] == ["f_s00", "f_s01"]
    assert pending[1].channel_names == ["ch0", "ch2"]
    assert pending[0].h5_path == tmp_path / "out" / "f_s00.h5"
    plan = pending[1].compress_plan
    assert plan["z_method"] == "mean" and plan["creation_bin"] == 2
    assert scheme_json.source_from_dict(plan["infile_source"]).series_index == 1


def test_two_series_of_one_file_are_not_duplicates(tmp_path):
    scheme = ImportScheme(sources=(
        _source(tmp_path / "f.tif", 0, name="f_s00"),
        _source(tmp_path / "f.tif", 1, name="f_s01"),
    ))
    cfg = SimpleNamespace(infile_scheme=scheme, output_dir=None, creation_bin=1)

    first, second = cdlg._infile_pending_datasets(cfg)

    assert first.dedupe_key() != second.dedupe_key()
    assert first.h5_path == tmp_path / "f_s00.h5"


def test_java_preflight_names_the_reason(monkeypatch, tmp_path):
    scheme = ImportScheme(sources=(_source(tmp_path / "f.tif"),))
    cfg = SimpleNamespace(infile_scheme=scheme, output_dir=None, creation_bin=1)
    pending = cdlg._infile_pending_datasets(cfg)
    monkeypatch.setattr(cdlg, "_java_problem", lambda: "No working Java runtime was found.")

    assert cdlg._infile_preflight(pending) == (
        "In-file datasets need Java and Bio-Formats: No working Java runtime was found. "
        "Open Import Dataset and choose In-file to set them up."
    )


def test_java_preflight_passes_without_infile_entries(monkeypatch):
    monkeypatch.setattr(cdlg, "_java_problem", lambda: "should not be asked")
    legacy = SimpleNamespace(compress_plan={"files": []})
    assert cdlg._infile_preflight([legacy]) is None


def test_infile_pending_plan_carries_the_storage_choice(tmp_path):
    from percell4.domain.io.projections import StorageChoice

    scheme = ImportScheme(
        sources=(_source(tmp_path / "f.tif", name="f"),),
        storage=StorageChoice(("max",), keep_zseries=True),
    )
    cfg = SimpleNamespace(infile_scheme=scheme, output_dir=tmp_path, creation_bin=1)
    (pending,) = cdlg._infile_pending_datasets(cfg)
    assert pending.compress_plan["storage"] == ["max", "zseries"]

    no_choice = SimpleNamespace(
        infile_scheme=ImportScheme(sources=(_source(tmp_path / "f.tif", name="f"),)),
        output_dir=tmp_path, creation_bin=1,
    )
    (pending,) = cdlg._infile_pending_datasets(no_choice)
    assert "storage" not in pending.compress_plan


def test_java_preflight_passes_for_zarr_only_entries(monkeypatch, tmp_path):
    scheme = ImportScheme(sources=(
        _source(tmp_path / "a.zarr", name="a"),
        _source(tmp_path / "b.ome.zarr", name="b"),
    ))
    cfg = SimpleNamespace(infile_scheme=scheme, output_dir=None, creation_bin=1)
    pending = cdlg._infile_pending_datasets(cfg)
    monkeypatch.setattr(cdlg, "_java_problem", lambda: "No working Java runtime was found.")

    assert cdlg._infile_preflight(pending) is None


def test_java_preflight_still_blocks_a_mix_with_a_bioformats_file(monkeypatch, tmp_path):
    scheme = ImportScheme(sources=(
        _source(tmp_path / "a.zarr", name="a"),
        _source(tmp_path / "f.czi", name="f"),
    ))
    cfg = SimpleNamespace(infile_scheme=scheme, output_dir=None, creation_bin=1)
    pending = cdlg._infile_pending_datasets(cfg)
    monkeypatch.setattr(cdlg, "_java_problem", lambda: "No working Java runtime was found.")

    assert cdlg._infile_preflight(pending) is not None


def test_ome_tiff_entry_carries_its_stored_names_and_needs_no_java(monkeypatch, tmp_path):
    from tests.fakes.ometiff_fixture import DAPI_GFP_MCHERRY, channel_stack, write_ome_tiff

    path = write_ome_tiff(tmp_path / "cells.ome.tif", channel_stack(), "CYX", DAPI_GFP_MCHERRY)
    source = ImportSource(
        path=path, channel_indices=(0, 2), channel_names=DAPI_GFP_MCHERRY, output_name="cells",
        series=SeriesProbe(index=0, size_c=3),
    )
    cfg = SimpleNamespace(
        infile_scheme=ImportScheme(sources=(source,)), output_dir=None, creation_bin=1
    )
    (pending,) = cdlg._infile_pending_datasets(cfg)
    monkeypatch.setattr(cdlg, "_java_problem", lambda: "No working Java runtime was found.")

    assert pending.channel_names == ["DAPI", "mCherry"]
    assert scheme_json.source_from_dict(pending.compress_plan["infile_source"]).channel_names == (
        DAPI_GFP_MCHERRY
    )
    assert cdlg._infile_preflight([pending]) is None
