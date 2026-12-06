"""OME-TIFF metadata rules and stored channel names: pure domain, no files, no Java."""

from __future__ import annotations

from pathlib import Path

import pytest

from percell4.domain.io import scheme_json
from percell4.domain.io.infile import (
    AXIS_NAMED,
    OME_TIFF_FORMAT,
    FileProbe,
    ImportScheme,
    suggest_scheme,
)
from percell4.domain.io.naming import infile_channel_names, metadata_channel_names
from percell4.domain.io.ometiff import (
    OmeImage,
    parse_ome_images,
    referenced_files,
    series_probe,
)

_XML = """<?xml version="1.0" encoding="UTF-8"?>
<OME xmlns="http://www.openmicroscopy.org/Schemas/OME/2016-06">
  <Image ID="Image:0" Name="cells">
    <Pixels ID="Pixels:0" DimensionOrder="XYCZT" Type="uint16" SizeX="10" SizeY="8"
            SizeC="3" SizeZ="4" SizeT="1" PhysicalSizeX="0.25" PhysicalSizeY="250"
            PhysicalSizeYUnit="nm" PhysicalSizeZ="0.5">
      <Channel ID="Channel:0:0" Name="DAPI"/>
      <Channel ID="Channel:0:1" Name="GFP"/>
      <Channel ID="Channel:0:2"/>
      <TiffData IFD="0" PlaneCount="12"><UUID FileName="cells.ome.tif">urn:uuid:1</UUID></TiffData>
    </Pixels>
  </Image>
</OME>"""


# ── OME-XML ───────────────────────────────────────────────────────────


def test_parse_reads_names_and_calibration_in_um():
    (image,) = parse_ome_images(_XML)
    assert image.name == "cells"
    assert image.channel_names == ("DAPI", "GFP", "")
    assert image.physical_x_um == pytest.approx(0.25)
    assert image.physical_y_um == pytest.approx(0.25)  # 250 nm
    assert image.physical_z_um == pytest.approx(0.5)


@pytest.mark.parametrize("xml", [None, "", "<not xml", "<OME/>"])
def test_parse_never_raises(xml):
    assert parse_ome_images(xml) == []


def test_referenced_files_lists_tiffdata_file_names():
    assert referenced_files(_XML) == ("cells.ome.tif",)
    assert referenced_files("<OME/>") == ()


# ── series probes ─────────────────────────────────────────────────────


def test_channel_axis_stack_is_three_channels():
    image = OmeImage(channel_names=("DAPI", "GFP", "mCherry"), physical_x_um=0.25)
    s = series_probe(0, "TZCYXS", (1, 1, 3, 8, 10, 1), "uint16", image)
    assert (s.size_t, s.size_c, s.size_z, s.size_y, s.size_x) == (1, 3, 1, 8, 10)
    assert s.channel_count == 3
    assert s.channel_names == ("DAPI", "GFP", "mCherry")
    assert s.axis_source == AXIS_NAMED
    assert s.pixel_type == "uint16"
    assert s.physical_x_um == pytest.approx(0.25)


def test_z_and_t_keep_their_roles():
    s = series_probe(0, "TCZYXS", (2, 3, 4, 8, 10, 1), "uint16",
                     OmeImage(physical_z_um=0.5))
    assert (s.size_t, s.size_c, s.size_z) == (2, 3, 4)
    assert s.physical_z_um == pytest.approx(0.5)
    assert s.dimension_order == "XYZCT"


def test_z_spacing_dropped_without_a_z_axis():
    s = series_probe(0, "TZCYXS", (1, 1, 3, 8, 8, 1), "uint8", OmeImage(physical_z_um=0.5))
    assert s.physical_z_um is None


def test_rgb_samples_become_channels():
    s = series_probe(0, "TZCYXS", (1, 1, 1, 8, 8, 3), "uint8")
    assert s.is_rgb and s.channel_count == 3


def test_unknown_axis_with_planes_is_an_assumed_z():
    s = series_probe(0, "QCYX", (2, 3, 8, 8), "uint16")
    assert (s.size_t, s.size_c, s.size_z) == (1, 3, 2)
    assert s.axis_source == "assumed"


def test_unknown_axis_beside_a_real_z_is_refused():
    with pytest.raises(ValueError, match="axis 'Q'"):
        series_probe(0, "QZYX", (2, 3, 8, 8), "uint16")


def test_names_are_padded_or_cut_to_the_channel_count():
    short = series_probe(0, "CYX", (3, 8, 8), "uint16", OmeImage(channel_names=("DAPI",)))
    assert short.channel_names == ("DAPI", "", "")
    none = series_probe(0, "CYX", (3, 8, 8), "uint16", OmeImage(channel_names=("", "", "")))
    assert none.channel_names == ()


# ── stored channel names ──────────────────────────────────────────────


def test_metadata_names_are_kept_verbatim():
    assert metadata_channel_names(("DAPI", "GFP", "mCherry"), 3) == ("DAPI", "GFP", "mCherry")
    assert metadata_channel_names(("488",), 1) == ("488",)  # not mangled to ch488


def test_missing_names_fall_back_to_c_index():
    assert metadata_channel_names(("DAPI", "", "  "), 4) == ("DAPI", "C1", "C2", "C3")
    assert metadata_channel_names((), 2) == ("C0", "C1")


def test_duplicate_names_are_made_unique():
    assert metadata_channel_names(("GFP", "GFP", "DAPI", "GFP"), 4) == (
        "GFP", "GFP_2", "DAPI", "GFP_3"
    )
    # A fallback that collides with a real name is made unique too.
    assert metadata_channel_names(("C1", ""), 2) == ("C1", "C1_2")
    # A suffix already in use is skipped.
    assert metadata_channel_names(("GFP", "GFP", "GFP_2"), 3) == ("GFP", "GFP_3", "GFP_2")


def test_path_separators_are_replaced():
    assert metadata_channel_names(("a/b", "c\\d"), 2) == ("a_b", "c_d")


def test_infile_names_without_stored_names_stay_legacy():
    assert infile_channel_names((), [0, 2]) == ["ch0", "ch2"]


def test_infile_names_pick_the_selected_channels():
    assert infile_channel_names(("DAPI", "GFP", "mCherry"), [2, 0]) == ["mCherry", "DAPI"]
    assert infile_channel_names(("DAPI",), [0, 1]) == ["DAPI", "C1"]


# ── scheme suggestion and the scheme file ─────────────────────────────


def _probe(format_name: str, names: tuple[str, ...]) -> FileProbe:
    series = series_probe(0, "CYX", (3, 8, 8), "uint16", OmeImage(channel_names=names))
    path = Path("/data/cells.ome.tif")
    return FileProbe(path=path, format_name=format_name, series=(series,), used_files=(path,))


def test_ome_tiff_source_carries_its_channel_names():
    scheme = suggest_scheme([_probe(OME_TIFF_FORMAT, ("DAPI", "GFP", "mCherry"))])
    (src,) = scheme.sources
    assert src.importable
    assert src.channel_indices == (0, 1, 2)
    assert src.channel_names == ("DAPI", "GFP", "mCherry")
    assert src.output_name == "cells"


def test_ome_tiff_without_names_gets_c_index_names():
    (src,) = suggest_scheme([_probe(OME_TIFF_FORMAT, ())]).sources
    assert src.channel_names == ("C0", "C1", "C2")


def test_other_formats_keep_index_tokens():
    (src,) = suggest_scheme([_probe("Zeiss CZI", ("DAPI", "GFP", "mCherry"))]).sources
    assert src.channel_names == ()


def test_scheme_file_round_trips_channel_names_and_omits_empty_ones():
    named = suggest_scheme([_probe(OME_TIFF_FORMAT, ("DAPI", "GFP", "mCherry"))])
    data = scheme_json.to_dict(named)
    assert data["sources"][0]["channel_names"] == ["DAPI", "GFP", "mCherry"]
    assert scheme_json.loads(scheme_json.dumps(named)) == named

    plain = suggest_scheme([_probe("Zeiss CZI", ())])
    assert "channel_names" not in scheme_json.to_dict(plain)["sources"][0]
    assert scheme_json.loads(scheme_json.dumps(plain)) == plain
    assert isinstance(plain, ImportScheme)
