"""The review table's Axes choice: read a file's Z or T layers as channels."""

from __future__ import annotations

from pathlib import Path

from percell4.domain.io.infile import (
    AXIS_ASSUMED,
    AxisMap,
    FileProbe,
    SeriesProbe,
    reassign_axes,
    suggest_scheme,
)
from percell4.gui.infile_review import (
    AXES_AS_READ,
    AXES_SWAPPED,
    AXES_T_AS_C,
    AXES_Z_AS_C,
    InfileReviewTable,
    axes_label,
)


def _scheme(**series_kw):
    path = Path("/d/stack.tif")
    series = SeriesProbe(index=0, size_y=8, size_x=8, **series_kw)
    return suggest_scheme([FileProbe(path, series=(series,), used_files=(path,))])


def _combo_items(table: InfileReviewTable) -> list[str]:
    combo = table.axes_combos[0]
    return [combo.itemText(i) for i in range(combo.count())]


def test_unlabelled_layers_show_as_channels(qtbot):
    table = InfileReviewTable()
    qtbot.addWidget(table)

    table.set_scheme(_scheme(size_z=7, axis_source=AXIS_ASSUMED))

    assert table.axes_combos[0].currentText() == AXES_Z_AS_C
    assert table.cell_text(0, "Dimensions").startswith("T1 · C7 · Z1")
    assert [b.text() for b in table.channel_boxes[0]] == [f"C{i}" for i in range(7)]
    assert "assumed" in table.status_text(0)


def test_labelled_z_stack_can_be_read_as_channels_and_back(qtbot):
    table = InfileReviewTable()
    qtbot.addWidget(table)
    table.set_scheme(_scheme(size_c=1, size_z=7, physical_z_um=0.5))
    assert _combo_items(table) == [AXES_AS_READ, AXES_SWAPPED, AXES_Z_AS_C]
    assert table.cell_text(0, "Dimensions").startswith("T1 · C1 · Z7")

    table.axes_combos[0].setCurrentText(AXES_Z_AS_C)  # signal path

    source = table.scheme().sources[0]
    assert source.axis_map == AxisMap(z="C")
    assert source.channel_indices == tuple(range(7))
    assert table.cell_text(0, "Dimensions").startswith("T1 · C7 · Z1")
    assert table.cell_text(0, "Keep") == "as is (no Z)"
    assert len(table.channel_boxes[0]) == 7
    table.channel_boxes[0][3].setChecked(False)
    assert table.scheme().sources[0].channel_indices == (0, 1, 2, 4, 5, 6)
    assert [s.output_name for s in table.importable_sources()] == ["stack"]

    table.axes_combos[0].setCurrentText(AXES_AS_READ)

    source = table.scheme().sources[0]
    assert source.axis_map == AxisMap() and source.channel_indices == (0,)
    assert len(table.channel_boxes[0]) == 1


def test_time_points_can_be_read_as_channels(qtbot):
    table = InfileReviewTable()
    qtbot.addWidget(table)
    table.set_scheme(_scheme(size_c=2, size_t=3))
    assert AXES_T_AS_C in _combo_items(table) and AXES_Z_AS_C not in _combo_items(table)

    table.axes_combos[0].setCurrentText(AXES_T_AS_C)

    assert [b.text() for b in table.channel_boxes[0]] == [
        "C0_t0", "C0_t1", "C0_t2", "C1_t0", "C1_t1", "C1_t2"
    ]


def test_a_scheme_files_own_map_is_shown(qtbot):
    table = InfileReviewTable()
    qtbot.addWidget(table)
    scheme = _scheme(size_z=3, size_t=4)
    scheme = scheme.replace_source(0, reassign_axes(scheme.sources[0], AxisMap(z="C", t="Z")))
    table.set_scheme(scheme)

    assert table.axes_combos[0].currentText() == axes_label(AxisMap(z="C", t="Z"))
    assert table.cell_text(0, "Dimensions").startswith("T1 · C3 · Z4")
