"""OME-TIFF metadata: OME-XML and tifffile series axes -> series probes.

An OME-TIFF keeps its dimensions, channel names and calibration in an
OME-XML block in the first page's description. PerCell reads it natively,
through tifffile, so an OME-TIFF needs neither Bio-Formats nor Java. A plain
multipage TIFF (no OME-XML, no ImageJ header) is read the same way.

tifffile reports each OME ``Image`` as one series with axes from
``TZCYXS``. This module turns those axes and the OME-XML into the
:class:`~percell4.domain.io.infile.SeriesProbe` records in-file import
already understands. The axes come from the OME-XML, so they are named
(``AXIS_NAMED``): Z and T are never confused.

A stack axis tifffile had to invent (a generic axis such as ``I`` for the
pages of a plain TIFF, or ``Q`` for an OME axis of unknown kind) has no
role. It is reported as Z with ``AXIS_ASSUMED`` (:func:`resolve_axes`), and
the scheme then reads it as channels.

Pure domain: stdlib only. The adapter hands in the XML text and each
series' axes, shape and dtype; nothing here opens a file.
"""

from __future__ import annotations

import math
import xml.etree.ElementTree as ET
from dataclasses import dataclass

from percell4.domain.io.infile import AXIS_ASSUMED, AXIS_NAMED, OME_TIFF_FORMAT, SeriesProbe

#: ``FileProbe.format_name`` of an OME-TIFF. Bio-Formats reports the same
#: name for its OME-TIFF reader, so both readers' probes name channels alike.
FORMAT_NAME = OME_TIFF_FORMAT

#: ``FileProbe.format_name`` of a plain TIFF, as Bio-Formats names its TIFF
#: reader. Its channels keep index tokens, as through Bio-Formats.
PLAIN_TIFF_FORMAT = "Tagged Image File Format"

#: Marks a size-one axis outside :data:`SUPPORTED_AXES` in :func:`resolve_axes`.
IGNORED_AXIS = "-"

#: TIFF ResolutionUnit values -> micrometers per unit.
_UM_PER_RESOLUTION_UNIT = {2: 25400.0, 3: 10000.0}  # inch, centimeter

#: Axes a series may have. ``S`` is the samples of an RGB pixel.
SUPPORTED_AXES = frozenset("TCZYXS")

#: OME length units -> micrometers per unit. The OME default unit is µm.
_UM_PER_UNIT = {
    "pm": 1e-6,
    "Å": 1e-4,
    "nm": 1e-3,
    "µm": 1.0,
    "um": 1.0,
    "mm": 1e3,
    "cm": 1e4,
    "m": 1e6,
}

#: numpy dtype name -> the pixel type name Bio-Formats uses.
_PIXEL_TYPES = {
    "bool": "bit",
    "uint8": "uint8",
    "int8": "int8",
    "uint16": "uint16",
    "int16": "int16",
    "uint32": "uint32",
    "int32": "int32",
    "float32": "float",
    "float64": "double",
}


@dataclass(frozen=True)
class OmeImage:
    """What one OME-XML ``Image`` says about itself."""

    name: str = ""
    channel_names: tuple[str, ...] = ()
    physical_x_um: float | None = None
    physical_y_um: float | None = None
    physical_z_um: float | None = None


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _length_um(value: str | None, unit: str | None) -> float | None:
    """An OME length in µm, or None when missing, non-positive or in an unknown unit."""
    if value is None:
        return None
    try:
        number = float(value)
    except ValueError:
        return None
    factor = _UM_PER_UNIT.get(unit or "µm")
    if factor is None or not math.isfinite(number) or number <= 0:
        return None
    return number * factor


def _physical(attrs: dict[str, str], axis: str) -> float | None:
    """``Pixels@PhysicalSize<axis>`` in µm, read with its unit."""
    return _length_um(attrs.get(f"PhysicalSize{axis}"), attrs.get(f"PhysicalSize{axis}Unit"))


def parse_ome_images(xml: str | None) -> list[OmeImage]:
    """One :class:`OmeImage` per OME-XML ``Image``, in document order.

    Never raises: missing or malformed XML gives an empty list. A channel
    without a ``Name`` attribute gives ``""``.
    """
    if not xml:
        return []
    try:
        root = ET.fromstring(xml)
    except ET.ParseError:
        return []
    images = []
    for image in root.iter():
        if _local(image.tag) != "Image":
            continue
        pixels = next((p for p in image if _local(p.tag) == "Pixels"), None)
        attrs = pixels.attrib if pixels is not None else {}
        channels = (
            tuple(ch.get("Name", "") for ch in pixels if _local(ch.tag) == "Channel")
            if pixels is not None
            else ()
        )
        images.append(
            OmeImage(
                name=image.get("Name", ""),
                channel_names=channels,
                physical_x_um=_physical(attrs, "X"),
                physical_y_um=_physical(attrs, "Y"),
                physical_z_um=_physical(attrs, "Z"),
            )
        )
    return images


def referenced_files(xml: str | None) -> tuple[str, ...]:
    """File names the OME-XML's ``TiffData`` blocks point at, in order, unique.

    A multi-file OME-TIFF names the file holding each block of planes. An
    empty result means every plane lives in the file itself.
    """
    if not xml:
        return ()
    try:
        root = ET.fromstring(xml)
    except ET.ParseError:
        return ()
    names: list[str] = []
    for node in root.iter():
        if _local(node.tag) != "UUID":
            continue
        name = node.get("FileName", "")
        if name and name not in names:
            names.append(name)
    return tuple(names)


def resolve_axes(axes: str, shape: tuple[int, ...]) -> tuple[str, bool]:
    """The role of each axis, and whether a stack axis had to be assumed.

    Returns ``(roles, assumed)``. ``roles`` has one letter per axis: the axis
    itself for ``TZCYXS``; ``Z`` for a generic axis (one outside ``TZCYXS``,
    such as tifffile's ``I`` or ``Q``) of more than one plane, which makes
    ``assumed`` true; :data:`IGNORED_AXIS` for a size-one generic axis.
    Several generic axes all become Z and are read as one stack, in order.

    Raises ``ValueError`` when axes and shape disagree, or when a generic
    axis of several planes sits beside a real Z axis of several planes.
    """
    if len(axes) != len(shape):
        raise ValueError(f"series axes {axes!r} do not match its shape {list(shape)}")
    roles = []
    generic = []
    for axis, size in zip(axes, shape):
        if axis in SUPPORTED_AXES:
            roles.append(axis)
        elif size > 1:
            roles.append("Z")
            generic.append((axis, int(size)))
        else:
            roles.append(IGNORED_AXIS)
    if generic:
        z = math.prod(int(n) for a, n in zip(axes, shape) if a == "Z")
        if z > 1:
            axis, size = generic[0]
            raise ValueError(f"axis {axis!r} ({size} planes) beside a Z axis not supported")
    return "".join(roles), bool(generic)


def tiff_pixel_size_um(x_resolution: float | None, resolution_unit: int | None) -> float | None:
    """µm per pixel from a TIFF XResolution (pixels per unit) and ResolutionUnit.

    Only inch (2) and centimeter (3) give a size, as for Bio-Formats on a
    TIFF without axis metadata; unit NONE or a missing resolution gives None.
    """
    factor = _UM_PER_RESOLUTION_UNIT.get(int(resolution_unit or 0))
    if factor is None or x_resolution is None:
        return None
    try:
        res = float(x_resolution)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(res) or res <= 0:
        return None
    return factor / res


def series_probe(
    index: int,
    axes: str,
    shape: tuple[int, ...],
    dtype: str,
    image: OmeImage | None = None,
) -> SeriesProbe:
    """The probe of one series from its unsqueezed tifffile axes and shape.

    ``axes`` and ``shape`` should list every dimension, size-one ones too, as
    ``TiffPageSeries.get_axes(False)`` and ``get_shape(False)`` give them.
    Samples (``S``) of more than one become RGB channels. A generic stack
    axis becomes Z with ``axis_source`` ``AXIS_ASSUMED`` (:func:`resolve_axes`).

    Raises ``ValueError`` with a readable reason for axes PerCell cannot
    import: a generic stack axis beside a real Z axis, or RGB samples
    alongside several channels.
    """
    roles, assumed = resolve_axes(axes, shape)
    sizes: dict[str, int] = {}
    for axis, size in zip(roles, shape):
        if axis == IGNORED_AXIS:
            continue
        sizes[axis] = sizes.get(axis, 1) * int(size)
    size_c = sizes.get("C", 1)
    samples = sizes.get("S", 1)
    if samples > 1 and size_c > 1:
        raise ValueError(f"RGB samples with {size_c} channels not supported")
    is_rgb = samples > 1
    if is_rgb:
        size_c = samples
    size_z = sizes.get("Z", 1)
    image = image or OmeImage()
    order = "".join(dict.fromkeys(a for a in reversed(roles) if a in "CZT"))
    return SeriesProbe(
        index=index,
        name=image.name,
        size_t=sizes.get("T", 1),
        size_c=size_c,
        size_z=size_z,
        size_y=sizes.get("Y", 1),
        size_x=sizes.get("X", 1),
        dimension_order="XY" + order + "".join(a for a in "CZT" if a not in order),
        pixel_type=_PIXEL_TYPES.get(dtype, dtype),
        is_rgb=is_rgb,
        is_interleaved=is_rgb,
        physical_x_um=image.physical_x_um,
        physical_y_um=image.physical_y_um,
        physical_z_um=image.physical_z_um if size_z > 1 and not assumed else None,
        channel_names=_fit(image.channel_names, size_c),
        axis_source=AXIS_ASSUMED if assumed else AXIS_NAMED,
    )


def _fit(names: tuple[str, ...], count: int) -> tuple[str, ...]:
    """``names`` cut or padded with ``""`` to ``count``; () when there are none."""
    if not any(names):
        return ()
    return tuple(names[:count]) + ("",) * max(0, count - len(names))
