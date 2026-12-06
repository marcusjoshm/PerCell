"""A file's Z or T axis read as channels: AxisMap, AxisPlanes, schemes and readers.

The pure rules behind "unlabelled layers become channels" (Joshua,
2026-12-05). The native TIFF path is covered end to end in
``tests/test_adapters/test_unlabelled_planes.py``.
"""

from __future__ import annotations

import itertools
import json
from pathlib import Path

import numpy as np
import pytest
from tests.fakes.fake_image_reader import FakeImageReader, apply_axes, probe_for

from percell4.adapters.bioformats_host import _axis_planes
from percell4.adapters.importer import import_infile_dataset
from percell4.domain.errors import ImportSchemeError
from percell4.domain.io import scheme_json
from percell4.domain.io.infile import (
    AXIS_ASSUMED,
    AXIS_METADATA,
    AxisMap,
    AxisPlanes,
    FileProbe,
    ImportSource,
    SeriesProbe,
    apply_axis_map,
    confirm_source,
    default_axis_map,
    reassign_axes,
    suggest_scheme,
)
from percell4.store import DatasetStore

ALL_MAPS = [
    AxisMap(z=z, t=t) for z, t in itertools.permutations(("Z", "T", "C"), 2)
]


# ── AxisMap ───────────────────────────────────────────────────────────


def test_axis_map_accepts_the_channel_role() -> None:
    assert AxisMap(z="C").channel_axis == "Z"
    assert AxisMap(t="C").channel_axis == "T"
    assert AxisMap(z="C", t="Z").channel_axis == "Z"
    assert AxisMap().channel_axis is None
    assert not AxisMap(z="C").is_identity


@pytest.mark.parametrize("z,t", [("C", "C"), ("Z", "Z"), ("X", "T"), ("Z", "Y")])
def test_axis_map_refuses_repeated_or_unknown_roles(z, t) -> None:
    with pytest.raises(ValueError):
        AxisMap(z=z, t=t)


# ── AxisPlanes: sizes and the file plane behind each effective plane ──


@pytest.mark.parametrize("axis_map", ALL_MAPS, ids=lambda m: f"Z{m.z}-T{m.t}")
def test_axis_planes_matches_the_reference_rearrangement(axis_map) -> None:
    array = np.arange(2 * 3 * 4 * 1 * 1).reshape(2, 3, 4, 1, 1)  # T, C, Z
    expected = apply_axes(array, axis_map)
    planes = AxisPlanes(axis_map, file_t=2, file_c=3, file_z=4)

    assert (planes.size_t, planes.size_c, planes.size_z) == expected.shape[:3]
    for t, c, z in itertools.product(*(range(n) for n in expected.shape[:3])):
        ft, fc, fz = planes.file_tcz(t, c, z)
        assert array[ft, fc, fz, 0, 0] == expected[t, c, z, 0, 0]


@pytest.mark.parametrize("axis_map", ALL_MAPS, ids=lambda m: f"Z{m.z}-T{m.t}")
def test_bioformats_host_maps_planes_like_the_domain(axis_map) -> None:
    """The host may not import the domain, so it mirrors AxisPlanes."""
    request = {"axis_map": {"Z": axis_map.z, "T": axis_map.t}}
    n_t, n_c, n_z, locate = _axis_planes(request, size_z=4, size_c=3, size_t=2)
    planes = AxisPlanes(axis_map, file_t=2, file_c=3, file_z=4)

    assert (n_t, n_c, n_z) == (planes.size_t, planes.size_c, planes.size_z)
    for t, c, z in itertools.product(range(n_t), range(n_c), range(n_z)):
        ft, fc, fz = planes.file_tcz(t, c, z)
        assert locate(t, c, z) == (fz, fc, ft)  # the host reads (z, c, t)


def test_bioformats_host_still_reads_the_old_swap_flag() -> None:
    n_t, n_c, n_z, locate = _axis_planes({"swap_zt": True}, size_z=4, size_c=1, size_t=2)
    assert (n_t, n_c, n_z) == (4, 1, 2)
    assert locate(3, 0, 1) == (3, 0, 1)


# ── series sizes and the default map ──────────────────────────────────


def _series(**kw) -> SeriesProbe:
    return SeriesProbe(index=0, size_y=8, size_x=8, **kw)


def test_apply_axis_map_reads_z_as_channels() -> None:
    raw = _series(size_c=1, size_z=7, physical_z_um=0.5)

    eff = apply_axis_map(raw, AxisMap(z="C"))

    assert (eff.size_t, eff.channel_count, eff.size_z) == (1, 7, 1)
    assert eff.physical_z_um is None


def test_apply_axis_map_expands_metadata_names() -> None:
    raw = _series(size_c=2, size_t=3, channel_names=("GFP", ""))

    eff = apply_axis_map(raw, AxisMap(t="C"))

    assert eff.channel_count == 6
    assert eff.channel_names == ("GFP_t0", "GFP_t1", "GFP_t2", "C1_t0", "C1_t1", "C1_t2")


@pytest.mark.parametrize(
    "series,expected",
    [
        (_series(size_z=7, axis_source=AXIS_ASSUMED), AxisMap(z="C")),
        (_series(size_t=7, axis_source=AXIS_ASSUMED), AxisMap(t="C")),
        (_series(size_z=7, axis_source=AXIS_METADATA), AxisMap()),
        (_series(size_t=7, axis_source="named"), AxisMap()),
    ],
)
def test_default_axis_map_reads_only_assumed_axes_as_channels(series, expected) -> None:
    assert default_axis_map(series) == expected


def test_labelled_z_and_t_files_are_unchanged_by_suggest_scheme() -> None:
    probes = [
        FileProbe(Path(f"/d/{n}.lif"), series=(s,), used_files=(Path(f"/d/{n}.lif"),))
        for n, s in (
            ("z", _series(size_c=2, size_z=5, physical_z_um=0.3)),
            ("t", _series(size_c=2, size_t=5)),
        )
    ]

    zs, ts = suggest_scheme(probes).sources

    for src in (zs, ts):
        assert src.axis_map == AxisMap()
        assert src.channel_indices == (0, 1)
        assert src.stored_channel_names == ()
    assert zs.effective.size_z == 5 and ts.effective.size_t == 5


def test_reassign_axes_selects_every_new_channel_only_when_the_count_changes() -> None:
    src = ImportSource(
        path=Path("/d/a.tif"),
        channel_indices=(1,),
        series=_series(size_c=2, size_z=3, size_t=4),
    )

    swapped = reassign_axes(src, AxisMap(z="T", t="Z"))
    as_channels = reassign_axes(src, AxisMap(z="C"))
    back = reassign_axes(as_channels, AxisMap())

    assert swapped.channel_indices == (1,)
    assert as_channels.channel_indices == tuple(range(6))
    assert as_channels.stored_channel_names == (
        "C0_z0", "C0_z1", "C0_z2", "C1_z0", "C1_z1", "C1_z2"
    )
    assert back.channel_indices == (0, 1)
    assert back.stored_channel_names == ()


def test_z_counts_follow_the_axis_map() -> None:
    """Planes read as channels are no z-stack, so no z-count warning."""
    probes = [
        FileProbe(Path("/d/a.tif"), series=(_series(size_z=7, axis_source=AXIS_ASSUMED),),
                  used_files=(Path("/d/a.tif"),)),
        FileProbe(Path("/d/b.tif"), series=(_series(size_z=5, axis_source=AXIS_ASSUMED),),
                  used_files=(Path("/d/b.tif"),)),
    ]
    scheme = suggest_scheme(probes)
    assert not any("z-count" in w for w in scheme.warnings)


# ── Bio-Formats-style assumed axes (pages in T) through a fake reader ─


def test_assumed_time_pages_import_as_channels(tmp_path) -> None:
    path = tmp_path / "plain.tif"
    path.write_bytes(b"x")
    stack = np.random.default_rng(0).integers(0, 999, (7, 1, 1, 6, 5)).astype(np.uint16)
    probe = probe_for(path, stack, axis_source=AXIS_ASSUMED, format_name="Tagged Image File Format")
    st = path.stat()
    probe = probe.__class__(**{**probe.__dict__, "size_bytes": st.st_size,
                               "mtime_ns": st.st_mtime_ns})
    reader = FakeImageReader([probe], arrays={(path, 0): stack})

    (source,) = suggest_scheme([probe]).sources
    assert source.axis_map == AxisMap(t="C")
    import_infile_dataset(confirm_source(source), tmp_path / "plain.h5", reader)

    store = DatasetStore(tmp_path / "plain.h5")
    assert list(store.metadata["channel_names"]) == [f"C{i}" for i in range(7)]
    assert store.metadata["n_timepoints"] == 1
    np.testing.assert_array_equal(
        store.read_array("intensity"), stack[:, 0, 0].astype(np.float32)
    )


# ── scheme JSON ───────────────────────────────────────────────────────


def _assumed_scheme():
    probe = FileProbe(
        Path("/d/pages.tif"),
        size_bytes=1,
        mtime_ns=2,
        format_name="Tagged Image File Format",
        series=(_series(size_z=7, axis_source=AXIS_ASSUMED),),
        used_files=(Path("/d/pages.tif"),),
    )
    return suggest_scheme([probe])


def test_scheme_round_trip_keeps_the_channel_role() -> None:
    scheme = _assumed_scheme()
    data = scheme_json.to_dict(scheme)

    assert data["sources"][0]["axis_map"] == {"Z": "C", "T": "T"}
    assert data["sources"][0]["channel_indices"] == list(range(7))
    loaded = scheme_json.loads(scheme_json.dumps(scheme))
    assert loaded == scheme
    assert loaded.sources[0].effective.channel_count == 7


def test_hand_edited_scheme_reassigns_z_to_channels() -> None:
    probe = FileProbe(
        Path("/d/z.lif"),
        series=(_series(size_c=1, size_z=7, physical_z_um=0.5),),
        used_files=(Path("/d/z.lif"),),
    )
    data = scheme_json.to_dict(suggest_scheme([probe]))
    assert data["sources"][0]["axis_map"] == {"Z": "Z", "T": "T"}
    data["sources"][0]["axis_map"] = {"Z": "C", "T": "T"}
    data["sources"][0]["channel_indices"] = []  # every channel

    (src,) = scheme_json.from_dict(data).sources

    assert src.channel_indices == tuple(range(7))
    assert src.effective.size_z == 1
    assert src.stored_channel_names == tuple(f"C{i}" for i in range(7))


def test_out_of_range_channel_index_is_refused() -> None:
    data = scheme_json.to_dict(_assumed_scheme())
    data["sources"][0]["axis_map"] = {"Z": "Z", "T": "T"}  # one channel again

    with pytest.raises(ImportSchemeError, match="out of range"):
        scheme_json.from_dict(data)


def test_bad_axis_role_is_refused() -> None:
    data = scheme_json.to_dict(_assumed_scheme())
    data["sources"][0]["axis_map"] = {"Z": "C", "T": "C"}

    with pytest.raises(ImportSchemeError, match="axis_map"):
        scheme_json.from_dict(data)


def test_old_scheme_file_loads_unchanged() -> None:
    """A scheme written before the channel role: Z/T only, assumed source as a Z-stack."""
    old = {
        "version": 1,
        "z_method": "mip",
        "sources": [
            {
                "path": "/d/pages.tif",
                "series_index": 0,
                "axis_map": {"Z": "Z", "T": "T"},
                "channel_indices": [0],
                "output_name": "pages",
                "expected_size": 1,
                "expected_mtime_ns": 2,
                "needs_confirmation": "",
                "included": True,
                "series": {
                    "index": 0, "size_t": 1, "size_c": 1, "size_z": 7,
                    "size_y": 8, "size_x": 8, "axis_source": "assumed",
                },
            },
            {"path": "/d/swapped.lif", "axis_map": {"Z": "T", "T": "Z"},
             "output_name": "swapped"},
        ],
    }

    scheme = scheme_json.loads(json.dumps(old))

    pages, swapped = scheme.sources
    assert pages.axis_map == AxisMap()
    assert (pages.effective.channel_count, pages.effective.size_z) == (1, 7)
    assert pages.channel_indices == (0,)
    assert pages.stored_channel_names == ()
    assert swapped.axis_map == AxisMap(z="T", t="Z")
    assert swapped.series is None and swapped.channel_indices == ()
