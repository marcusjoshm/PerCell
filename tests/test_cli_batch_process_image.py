"""percell-batch-process: any registered Process operation over many datasets."""

from __future__ import annotations

import subprocess
import sys
import tomllib
from pathlib import Path

import numpy as np
import pytest

from percell4.domain.image.process import (
    PROVENANCE_METADATA_KEY,
    REGISTRY,
    parse_provenance,
    resolve_steps,
    run_chain,
)
from percell4.interfaces.cli import batch_process_image
from percell4.store import DatasetStore

H, W = 12, 16
REPO_ROOT = Path(__file__).resolve().parents[1]


def _dataset(path, *, channels=("DAPI", "GFP"), seed=0, masks=()):
    rng = np.random.default_rng(seed)
    images = (rng.random((len(channels), H, W)) * 100 + 1).astype(np.float32)
    store = DatasetStore(path)
    store.create(metadata={"channel_names": list(channels), "n_channels": len(channels)})
    store.write_projection("max", images, dims=["C", "H", "W"])
    for name in masks:
        mask = np.zeros((H, W), dtype=np.uint8)
        mask[2:9, 3:12] = 1
        mask[5, 7] = 0  # a hole
        store.write_mask(name, mask)
    return images


def _names(path):
    return list(DatasetStore(path).metadata["channel_names"])


def _stored(path, index):
    return DatasetStore(path).read_array("projections/max")[index]


# ── Help, --list, --describe ──────────────────────────────────


def test_help_lists_every_operation(capsys):
    with pytest.raises(SystemExit) as exit_info:
        batch_process_image.main(["--help"])
    assert exit_info.value.code == 0
    out = capsys.readouterr().out
    assert out.startswith("usage: percell-batch-process")
    for key, op in REGISTRY.items():
        assert f"    {key} " in out, key
        assert op.display_name in out
    for group in ("Process:", "Noise:", "Filters:", "Binary:", "Math:", "FFT:", "Morphology:"):
        assert f"  {group}" in out


def test_help_runs_as_a_module():
    """The form the in-app Batch Tools Console uses."""
    proc = subprocess.run(
        [sys.executable, "-m", "percell4.interfaces.cli.batch_process_image", "--help"],
        capture_output=True, text=True, timeout=120, check=False,
    )
    assert proc.returncode == 0, proc.stderr
    assert "gaussian_blur" in proc.stdout and "bandpass_filter" in proc.stdout


def test_registered_as_percell_batch_process():
    scripts = tomllib.loads((REPO_ROOT / "pyproject.toml").read_text())["project"]["scripts"]
    assert scripts["percell-batch-process"] == "percell4.interfaces.cli.batch_process_image:main"
    # batch_process.py stays with percell-batch-cellpose-laptrack.
    laptrack = scripts["percell-batch-cellpose-laptrack"]
    assert laptrack == "percell4.interfaces.cli.batch_process:main"


def test_list_prints_descriptions_without_paths(capsys):
    assert batch_process_image.main(["--list"]) == 0
    out = capsys.readouterr().out
    assert REGISTRY["rof_denoise"].description in out
    assert "gaussian_blur_3d" in out and "[3D stack]" in out
    assert "image_calculator" in out and "second image" in out


def test_describe_shows_parameters_and_defaults(capsys):
    assert batch_process_image.main(["--describe", "bandpass_filter"]) == 0
    out = capsys.readouterr().out
    assert out.startswith("bandpass_filter: Bandpass Filter... (FFT)")
    assert "filter_large (float, default 40.0, range 0..)" in out
    assert "suppress_stripes (choice, default none, one of none, horizontal, vertical)" in out


def test_describe_unknown_operation_is_a_usage_error(capsys):
    assert batch_process_image.main(["--describe", "nope"]) == 2
    assert "unknown operation 'nope'" in capsys.readouterr().err


# ── Runs ──────────────────────────────────────────────────────


def test_one_operation_over_a_folder(tmp_path, capsys):
    a, b = tmp_path / "a.h5", tmp_path / "b.h5"
    images_a = _dataset(a, seed=1)
    _dataset(b, seed=2)

    rc = batch_process_image.main(
        [str(tmp_path), "--channel", "GFP", "--op", "gaussian_blur", "--param", "sigma=2"]
    )

    out = capsys.readouterr().out
    assert rc == 0
    name = "GFP · Gaussian Blur sigma=2"
    assert f"[added]   a.h5: {name}" in out
    assert f"[added]   b.h5: {name}" in out
    assert "2 added, 0 skipped, 0 failed" in out
    assert _names(a) == ["DAPI", "GFP", name]
    expected = REGISTRY["gaussian_blur"].apply(images_a[1], {"sigma": 2.0})
    np.testing.assert_allclose(_stored(a, 2), expected, rtol=1e-6)
    np.testing.assert_array_equal(_stored(a, 1), images_a[1])  # original untouched
    record = parse_provenance(DatasetStore(a).metadata[PROVENANCE_METADATA_KEY])[name]
    assert record["steps"] == [{"op": "gaussian_blur", "params": {"sigma": 2.0}}]


def test_a_chain_applies_params_to_the_preceding_op(tmp_path, capsys):
    path = tmp_path / "a.h5"
    images = _dataset(path)
    rc = batch_process_image.main(
        [str(path), "--channel", "GFP",
         "--op", "median", "--param", "radius=1", "--op", "find_edges"]
    )
    assert rc == 0, capsys.readouterr()
    name = "GFP · Median radius=1 · Find Edges"
    assert _names(path)[-1] == name
    expected = run_chain(images[1], resolve_steps([("median", {"radius": 1}), "find_edges"]))
    np.testing.assert_allclose(_stored(path, 2), expected, rtol=1e-6)


def test_second_image_and_name(tmp_path, capsys):
    path = tmp_path / "a.h5"
    images = _dataset(path)
    rc = batch_process_image.main(
        [str(path), "--channel", "GFP", "--op", "image_calculator",
         "--param", "operation=subtract", "--second-image", "DAPI", "--name", "GFP-DAPI"]
    )
    assert rc == 0, capsys.readouterr()
    assert _names(path)[-1] == "GFP-DAPI"
    np.testing.assert_allclose(_stored(path, 2), images[1] - images[0], rtol=1e-6)


def test_binary_op_on_a_mask_and_a_kernel_on_one_line(tmp_path, capsys):
    path = tmp_path / "a.h5"
    _dataset(path, masks=("cells",))
    assert batch_process_image.main([str(path), "--mask", "cells", "--op", "fill_holes"]) == 0
    filled = _stored(path, 2)
    assert filled[5, 7] == 255 and set(np.unique(filled)) == {0.0, 255.0}

    rc = batch_process_image.main(
        [str(path), "--channel", "DAPI", "--op", "convolve",
         "--param", "kernel=0 0 0; 0 1 0; 0 0 0", "--param", "normalize=false"]
    )
    assert rc == 0, capsys.readouterr()
    np.testing.assert_allclose(_stored(path, 3), _stored(path, 0), rtol=1e-6)


def test_missing_channel_and_taken_name_are_skipped_and_the_batch_continues(tmp_path, capsys):
    ok, no_gfp, taken = tmp_path / "a_ok.h5", tmp_path / "b_nogfp.h5", tmp_path / "c_taken.h5"
    _dataset(ok)
    _dataset(no_gfp, channels=("DAPI", "RFP"))
    _dataset(taken, channels=("GFP", "GFP · Smooth"))

    rc = batch_process_image.main([str(tmp_path), "--channel", "GFP", "--op", "smooth"])

    out = capsys.readouterr().out
    assert rc == 0
    assert "[added]   a_ok.h5: GFP · Smooth" in out
    assert "[skipped] b_nogfp.h5: This dataset has no channel 'GFP'." in out
    assert "[skipped] c_taken.h5: A channel named 'GFP · Smooth' already exists" in out
    assert "1 added, 2 skipped, 0 failed" in out
    assert _names(no_gfp) == ["DAPI", "RFP"]


def test_nothing_added_exits_1(tmp_path, capsys):
    path = tmp_path / "a.h5"
    _dataset(path)
    assert batch_process_image.main([str(path), "--channel", "Cy5", "--op", "smooth"]) == 1
    assert "0 added, 1 skipped, 0 failed" in capsys.readouterr().out


def test_unreadable_file_is_reported_as_failed(tmp_path, capsys):
    good, bad = tmp_path / "a.h5", tmp_path / "b.h5"
    _dataset(good)
    bad.write_bytes(b"not hdf5")
    assert batch_process_image.main([str(tmp_path), "--channel", "GFP", "--op", "smooth"]) == 0
    out = capsys.readouterr().out
    assert "[failed]  b.h5:" in out and "1 added, 0 skipped, 1 failed" in out


def test_from_record_replays_on_other_datasets(tmp_path, capsys):
    ref, other = tmp_path / "ref.h5", tmp_path / "other.h5"
    _dataset(ref, seed=1)
    images = _dataset(other, seed=2)
    batch_process_image.main(
        [str(ref), "--channel", "GFP", "--op", "subtract_background", "--param", "radius=5"]
    )
    name = "GFP · Subtract Background radius=5"

    rc = batch_process_image.main([str(other), "--from-record", f"{ref}:{name}"])

    assert rc == 0, capsys.readouterr()
    assert _names(other)[-1] == name
    expected = REGISTRY["subtract_background"].apply(images[1], {"radius": 5.0})
    np.testing.assert_allclose(_stored(other, 2), expected, rtol=1e-5)


# ── Usage errors: reported before any dataset is touched ──────


@pytest.mark.parametrize(
    ("argv", "message"),
    [
        (["--channel", "GFP", "--op", "nope"], "unknown operation 'nope'"),
        (["--channel", "GFP", "--op", "median", "--param", "radius=-1"], "radius must be >= 0"),
        (["--channel", "GFP", "--op", "median", "--param", "size=3"], "unknown parameter"),
        (["--channel", "GFP"], "at least one --op"),
        (["--op", "smooth"], "--channel NAME or --mask NAME"),
        (["--channel", "GFP", "--op", "image_calculator"], "needs a second image"),
        (["--channel", "GFP", "--op", "smooth", "--second-image", "DAPI"], "takes a second image"),
        (["--from-record", "nofile.h5:GFP"], "does not exist"),
    ],
)
def test_usage_errors_exit_2_and_write_nothing(tmp_path, capsys, argv, message):
    path = tmp_path / "a.h5"
    _dataset(path)
    assert batch_process_image.main([str(path), *argv]) == 2
    assert message in capsys.readouterr().err
    assert _names(path) == ["DAPI", "GFP"]


def test_param_before_any_op_is_an_argparse_error(capsys):
    with pytest.raises(SystemExit) as exit_info:
        batch_process_image.main(["a.h5", "--param", "sigma=2", "--op", "gaussian_blur"])
    assert exit_info.value.code == 2
    assert "must follow the --op" in capsys.readouterr().err


def test_no_paths_is_a_usage_error(capsys):
    assert batch_process_image.main(["--channel", "GFP", "--op", "smooth"]) == 2
    assert "one or more .h5" in capsys.readouterr().err
