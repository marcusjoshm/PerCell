"""The Process tab: a FIJI-style Process menu in the launcher, built from the registry.

Covers the sidebar placement (between Segmentation and Analysis), the panel's
sections and buttons (one per registry entry, grouped by menu group), the
parameter dialog generated from each operation's params, and runs end to end
from the panel that write a new channel into a real ``.h5`` dataset.
"""

from __future__ import annotations

import numpy as np
import pytest
from qtpy.QtCore import Qt
from qtpy.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDoubleSpinBox,
    QPlainTextEdit,
    QSpinBox,
)

from percell4.adapters.hdf5_store import Hdf5DatasetRepository
from percell4.application.session import Session
from percell4.domain.image.process import (
    GROUPS,
    PROVENANCE_METADATA_KEY,
    REGISTRY,
    operations_in_group,
    parse_provenance,
)
from percell4.interfaces.gui.main_window import LauncherWindow
from percell4.interfaces.gui.task_panels.process_panel import (
    ProcessOperationDialog,
    ProcessPanel,
    ProcessRequest,
)
from percell4.model import CellDataModel
from percell4.store import DatasetStore

H, W = 12, 16
SIDEBAR = [
    "I/O",
    "Viewer",
    "Segmentation",
    "Process",
    "Analysis",
    "FLIM",
    "Workflows",
    "Batch Tools",
    "Data",
    "Advanced",
]


def _dataset(path, *, n_t=None, masks=()):
    """A two-channel dataset (DAPI, GFP), optionally time-lapse, with masks."""
    rng = np.random.default_rng(0)
    shape = (2, H, W) if n_t is None else (n_t, 2, H, W)
    images = (rng.random(shape) * 100 + 1).astype(np.float32)
    store = DatasetStore(path)
    meta = {"channel_names": ["DAPI", "GFP"], "n_channels": 2}
    if n_t:
        meta["n_timepoints"] = n_t
    store.create(metadata=meta)
    store.write_projection("max", images, dims=(["T"] if n_t else []) + ["C", "H", "W"])
    for name in masks:
        mask = np.zeros((H, W), dtype=np.uint8)
        mask[3:8, 4:10] = 1
        store.write_mask(name, mask)
    return images


class _FakeViewer:
    def __init__(self) -> None:
        self.added: list[tuple[str, tuple[int, ...]]] = []

    def add_image(self, data, name: str, **_kwargs) -> None:
        self.added.append((name, np.asarray(data).shape))


def _panel(qtbot, path=None, *, viewer=None):
    session = Session()
    repo = Hdf5DatasetRepository()
    if path is not None:
        session.set_dataset(repo.open(path))
    statuses: list[str] = []
    panel = ProcessPanel(
        CellDataModel(session=session),
        get_repo=lambda: repo,
        get_viewer_window=lambda: viewer,
        show_status=statuses.append,
    )
    qtbot.addWidget(panel)
    return panel, session, repo, statuses


def _launcher(qtbot) -> LauncherWindow:
    launcher = LauncherWindow(CellDataModel(session=Session()))
    qtbot.addWidget(launcher)
    return launcher


# ── Sidebar placement ─────────────────────────────────────────


def test_process_tab_sits_between_segmentation_and_analysis(qtbot):
    launcher = _launcher(qtbot)
    names = [b.text() for b in launcher._sidebar_buttons]
    assert names == SIDEBAR
    assert names.index("Process") == names.index("Segmentation") + 1
    assert names.index("Analysis") == names.index("Process") + 1


def test_process_tab_shows_the_process_panel(qtbot):
    launcher = _launcher(qtbot)
    index = [b.text() for b in launcher._sidebar_buttons].index("Process")
    launcher._on_sidebar_click(index)
    page = launcher._content_stack.currentWidget()
    # Panels are wrapped in a scroll area unless they manage their own scroll.
    assert page.widget() is launcher._process_panel
    assert isinstance(launcher._process_panel, ProcessPanel)
    assert launcher._sidebar_buttons[index].isChecked()


def test_batch_tools_still_resolves_its_own_index(qtbot):
    launcher = _launcher(qtbot)
    names = [b.text() for b in launcher._sidebar_buttons]
    assert launcher._batch_tools_index == names.index("Batch Tools")


# ── Built from the registry ───────────────────────────────────


def test_one_section_per_menu_group_in_fiji_order(qtbot):
    panel, *_ = _panel(qtbot)
    assert list(panel.sections) == list(GROUPS)
    assert panel.sections["Process"].is_expanded()
    assert not panel.sections["Filters"].is_expanded()


def test_every_registered_operation_has_a_button_in_its_group(qtbot):
    panel, *_ = _panel(qtbot)
    seen = 0
    for group, section in panel.sections.items():
        grid = section.grid
        labels = [grid.itemAt(i).widget().text() for i in range(grid.count())]
        assert labels == [op.display_name for op in operations_in_group(group)]
        seen += len(labels)
    assert seen == len(REGISTRY) == 69
    blur = panel.operation_button("gaussian_blur")
    assert blur.text() == "Gaussian Blur..."
    assert REGISTRY["gaussian_blur"].description in blur.toolTip()


def test_section_header_folds_its_buttons(qtbot):
    panel, *_ = _panel(qtbot)
    section = panel.sections["Noise"]
    assert section.body.isHidden()
    section.header.click()
    assert section.is_expanded() and not section.body.isHidden()
    section.header.click()
    assert section.body.isHidden()


def test_buttons_wait_for_a_dataset(qtbot, tmp_path):
    panel, session, repo, _ = _panel(qtbot)
    assert not panel.operation_button("smooth").isEnabled()
    path = tmp_path / "d.h5"
    _dataset(path)
    session.set_dataset(repo.open(path))
    assert panel.operation_button("smooth").isEnabled()


def test_3d_filters_need_a_stack(qtbot, tmp_path):
    single = tmp_path / "single.h5"
    _dataset(single)
    panel, session, repo, statuses = _panel(qtbot, single)
    button = panel.operation_button("gaussian_blur_3d")
    assert not button.isEnabled()
    assert "single timepoint" in button.toolTip()
    panel.open_operation("gaussian_blur_3d")
    assert "time-lapse" in statuses[-1]

    stack = tmp_path / "stack.h5"
    _dataset(stack, n_t=3)
    session.set_dataset(repo.open(stack))
    assert button.isEnabled()


# ── The parameter dialog ──────────────────────────────────────


def _dialog(qtbot, key, **kwargs):
    kwargs.setdefault("channel_names", ["DAPI", "GFP"])
    dialog = ProcessOperationDialog(REGISTRY[key], **kwargs)
    qtbot.addWidget(dialog)
    return dialog


def test_dialog_widgets_follow_the_param_kinds(qtbot):
    dialog = _dialog(qtbot, "subtract_background")
    radius = dialog.param_widget("radius")
    assert isinstance(radius, QDoubleSpinBox)
    assert (radius.minimum(), radius.maximum(), radius.value()) == (0.0, 1000.0, 50.0)
    assert isinstance(dialog.param_widget("light_background"), QCheckBox)
    assert dialog.params() == REGISTRY["subtract_background"].defaults()

    clahe = _dialog(qtbot, "enhance_local_contrast")
    blocksize = clahe.param_widget("blocksize")
    assert isinstance(blocksize, QSpinBox)
    assert (blocksize.minimum(), blocksize.maximum(), blocksize.value()) == (3, 4096, 127)

    morph = _dialog(qtbot, "gray_morphology")
    element = morph.param_widget("element")
    assert isinstance(element, QComboBox)
    assert [element.itemText(i) for i in range(element.count())] == [
        "circle", "square", "cross",
    ]

    convolve = _dialog(qtbot, "convolve")
    assert isinstance(convolve.param_widget("kernel"), QPlainTextEdit)
    assert convolve.params()["kernel"] == REGISTRY["convolve"].param("kernel").default


def test_dialog_tooltips_carry_the_param_help(qtbot):
    dialog = _dialog(qtbot, "gaussian_blur")
    param = REGISTRY["gaussian_blur"].param("sigma")
    assert dialog.param_widget("sigma").toolTip() == (param.help or param.label)


def test_name_follows_the_parameters_until_edited(qtbot):
    dialog = _dialog(qtbot, "gaussian_blur", default_source="GFP")
    assert dialog._name_edit.text() == "GFP · Gaussian Blur sigma=2"
    dialog.param_widget("sigma").setValue(3.5)
    assert dialog._name_edit.text() == "GFP · Gaussian Blur sigma=3.5"
    qtbot.keyClicks(dialog._name_edit, " mine")
    dialog.param_widget("sigma").setValue(1.0)
    assert dialog._name_edit.text() == "GFP · Gaussian Blur sigma=3.5 mine"
    request = dialog.request()
    assert request == ProcessRequest(
        op="gaussian_blur",
        params={"sigma": 1.0},
        source="GFP",
        name="GFP · Gaussian Blur sigma=3.5 mine",
    )


def test_second_image_picker_only_where_needed(qtbot):
    calc = _dialog(qtbot, "image_calculator", mask_names=["cells"])
    assert calc._operand_combo is not None
    # starts on an image other than the source
    assert calc._operand_combo.currentText() != calc._source_combo.currentText()
    request = calc.request()
    assert (request.operand, request.operand_kind) == ("GFP", "channel")
    assert _dialog(qtbot, "gaussian_blur")._operand_combo is None


def test_binary_operations_also_list_masks(qtbot):
    erode = _dialog(qtbot, "erode", mask_names=["cells"])
    items = [erode._source_combo.itemText(i) for i in range(erode._source_combo.count())]
    assert items == ["DAPI", "GFP", "cells (mask)"]
    erode._source_combo.setCurrentIndex(2)
    request = erode.request()
    assert (request.source, request.source_kind) == ("cells", "mask")

    blur = _dialog(qtbot, "gaussian_blur", mask_names=["cells"])
    assert blur._source_combo.count() == 2


def test_a_bad_kernel_is_reported_not_run(qtbot):
    dialog = _dialog(qtbot, "convolve")
    dialog.param_widget("kernel").setPlainText("1 2\n3 4")  # even sides
    with pytest.raises(ValueError, match="odd"):
        dialog.request()
    dialog._on_accept()
    assert dialog.result() != QDialog.Accepted
    assert "odd" in dialog._error_label.text()


# ── End to end: a run writes a new channel ────────────────────


def test_run_from_the_panel_writes_a_new_channel(qtbot, tmp_path, monkeypatch):
    """Click Gaussian Blur, set sigma in its dialog, Run: a new channel is saved."""
    path = tmp_path / "d.h5"
    images = _dataset(path)
    viewer = _FakeViewer()
    panel, session, _repo, statuses = _panel(qtbot, path, viewer=viewer)
    channel_events: list[str] = []
    from percell4.application.session import Event

    session.subscribe(Event.CHANNEL_LIST_CHANGED, lambda *_: channel_events.append("x"))

    def _accept_with_sigma_3(dialog):
        dialog._source_combo.setCurrentText("GFP")
        dialog.param_widget("sigma").setValue(3.0)
        return QDialog.Accepted

    monkeypatch.setattr(ProcessOperationDialog, "exec_", _accept_with_sigma_3)
    panel.sections["Filters"].header.click()
    with qtbot.waitSignal(panel.operation_finished, timeout=20000) as blocker:
        qtbot.mouseClick(panel.operation_button("gaussian_blur"), Qt.LeftButton)

    name = "GFP · Gaussian Blur sigma=3"
    assert blocker.args[0].channel_name == name
    store = DatasetStore(path)
    assert store.metadata["channel_names"] == ["DAPI", "GFP", name]
    stored = store.read_array("projections/max")
    np.testing.assert_array_equal(stored[:2], images)  # originals untouched
    expected = REGISTRY["gaussian_blur"].apply(images[1], {"sigma": 3.0})
    np.testing.assert_allclose(stored[2], expected, rtol=1e-6)
    record = parse_provenance(store.metadata[PROVENANCE_METADATA_KEY])[name]
    assert record["steps"] == [{"op": "gaussian_blur", "params": {"sigma": 3.0}}]
    # Session and viewer refreshed on the GUI thread.
    assert session.dataset.metadata["channel_names"][-1] == name
    assert channel_events
    assert viewer.added == [(name, (H, W))]
    assert statuses[-1] == f"Process: Added channel {name!r}"
    assert panel.operation_button("gaussian_blur").isEnabled()


def test_run_from_the_launchers_process_tab(qtbot, tmp_path):
    path = tmp_path / "d.h5"
    _dataset(path, masks=("cells",))
    launcher = _launcher(qtbot)
    session = launcher.data_model.session
    session.set_dataset(launcher._repo.open(path))
    panel = launcher._process_panel
    with qtbot.waitSignal(panel.operation_finished, timeout=20000):
        panel.run_operation(
            ProcessRequest(op="erode", params={"iterations": 1, "count": 1},
                           source="cells", source_kind="mask")
        )
    assert DatasetStore(path).metadata["channel_names"][-1] == "cells · Erode iterations=1 count=1"
    assert launcher.statusBar().currentMessage().startswith("Process: Added channel")


def test_3d_run_on_a_stack_shows_the_whole_stack(qtbot, tmp_path):
    path = tmp_path / "stack.h5"
    _dataset(path, n_t=3)
    viewer = _FakeViewer()
    panel, *_ = _panel(qtbot, path, viewer=viewer)
    with qtbot.waitSignal(panel.operation_finished, timeout=20000):
        panel.run_operation(ProcessRequest(op="mean_3d", source="DAPI", name="DAPI mean3d"))
    assert DatasetStore(path).read_array("projections/max").shape == (3, 3, H, W)
    assert viewer.added == [("DAPI mean3d", (3, H, W))]


def test_a_failed_run_reports_the_use_case_message(qtbot, tmp_path):
    path = tmp_path / "d.h5"
    _dataset(path)
    panel, session, _repo, statuses = _panel(qtbot, path)
    with qtbot.waitSignal(panel.operation_failed, timeout=20000) as blocker:
        panel.run_operation(ProcessRequest(op="smooth", source="GFP", name="DAPI"))
    assert "already exists" in blocker.args[0]
    assert statuses[-1].startswith("Process error:")
    assert DatasetStore(path).metadata["channel_names"] == ["DAPI", "GFP"]
    assert panel.operation_button("smooth").isEnabled()
