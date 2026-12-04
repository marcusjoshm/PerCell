"""Chains, result names, provenance records, and the channel-stack helpers."""

from __future__ import annotations

import json

import numpy as np
import pytest

from percell4.domain.image.process import (
    ProcessStep,
    build_record,
    parse_provenance,
    processed_channel_name,
    resolve_steps,
    run_chain,
    step_label,
    steps_from_record,
    with_record,
)
from percell4.domain.io.channel_stack import append_channel, extract_channel


def test_step_forms_are_accepted():
    steps = resolve_steps([
        "smooth",
        ("gaussian_blur", {"sigma": 3}),
        {"op": "median", "params": {"radius": 1}},
        ProcessStep("abs"),
    ])
    assert [s.op.key for s in steps] == ["smooth", "gaussian_blur", "median", "abs"]
    assert steps[1].params == {"sigma": 3.0}


def test_unknown_operation_and_empty_chain_are_refused():
    with pytest.raises(KeyError, match="unknown Process operation"):
        resolve_steps(["sharpen_more"])
    with pytest.raises(ValueError, match="at least one step"):
        resolve_steps([])


def test_chain_feeds_each_output_to_the_next():
    img = np.zeros((9, 9), np.float32)
    img[4, 4] = 255
    steps = resolve_steps(["dilate", "distance_map"])
    out = run_chain(img, steps)
    assert out.dtype == np.float32
    assert out[4, 4] == pytest.approx(2.0)


def test_channel_name_shows_the_key_parameters():
    steps = resolve_steps([("gaussian_blur", {"sigma": 2}), "find_edges"])
    assert processed_channel_name("GFP", steps) == "GFP · Gaussian Blur sigma=2 · Find Edges"
    morph = resolve_steps([("gray_morphology", {"operator": "open", "radius": 3})])
    assert step_label(morph[0]) == "Gray Morphology operator=open element=circle radius=3"
    noise = resolve_steps(["add_noise"])
    assert step_label(noise[0]) == "Add Noise"


def test_provenance_round_trip():
    steps = resolve_steps([("convolve", {"kernel": "0 1 0\n1 1 1\n0 1 0"})])
    record = build_record(source="GFP", source_kind="channel", steps=steps,
                          created_at="2026-12-04T00:00:00+00:00", percell_version="1.0")
    raw = with_record(None, "GFP · Convolve", record)
    stored = parse_provenance(raw)
    assert stored["GFP · Convolve"]["steps"][0]["params"]["kernel"] == [
        [0, 1, 0], [1, 1, 1], [0, 1, 0]
    ]
    replay = resolve_steps(steps_from_record(stored["GFP · Convolve"]))
    assert replay[0].params == steps[0].params
    # Adding a second record keeps the first.
    raw2 = with_record(raw, "other", {"kind": "process", "steps": []})
    assert set(json.loads(raw2)) == {"GFP · Convolve", "other"}


@pytest.mark.parametrize("raw", [None, "", "not json", b"[1, 2]", "42"])
def test_unreadable_provenance_reads_as_empty(raw):
    assert parse_provenance(raw) == {}


def test_extract_and_append_single_timepoint():
    two = np.arange(12, dtype=np.float32).reshape(3, 4)
    stacked, dims = append_channel(two, two + 1, 1)
    assert stacked.shape == (2, 3, 4) and dims == ["C", "H", "W"]
    np.testing.assert_array_equal(extract_channel(stacked, 1, 1), two + 1)
    three, dims = append_channel(stacked, two * 0, 1)
    assert three.shape == (3, 3, 4)
    np.testing.assert_array_equal(three[:2], stacked)
    with pytest.raises(IndexError):
        extract_channel(three, 3, 1)


def test_extract_and_append_time_lapse():
    tchw = np.zeros((4, 2, 3, 5), np.float32)
    tchw[:, 1] = 7
    np.testing.assert_array_equal(extract_channel(tchw, 1, 4), np.full((4, 3, 5), 7))
    out, dims = append_channel(tchw, np.ones((3, 5)), 4)  # 2D repeats over T
    assert out.shape == (4, 3, 3, 5) and dims == ["T", "C", "H", "W"]
    np.testing.assert_array_equal(out[:, 2], 1)
    thw = np.zeros((4, 3, 5), np.float32)
    out, dims = append_channel(thw, np.ones((4, 3, 5)), 4)
    assert out.shape == (4, 2, 3, 5)
    with pytest.raises(ValueError):
        append_channel(thw, np.ones((2, 3, 5)), 4)


def test_append_does_not_modify_its_input():
    base = np.ones((2, 3, 4), np.float32)
    before = base.copy()
    append_channel(base, np.zeros((3, 4)), 1)
    np.testing.assert_array_equal(base, before)
