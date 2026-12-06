"""An In-file-imported multi-channel OME-TIFF opens as one named layer per channel.

The whole GUI path: the Compress TIFF Dataset dialog in In-file mode, the
launcher's In-file import, then the launcher opening the ``.h5`` in the
viewer. The viewer is a real ``ViewerWindow`` over a headless napari
``ViewerModel`` (no OpenGL canvas, so it runs under ``tests/``), so the layers
checked are the napari layers the user sees.

A dataset with more than 20 channels used to open as a single ``Intensity``
layer with a slider over C and no channel names, although the store held
``(C, H, W)`` and every name: the display split capped channels at 20.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest
from tests.fakes.ometiff_fixture import DAPI_GFP_MCHERRY, channel_stack, write_ome_tiff

from percell4.gui import compress_dialog as cd
from percell4.gui.viewer import ViewerWindow


class _HeadlessViewerWindow(ViewerWindow):
    """``ViewerWindow`` whose napari viewer is a canvas-less ``ViewerModel``."""

    def _ensure_viewer(self) -> None:
        if self._viewer is None:
            from napari.components import ViewerModel

            self._viewer = ViewerModel()

    def _is_alive(self) -> bool:
        return self._viewer is not None

    def show(self) -> None: ...
    def raise_(self) -> None: ...
    def activateWindow(self) -> None: ...
    def isMinimized(self) -> bool:
        return False

    def set_subtitle(self, subtitle: str) -> None:
        self.subtitle = subtitle

    def close(self) -> None:
        # No Qt window, so no geometry to save.
        self._viewer = None


class _FakeProgress:
    def setMinimumDuration(self, _ms): ...
    def setLabelText(self, _text): ...
    def setValue(self, _v): ...
    def show(self): ...
    def setWindowTitle(self, _t): ...
    def close(self): ...
    def wasCanceled(self): return False


def _no_bioformats():
    raise AssertionError("an OME-TIFF must be read without Bio-Formats")


def _native_reader():
    from percell4.adapters.routing_reader import RoutingReader

    return RoutingReader(bioformats_factory=_no_bioformats)


@pytest.fixture
def import_and_open(qtbot, tmp_path, monkeypatch):
    """Import ``data`` (CYX) through the In-file dialog path and open it."""
    from percell4.domain.io.models import CompressConfig
    from percell4.interfaces.gui import main_window as mw
    from percell4.model import CellDataModel

    monkeypatch.setattr(mw, "message_box", lambda *a, **k: None)
    monkeypatch.setattr(mw, "progress_dialog", lambda *a, **k: _FakeProgress())

    def run(data: np.ndarray, names, view_bin: int = 1):
        path = write_ome_tiff(tmp_path / "cells.ome.tiff", data, "CYX", names)

        dlg = cd.CompressDialog()
        qtbot.addWidget(dlg)
        dlg._reader_factory = _native_reader
        dlg._java_ready = lambda: False
        dlg._java_setup = lambda _parent: False
        monkeypatch.setattr(
            cd, "open_file_names", lambda *a, **k: ([str(path)], "")
        )
        dlg._on_browse_files()
        assert dlg._discovery_combo.currentIndex() == cd._INFILE_INDEX
        (source,) = dlg._review.importable_sources()
        assert source.channel_names == tuple(names)

        outdir = tmp_path / "out"
        outdir.mkdir()
        config = CompressConfig(**{**dlg.compress_config.__dict__, "output_dir": outdir})

        model = CellDataModel()
        win = mw.LauncherWindow(model)
        qtbot.addWidget(win)
        viewer_win = _HeadlessViewerWindow(model)
        win._windows["viewer"] = viewer_win

        win._run_infile_import(config, reader=_native_reader())
        h5 = outdir / "cells.h5"
        assert h5.exists()

        win._load_h5_into_viewer(str(h5))
        if view_bin > 1:
            # A Pixel Binning change rebuilds the viewer from the store.
            model.session.set_active_bin(view_bin)
            assert win._populated_bin == view_bin
        return win, viewer_win.viewer, h5

    return run


def _image_layers(viewer):
    from napari.layers import Image

    return [layer for layer in viewer.layers if isinstance(layer, Image)]


def test_three_channel_ome_tiff_opens_as_three_named_layers(import_and_open):
    data = channel_stack()  # (3, 8, 10)
    win, viewer, h5 = import_and_open(data, DAPI_GFP_MCHERRY)

    layers = _image_layers(viewer)
    assert [layer.name for layer in layers] == ["DAPI", "GFP", "mCherry"]
    # Each channel is its own 2D layer: no slider over the channels.
    assert all(layer.data.shape == (8, 10) for layer in layers)
    assert viewer.dims.ndim == 2
    for c, layer in enumerate(layers):
        np.testing.assert_array_equal(np.asarray(layer.data), data[c].astype(np.float32))
    # The GUI's channel lists come from the same names.
    assert list(win.data_model.session.dataset.metadata["channel_names"]) == list(
        DAPI_GFP_MCHERRY
    )
    assert win._current_h5_path == str(h5)


def test_more_than_twenty_named_channels_open_as_separate_layers(import_and_open):
    names = [f"Cycle{i // 3 + 1}_marker{i}" for i in range(24)]
    data = channel_stack(c=24)
    _win, viewer, _h5 = import_and_open(data, names)

    layers = _image_layers(viewer)
    assert [layer.name for layer in layers] == names
    assert "Intensity" not in viewer.layers
    assert all(layer.data.shape == (8, 10) for layer in layers)
    assert viewer.dims.ndim == 2
    np.testing.assert_array_equal(np.asarray(layers[23].data), data[23].astype(np.float32))


def test_binned_view_also_opens_one_named_layer_per_channel(import_and_open):
    names = [f"m{i}" for i in range(22)]
    _win, viewer, _h5 = import_and_open(channel_stack(c=22), names, view_bin=2)

    layers = _image_layers(viewer)
    assert [layer.name for layer in layers] == names
    assert all(layer.data.shape == (4, 5) for layer in layers)


def test_more_than_twenty_named_channels_reach_the_repository(import_and_open):
    """Tools read channels by name through the repository, which splits the same way."""
    names = [f"m{i}" for i in range(21)]
    data = channel_stack(c=21)
    win, _viewer, _h5 = import_and_open(data, names)

    images = win._repo.read_channel_images(win.data_model.session.dataset)
    assert list(images) == names
    np.testing.assert_array_equal(images["m20"], data[20].astype(np.float32))


def test_fixture_writes_a_real_ome_tiff(tmp_path):
    """Guard: the fixture file is an OME-TIFF with the channel names in its XML."""
    import tifffile

    path = write_ome_tiff(Path(tmp_path) / "x.ome.tiff", channel_stack(), "CYX", DAPI_GFP_MCHERRY)
    with tifffile.TiffFile(path) as tif:
        assert tif.is_ome
        assert all(f'Name="{n}"' in tif.ome_metadata for n in DAPI_GFP_MCHERRY)
