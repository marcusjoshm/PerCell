"""Process task panel — FIJI's Process menu, built from the operation registry.

One collapsible section per menu group (``GROUPS``: Process, Noise, Filters,
Binary, Math, FFT, Morphology), each operation a button labelled with FIJI's
menu text. Choosing one opens :class:`ProcessOperationDialog`, a parameter
form generated from the operation's :class:`~percell4.domain.image.process.Param`
list, with a source picker, a second-image picker where the operation needs
one, and the new channel's name. **Run** saves the result as a new channel
next to the original through the ``ProcessChannel`` use case, off the GUI
thread, then refreshes the Session's channel list and shows the channel in the
viewer the way Compute Lifetime does.

Nothing here knows an operation by name: adding an entry to the registry adds
a button and its dialog. Receives dependencies via callbacks — no launcher
reference.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np
from qtpy.QtCore import Qt, Signal
from qtpy.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QDoubleSpinBox,
    QFormLayout,
    QFrame,
    QGridLayout,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
    QSizePolicy,
    QSpinBox,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from percell4.application.session import Event
from percell4.domain.image.process import (
    GROUPS,
    REGISTRY,
    Operation,
    Param,
    ProcessStep,
    operations_in_group,
    processed_channel_name,
    resolve_steps,
)
from percell4.gui import theme
from percell4.gui._dialog_utils import cap_to_screen, make_freestanding, wrap_in_scroll
from percell4.model import CellDataModel

#: Buttons per row inside a group section. The launcher's content column is
#: narrow, and FIJI's labels run to "Enhance Local Contrast (CLAHE)".
_BUTTON_COLUMNS = 2

#: Spin-box bounds for parameters the registry leaves open-ended.
_FLOAT_LIMIT = 1e12
_INT_MIN, _INT_MAX = -(2**31), 2**31 - 1

#: Groups shown open when the panel first appears: the menu's top level, the
#: way FIJI's Process menu shows its own entries before its submenus.
_EXPANDED_GROUPS = frozenset({"Process"})


@dataclass(frozen=True)
class ProcessRequest:
    """One run the dialog asks for: an operation, its inputs and its output name."""

    op: str
    params: dict[str, Any] = field(default_factory=dict)
    source: str = ""
    source_kind: str = "channel"
    operand: str | None = None
    operand_kind: str = "channel"
    name: str | None = None


@dataclass(frozen=True)
class _RunOutcome:
    """What the worker hands back to the GUI thread."""

    result: Any  # ProcessChannelResult
    image: np.ndarray | None
    refreshes: list[dict[str, Any]]
    dataset_path: Path


class _DeferredSession:
    """The Session as the worker thread sees it.

    ``ProcessChannel`` refreshes the Session's channel list when it finishes,
    and Session events reach Qt widgets. Run on a worker thread, that would
    touch widgets off the GUI thread, so the worker gets this stand-in: it
    exposes the dataset and records the refresh, which the panel replays on
    the real Session once the worker is done.
    """

    def __init__(self, dataset: Any) -> None:
        self.dataset = dataset
        self.refreshes: list[dict[str, Any]] = []

    def refresh_resource_lists(self, **kwargs: Any) -> None:
        self.refreshes.append(kwargs)


# ── Parameter dialog ─────────────────────────────────────────


def _decimals(param: Param) -> int:
    """Enough decimals to show the default and the bounds exactly (2 to 4)."""
    needed = 2
    for value in (param.default, param.minimum, param.maximum):
        if value is None:
            continue
        text = f"{float(value):.6f}".rstrip("0")
        needed = max(needed, len(text.split(".")[1]) if "." in text else 0)
    return min(needed, 4)


def _kernel_text(kernel: Sequence[Sequence[float]]) -> str:
    return "\n".join(" ".join(f"{v:g}" for v in row) for row in kernel)


class ProcessOperationDialog(QDialog):
    """The parameter form for one Process operation, built from its registry entry.

    ``int`` / ``float`` parameters get spin boxes with the registry's range,
    ``bool`` a check box, ``choice`` a combo box and ``kernel`` a small text
    editor (rows on lines, values separated by spaces or commas). The source
    picker lists the dataset's channels, plus its masks for an operation that
    works on a binary image; a second-image picker appears when the operation
    takes one. The name field follows the parameters until the user edits it.
    """

    def __init__(
        self,
        op: Operation,
        *,
        channel_names: Sequence[str],
        mask_names: Sequence[str] = (),
        default_source: str | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._op = op
        self._getters: dict[str, Callable[[], Any]] = {}
        self._param_widgets: dict[str, QWidget] = {}
        self._name_edited = False
        self.setWindowTitle(op.menu_label)
        self.setModal(True)

        outer = QVBoxLayout(self)
        content = QWidget()
        form = QFormLayout(content)

        if op.description:
            about = QLabel(op.description)
            about.setWordWrap(True)
            about.setStyleSheet(f"color: {theme.TEXT_MUTED};")
            form.addRow(about)

        self._source_combo = QComboBox()
        for name in channel_names:
            self._source_combo.addItem(name, ("channel", name))
        if op.input_kind == "mask":
            for name in mask_names:
                self._source_combo.addItem(f"{name} (mask)", ("mask", name))
        self._source_combo.setToolTip(
            "The image to process. It is never changed: the result is saved "
            "as a new channel."
            + (
                "\nEvery pixel above zero counts as foreground."
                if op.input_kind == "mask"
                else ""
            )
        )
        if default_source is not None:
            # findData cannot match a tuple through QVariant, so look it up.
            for index in range(self._source_combo.count()):
                if self._source_combo.itemData(index) == ("channel", default_source):
                    self._source_combo.setCurrentIndex(index)
                    break
        self._source_combo.currentIndexChanged.connect(self._update_name)
        form.addRow("Source:", self._source_combo)

        self._operand_combo: QComboBox | None = None
        if op.needs_second_image:
            self._operand_combo = QComboBox()
            for name in channel_names:
                self._operand_combo.addItem(name, ("channel", name))
            for name in mask_names:
                self._operand_combo.addItem(f"{name} (mask)", ("mask", name))
            self._operand_combo.setToolTip("The second image this operation combines with.")
            if self._operand_combo.count() > 1 and self._source_combo.count() > 0:
                # Start on an image other than the source: combining a channel
                # with itself is rarely what is meant.
                self._operand_combo.setCurrentIndex(
                    1 if self._source_combo.currentIndex() == 0 else 0
                )
            form.addRow("Second image:", self._operand_combo)

        for param in op.params:
            widget = self._param_widget(param)
            widget.setToolTip(param.help or param.label)
            self._param_widgets[param.name] = widget
            form.addRow(f"{param.label}:", widget)

        self._name_edit = QLineEdit()
        self._name_edit.setToolTip(
            "Name of the new channel. Follows the source and parameters until "
            "you edit it."
        )
        self._name_edit.textEdited.connect(self._on_name_edited)
        form.addRow("New channel:", self._name_edit)

        self._error_label = QLabel("")
        self._error_label.setWordWrap(True)
        self._error_label.setStyleSheet(f"color: {theme.ERROR};")
        self._error_label.setVisible(False)
        form.addRow(self._error_label)

        outer.addWidget(wrap_in_scroll(content))

        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        self._run_button = buttons.button(QDialogButtonBox.Ok)
        self._run_button.setText("Run")
        self._run_button.setEnabled(self._source_combo.count() > 0)
        buttons.accepted.connect(self._on_accept)
        buttons.rejected.connect(self.reject)
        outer.addWidget(buttons)

        self._update_name()
        cap_to_screen(self)
        make_freestanding(self)

    # ── Widgets per parameter kind ──

    def _param_widget(self, param: Param) -> QWidget:
        if param.kind == "int":
            spin = QSpinBox()
            spin.setRange(
                int(param.minimum) if param.minimum is not None else _INT_MIN,
                int(param.maximum) if param.maximum is not None else _INT_MAX,
            )
            spin.setValue(int(param.default))
            spin.valueChanged.connect(self._update_name)
            self._getters[param.name] = spin.value
            return spin
        if param.kind == "float":
            spin = QDoubleSpinBox()
            spin.setDecimals(_decimals(param))
            spin.setRange(
                float(param.minimum) if param.minimum is not None else -_FLOAT_LIMIT,
                float(param.maximum) if param.maximum is not None else _FLOAT_LIMIT,
            )
            spin.setValue(float(param.default))
            spin.valueChanged.connect(self._update_name)
            self._getters[param.name] = spin.value
            return spin
        if param.kind == "bool":
            check = QCheckBox()
            check.setChecked(bool(param.default))
            check.toggled.connect(self._update_name)
            self._getters[param.name] = check.isChecked
            return check
        if param.kind == "choice":
            combo = QComboBox()
            combo.addItems(list(param.choices))
            combo.setCurrentText(str(param.default))
            combo.currentIndexChanged.connect(self._update_name)
            self._getters[param.name] = combo.currentText
            return combo
        # kernel
        editor = QPlainTextEdit()
        editor.setPlainText(_kernel_text(param.default))
        editor.setTabChangesFocus(True)
        editor.setFixedHeight(editor.fontMetrics().lineSpacing() * 7 + 12)
        editor.textChanged.connect(self._update_name)
        self._getters[param.name] = editor.toPlainText
        return editor

    # ── Reading the form ──

    @property
    def operation(self) -> Operation:
        return self._op

    def param_widget(self, name: str) -> QWidget:
        """The widget for parameter ``name`` (for tests and callers that prefill)."""
        return self._param_widgets[name]

    def raw_params(self) -> dict[str, Any]:
        return {name: get() for name, get in self._getters.items()}

    def params(self) -> dict[str, Any]:
        """Every parameter, validated by the registry. ``ValueError`` if one is bad."""
        return self._op.resolve_params(self.raw_params())

    def _source(self) -> tuple[str, str] | None:
        return self._source_combo.currentData()

    def request(self) -> ProcessRequest:
        """The run this form describes. ``ValueError`` when it is incomplete."""
        source = self._source()
        if source is None:
            raise ValueError("This dataset has no image to process.")
        params = self.params()
        operand_kind, operand = "channel", None
        if self._operand_combo is not None:
            picked = self._operand_combo.currentData()
            if picked is None:
                raise ValueError(f"{self._op.menu_label} needs a second image.")
            operand_kind, operand = picked
        name = self._name_edit.text().strip()
        if not name:
            raise ValueError("The new channel needs a name.")
        return ProcessRequest(
            op=self._op.key,
            params=params,
            source=source[1],
            source_kind=source[0],
            operand=operand,
            operand_kind=operand_kind,
            name=name,
        )

    def _on_name_edited(self, _text: str) -> None:
        self._name_edited = True

    def _update_name(self, *_args: Any) -> None:
        if self._name_edited:
            return
        source = self._source()
        if source is None:
            return
        try:
            steps = resolve_steps([ProcessStep(self._op.key, self.raw_params())])
        except ValueError:
            return  # e.g. a kernel mid-edit; keep the last good name
        self._name_edit.setText(processed_channel_name(source[1], steps))

    def _on_accept(self) -> None:
        try:
            self.request()
        except ValueError as exc:
            self._error_label.setText(str(exc))
            self._error_label.setVisible(True)
            return
        self.accept()


# ── Collapsible group section ────────────────────────────────


class _GroupSection(QWidget):
    """A menu group: a header that folds open a grid of operation buttons."""

    def __init__(self, title: str, *, expanded: bool, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(4)

        self.header = QToolButton()
        self.header.setText(title)
        self.header.setCheckable(True)
        self.header.setChecked(expanded)
        self.header.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        self.header.setArrowType(Qt.DownArrow if expanded else Qt.RightArrow)
        self.header.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.header.setStyleSheet(
            f"QToolButton {{ border: none; font-weight: bold; font-size: 13px;"
            f" color: {theme.TEXT_BRIGHT}; padding: 4px 0px; text-align: left; }}"
        )
        self.header.toggled.connect(self.set_expanded)
        layout.addWidget(self.header)

        self.body = QFrame()
        self.body.setObjectName("processGroupBody")
        self.body.setStyleSheet(
            f"QFrame#processGroupBody {{ border: 1px solid {theme.BORDER}; }}"
        )
        self.grid = QGridLayout(self.body)
        self.grid.setContentsMargins(8, 8, 8, 8)
        self.grid.setSpacing(6)
        self.body.setVisible(expanded)
        layout.addWidget(self.body)

    def add_button(self, button: QPushButton) -> None:
        index = self.grid.count()
        self.grid.addWidget(button, index // _BUTTON_COLUMNS, index % _BUTTON_COLUMNS)

    def is_expanded(self) -> bool:
        return self.header.isChecked()

    def set_expanded(self, expanded: bool) -> None:
        if self.header.isChecked() != expanded:
            self.header.setChecked(expanded)  # re-enters through toggled
            return
        self.header.setArrowType(Qt.DownArrow if expanded else Qt.RightArrow)
        self.body.setVisible(expanded)


# ── The panel ────────────────────────────────────────────────


class ProcessPanel(QWidget):
    """FIJI-style Process tools; every result is saved as a new channel."""

    #: Emitted on the GUI thread after a run is saved and shown
    #: (``ProcessChannelResult``).
    operation_finished = Signal(object)
    #: Emitted on the GUI thread when a run fails (the error message).
    operation_failed = Signal(str)

    def __init__(
        self,
        data_model: CellDataModel,
        *,
        get_repo: Callable[[], Any],
        get_viewer_window: Callable[[], Any | None],
        show_status: Callable[[str], None] = lambda _: None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.data_model = data_model
        self._get_repo = get_repo
        self._get_viewer_window = get_viewer_window
        self._show_status = show_status
        # Worker reference holder — must persist for the QThread's lifetime
        # to prevent GC mid-run (per gui/workers.py). Kept after the run too:
        # the result slot runs while the thread is still finishing ``run()``,
        # and dropping the last reference then aborts the process
        # ("QThread: Destroyed while thread is still running").
        self._worker: Any = None
        self._running = False
        self._op_buttons: dict[str, QPushButton] = {}
        self._sections: dict[str, _GroupSection] = {}
        self._build_ui()
        # The long-lived panel doesn't bother unsubscribing (as FlimPanel).
        self.data_model.session.subscribe(Event.DATASET_CHANGED, self._refresh_enabled)
        self._refresh_enabled()

    # ── UI ──

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setAlignment(Qt.AlignTop)
        layout.setContentsMargins(20, 20, 20, 20)
        layout.setSpacing(10)

        layout.addWidget(theme.section_label("Process"))

        intro = QLabel(
            "FIJI's Process menu. Each tool saves its result as a new channel "
            "next to the original, which is never changed."
        )
        intro.setWordWrap(True)
        intro.setStyleSheet(f"color: {theme.TEXT_MUTED};")
        layout.addWidget(intro)

        for group in GROUPS:
            operations = operations_in_group(group)
            if not operations:
                continue
            section = _GroupSection(group, expanded=group in _EXPANDED_GROUPS)
            for op in operations:
                button = QPushButton(op.display_name)
                button.setToolTip(self._tooltip(op))
                button.clicked.connect(lambda _checked=False, key=op.key: self.open_operation(key))
                section.add_button(button)
                self._op_buttons[op.key] = button
            self._sections[group] = section
            layout.addWidget(section)

        self._result_label = QLabel("")
        self._result_label.setWordWrap(True)
        self._result_label.setStyleSheet(f"color: {theme.TEXT_MUTED};")
        layout.addWidget(self._result_label)

    @staticmethod
    def _tooltip(op: Operation) -> str:
        notes = []
        if op.dims == "3d":
            notes.append("3D filter: needs a time-lapse stack.")
        if op.input_kind == "mask":
            notes.append("Works on a binary image: every pixel above zero is foreground.")
        if op.needs_second_image:
            notes.append("Takes a second image.")
        return "\n".join([op.description, *notes]).strip()

    # ── Accessors (tests, launcher) ──

    @property
    def sections(self) -> dict[str, _GroupSection]:
        return dict(self._sections)

    def operation_button(self, key: str) -> QPushButton:
        return self._op_buttons[key]

    def is_running(self) -> bool:
        """A run is in flight until its result (or error) reaches the GUI thread.

        Not ``QThread.isRunning()``: the thread's ``run()`` and its queued
        result slot race each other, so the thread may still be running after
        the result is handled, or already finished before it is.
        """
        return self._running

    # ── Enabled state ──

    def _refresh_enabled(self, *_args: Any) -> None:
        session = self.data_model.session
        loaded = session.dataset is not None
        has_stack = loaded and session.n_timepoints > 1
        busy = self.is_running()
        for key, button in self._op_buttons.items():
            op = REGISTRY[key]
            needs_stack = op.dims == "3d"
            button.setEnabled(loaded and not busy and (has_stack or not needs_stack))
            tip = self._tooltip(op)
            if loaded and needs_stack and not has_stack:
                tip += (
                    "\nUnavailable: this dataset has a single timepoint, so its "
                    "channels are 2D images. Use the 2D filter."
                )
            button.setToolTip(tip)

    # ── Opening and running an operation ──

    def _mask_names(self, handle: Any) -> list[str]:
        try:
            return list(self._get_repo().list_masks(handle))
        except Exception:  # noqa: BLE001 - masks are optional in the picker
            return list(handle.metadata.get("mask_names") or [])

    def open_operation(self, key: str) -> None:
        """Open ``key``'s parameter dialog and run it if the user clicks Run."""
        session = self.data_model.session
        handle = session.dataset
        if handle is None:
            self._show_status("Load a dataset first")
            return
        op = REGISTRY[key]
        if op.dims == "3d" and session.n_timepoints <= 1:
            self._show_status(
                f"{op.menu_label} needs a time-lapse stack; this dataset has one timepoint"
            )
            return
        dialog = ProcessOperationDialog(
            op,
            channel_names=list(handle.metadata.get("channel_names") or []),
            mask_names=self._mask_names(handle) if (
                op.input_kind == "mask" or op.needs_second_image
            ) else [],
            default_source=session.active_channel,
            parent=self,
        )
        try:
            if dialog.exec_() != QDialog.Accepted:
                return
            request = dialog.request()
        finally:
            dialog.deleteLater()
        self.run_operation(request)

    def run_operation(self, request: ProcessRequest) -> None:
        """Run ``request`` on a worker thread and save it as a new channel."""
        if self.is_running():
            return
        session = self.data_model.session
        handle = session.dataset
        if handle is None:
            self._show_status("Load a dataset first")
            return

        from percell4.application.use_cases.process_channel import ProcessChannel
        from percell4.gui.workers import Worker

        repo = self._get_repo()
        deferred = _DeferredSession(handle)
        use_case = ProcessChannel(repo, deferred)
        # Captured on the GUI thread so a mid-run bin or viewer change cannot
        # alter what the worker reads back.
        show_in_viewer = self._get_viewer_window() is not None
        view_bin = int(session.active_bin)
        n_timepoints = int(session.n_timepoints)
        steps = [ProcessStep(request.op, request.params)]

        def job() -> _RunOutcome:
            result = use_case.execute(
                request.source,
                steps,
                source_kind=request.source_kind,
                operand=request.operand,
                operand_kind=request.operand_kind,
                name=request.name,
            )
            image = None
            if show_in_viewer:
                image = _read_display_channel(
                    repo,
                    handle,
                    result.channel_names.index(result.channel_name),
                    view_bin,
                    n_timepoints,
                )
            return _RunOutcome(result, image, list(deferred.refreshes), Path(handle.path))

        label = REGISTRY[request.op].menu_label
        self._show_status(f"Process: running {label} on {request.source}…")
        self._result_label.setStyleSheet(f"color: {theme.WARNING};")
        self._result_label.setText(f"Running {label} on {request.source}…")
        if self._worker is not None:
            self._worker.wait()  # the previous thread, already past its result
        self._running = True
        self._worker = Worker(job)
        self._worker.finished.connect(self._on_finished)
        self._worker.error.connect(self._on_error)
        self._worker.start()
        self._refresh_enabled()

    def _end_run(self) -> None:
        self._running = False
        if self._worker is not None:
            # run() returns right after emitting; let it, so the thread is
            # done before anything (a test teardown, the next run) drops it.
            self._worker.wait()
        self._refresh_enabled()

    def _on_finished(self, outcome: _RunOutcome) -> None:
        self._end_run()
        result = outcome.result
        current = self.data_model.session.dataset
        if current is None or Path(current.path) != outcome.dataset_path:
            message = (
                f"Saved {result.channel_name!r} to {outcome.dataset_path.name}; "
                "the dataset changed meanwhile, so it is not shown."
            )
        else:
            for refresh in outcome.refreshes:
                self.data_model.session.refresh_resource_lists(**refresh)
            viewer_win = self._get_viewer_window()
            if viewer_win is not None and outcome.image is not None:
                viewer_win.add_image(outcome.image, name=result.channel_name)
            message = f"Added channel {result.channel_name!r}"
        self._result_label.setStyleSheet(f"color: {theme.SUCCESS};")
        self._result_label.setText(message)
        self._show_status(f"Process: {message}")
        self.operation_finished.emit(result)

    def _on_error(self, err: Any) -> None:
        self._end_run()
        message = getattr(err, "message", None) or str(err)
        self._result_label.setStyleSheet(f"color: {theme.ERROR};")
        self._result_label.setText(message)
        self._show_status(f"Process error: {message}")
        self.operation_failed.emit(message)


def _read_display_channel(
    repo: Any, handle: Any, channel_idx: int, view_bin: int, n_timepoints: int
) -> np.ndarray | None:
    """The new channel at the viewer's bin: ``(H, W)``, or ``(T, H, W)`` for a stack.

    Only the display depends on this; a failed read leaves the saved channel
    in place and the viewer picks it up on the next reload.
    """
    try:
        if n_timepoints > 1:
            return np.stack(
                [
                    repo.read_channel(
                        handle, "intensity", channel_idx, view_bin=view_bin, timepoint=t
                    )
                    for t in range(n_timepoints)
                ]
            )
        return np.asarray(
            repo.read_channel(handle, "intensity", channel_idx, view_bin=view_bin)
        )
    except Exception:  # noqa: BLE001 - display only
        return None
