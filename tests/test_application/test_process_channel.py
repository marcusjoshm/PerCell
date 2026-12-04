"""Saving a Process result as a new channel next to the original."""

from __future__ import annotations

import dataclasses

import numpy as np
import pytest

from percell4.adapters.hdf5_store import Hdf5DatasetRepository
from percell4.application.session import Session
from percell4.application.use_cases.process_channel import ProcessChannel
from percell4.domain.errors import NoChannelError, NoMaskError, ProcessChannelError
from percell4.domain.image.process import (
    PROVENANCE_METADATA_KEY,
    REGISTRY,
    parse_provenance,
    steps_from_record,
)
from percell4.store import DatasetStore

H, W = 16, 20
CLOCK = "2026-12-04T12:00:00+00:00"


def _images(n_t=None, seed=0):
    rng = np.random.default_rng(seed)
    shape = (2, H, W) if n_t is None else (n_t, 2, H, W)
    return (rng.random(shape) * 100 + 1).astype(np.float32)


def _dataset(path, *, projections=("max",), n_t=None):
    store = DatasetStore(path)
    meta = {"channel_names": ["DAPI", "GFP"], "n_channels": 2}
    if n_t:
        meta["n_timepoints"] = n_t
    store.create(metadata=meta)
    dims = (["T"] if n_t else []) + ["C", "H", "W"]
    images = {}
    for i, name in enumerate(projections):
        images[name] = _images(n_t, seed=i)
        store.write_projection(name, images[name], dims=dims)
    return images


def _uc(path):
    repo = Hdf5DatasetRepository()
    session = Session()
    session.set_dataset(repo.open(path))
    return ProcessChannel(repo, session, clock=lambda: CLOCK), session, repo


def _projection(path, name):
    return DatasetStore(path).read_array(f"projections/{name}")


def test_new_channel_appears_next_to_the_untouched_original(tmp_path):
    path = tmp_path / "d.h5"
    images = _dataset(path)
    uc, session, _repo = _uc(path)

    result = uc.execute("GFP", [("gaussian_blur", {"sigma": 2})])

    assert result.channel_name == "GFP · Gaussian Blur sigma=2"
    store = DatasetStore(path)
    assert store.metadata["channel_names"] == ["DAPI", "GFP", result.channel_name]
    assert store.metadata["n_channels"] == 3
    stored = _projection(path, "max")
    assert stored.shape == (3, H, W)
    np.testing.assert_array_equal(stored[:2], images["max"])  # originals untouched
    expected = REGISTRY["gaussian_blur"].apply(images["max"][1], {"sigma": 2})
    np.testing.assert_allclose(stored[2], expected, rtol=1e-6)
    assert session.dataset.metadata["channel_names"][-1] == result.channel_name


def test_operation_and_parameters_are_recorded(tmp_path):
    path = tmp_path / "d.h5"
    _dataset(path)
    uc, session, repo = _uc(path)

    result = uc.execute("GFP", [("median", {"radius": 1}), "find_edges"])

    records = parse_provenance(DatasetStore(path).metadata[PROVENANCE_METADATA_KEY])
    record = records[result.channel_name]
    assert record["source"] == "GFP" and record["source_kind"] == "channel"
    assert record["steps"] == [
        {"op": "median", "params": {"radius": 1.0}},
        {"op": "find_edges", "params": {}},
    ]
    assert record["created_at"] == CLOCK
    assert result.record == record
    assert session.dataset.metadata[PROVENANCE_METADATA_KEY] == DatasetStore(path).metadata[
        PROVENANCE_METADATA_KEY
    ]


def test_record_reproduces_the_channel(tmp_path):
    path = tmp_path / "d.h5"
    _dataset(path)
    uc, _session, _repo = _uc(path)
    first = uc.execute("GFP", [("unsharp_mask", {"sigma": 1.5, "weight": 0.4})])

    record = parse_provenance(DatasetStore(path).metadata[PROVENANCE_METADATA_KEY])[
        first.channel_name
    ]
    again = uc.execute(record["source"], steps_from_record(record), name="replayed")

    stored = _projection(path, "max")
    names = DatasetStore(path).metadata["channel_names"]
    np.testing.assert_array_equal(
        stored[names.index(first.channel_name)], stored[names.index(again.channel_name)]
    )


def test_each_projection_is_processed_from_its_own_source(tmp_path):
    path = tmp_path / "d.h5"
    images = _dataset(path, projections=("max", "mean"))
    uc, _session, _repo = _uc(path)

    uc.execute("DAPI", [("multiply", {"value": 2})])

    for name in ("max", "mean"):
        stored = _projection(path, name)
        np.testing.assert_array_equal(stored[:2], images[name])
        np.testing.assert_allclose(stored[2], images[name][0] * 2)


def test_name_collision_is_refused_and_dataset_unchanged(tmp_path):
    path = tmp_path / "d.h5"
    images = _dataset(path)
    uc, _session, _repo = _uc(path)
    with pytest.raises(ProcessChannelError, match="already exists"):
        uc.execute("GFP", ["smooth"], name="DAPI")
    uc.execute("GFP", ["smooth"])
    with pytest.raises(ProcessChannelError, match="already exists"):
        uc.execute("GFP", ["smooth"])
    assert DatasetStore(path).metadata["n_channels"] == 3
    np.testing.assert_array_equal(_projection(path, "max")[:2], images["max"])


def test_bad_parameter_or_source_leaves_dataset_unchanged(tmp_path):
    path = tmp_path / "d.h5"
    images = _dataset(path)
    uc, _session, _repo = _uc(path)
    with pytest.raises(ValueError, match="sigma"):
        uc.execute("GFP", [("gaussian_blur", {"sigma": -1})])
    with pytest.raises(NoChannelError):
        uc.execute("RFP", ["smooth"])
    with pytest.raises(NoMaskError):
        uc.execute("nuclei", ["erode"], source_kind="mask")
    store = DatasetStore(path)
    assert store.metadata["channel_names"] == ["DAPI", "GFP"]
    assert PROVENANCE_METADATA_KEY not in store.metadata
    np.testing.assert_array_equal(_projection(path, "max"), images["max"])


def test_error_inside_an_operation_writes_nothing(tmp_path, monkeypatch):
    path = tmp_path / "d.h5"
    images = _dataset(path, projections=("max", "mean"))
    uc, _session, _repo = _uc(path)
    calls = {"n": 0}
    original = REGISTRY["smooth"].fn

    def flaky(image):
        calls["n"] += 1
        if calls["n"] == 2:  # fails on the second projection
            raise RuntimeError("boom")
        return original(image)

    monkeypatch.setitem(REGISTRY, "smooth", dataclasses.replace(REGISTRY["smooth"], fn=flaky))
    with pytest.raises(RuntimeError, match="boom"):
        uc.execute("GFP", ["smooth"])
    for name in ("max", "mean"):
        np.testing.assert_array_equal(_projection(path, name), images[name])
    assert DatasetStore(path).metadata["n_channels"] == 2


def test_second_image_from_another_channel(tmp_path):
    path = tmp_path / "d.h5"
    images = _dataset(path)
    uc, _session, _repo = _uc(path)

    result = uc.execute(
        "GFP", [("image_calculator", {"operation": "subtract"})], operand="DAPI"
    )

    assert result.channel_name == "GFP · Image Calculator operation=subtract"
    np.testing.assert_allclose(_projection(path, "max")[2], images["max"][1] - images["max"][0])
    record = parse_provenance(DatasetStore(path).metadata[PROVENANCE_METADATA_KEY])[
        result.channel_name
    ]
    assert record["operand"] == "DAPI" and record["operand_kind"] == "channel"


def test_second_image_is_required_or_refused(tmp_path):
    path = tmp_path / "d.h5"
    _dataset(path)
    uc, _session, _repo = _uc(path)
    with pytest.raises(ProcessChannelError, match="second image"):
        uc.execute("GFP", ["image_calculator"])
    with pytest.raises(ProcessChannelError, match="takes a second image"):
        uc.execute("GFP", ["smooth"], operand="DAPI")


def test_mask_source_runs_binary_operations(tmp_path):
    path = tmp_path / "d.h5"
    _dataset(path)
    uc, _session, repo = _uc(path)
    mask = np.zeros((H, W), np.uint8)
    mask[4:11, 5:12] = 1
    repo.write_mask(uc._session.dataset, "cells", mask)

    result = uc.execute("cells", ["erode"], source_kind="mask")

    assert result.channel_name == "cells · Erode iterations=1 count=1"
    expected = np.zeros((H, W), np.float32)
    expected[5:10, 6:11] = 255
    np.testing.assert_array_equal(_projection(path, "max")[2], expected)
    assert DatasetStore(path).read_mask("cells").sum() == mask.sum()  # mask untouched


def test_three_d_filter_on_a_time_lapse_channel(tmp_path):
    path = tmp_path / "t.h5"
    images = _dataset(path, n_t=4)
    uc, _session, _repo = _uc(path)

    result = uc.execute("GFP", [("mean_3d", {"x_radius": 1, "y_radius": 1, "z_radius": 1})])

    stored = _projection(path, "max")
    assert stored.shape == (4, 3, H, W)
    np.testing.assert_array_equal(stored[:, :2], images["max"])
    expected = REGISTRY["mean_3d"].apply(
        images["max"][:, 1], {"x_radius": 1, "y_radius": 1, "z_radius": 1}
    )
    np.testing.assert_allclose(stored[:, 2], expected, rtol=1e-6)
    assert result.channel_names == ["DAPI", "GFP", result.channel_name]


def test_plane_filter_on_a_time_lapse_channel_runs_per_frame(tmp_path):
    path = tmp_path / "t.h5"
    images = _dataset(path, n_t=3)
    uc, _session, _repo = _uc(path)
    uc.execute("DAPI", ["smooth"])
    stored = _projection(path, "max")
    for t in range(3):
        np.testing.assert_allclose(
            stored[t, 2], REGISTRY["smooth"].apply(images["max"][t, 0]), rtol=1e-6
        )


def test_three_d_filter_on_a_single_timepoint_dataset_is_refused(tmp_path):
    path = tmp_path / "d.h5"
    _dataset(path)
    uc, _session, _repo = _uc(path)
    with pytest.raises(ProcessChannelError, match="need a stack"):
        uc.execute("GFP", ["median_3d"])


def test_channel_survives_reopening(tmp_path):
    path = tmp_path / "d.h5"
    _dataset(path)
    uc, _session, _repo = _uc(path)
    result = uc.execute("GFP", [("subtract_background", {"radius": 5})])
    reopened = Hdf5DatasetRepository().open(path)
    assert reopened.metadata["channel_names"][-1] == result.channel_name
