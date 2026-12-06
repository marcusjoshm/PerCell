"""Canonical channel display / storage name derivation.

A channel "token" is whatever the channel regex captures: a number (``"00"``)
for the numeric ``_ch(\\d+)`` convention, or a name (``"DNA"``, ``"SG_mask"``)
for tokenless name-suffixed imports.  :func:`channel_display_name` maps that
token to the single canonical string that is *both* shown in the UI and stored
verbatim in ``/metadata.channel_names``.

This is the one source of truth for the channel-name string.  The importer
(producer) and every consumer (compress dialog, single-cell workflow config
dialog) call it, so a channel name never diverges across the pipeline — the
producer/consumer mismatch that previously surfaced minutes into a segmentation
pass cannot recur.

Numeric tokens keep their historical ``chXX`` form byte-for-byte; a bare token
(single unnamed channel) is ``"ch0"``.  Name tokens are returned verbatim.

Known limitation: a name token consisting only of digits (e.g. a wavelength
channel literally named ``488``) is indistinguishable from a numeric channel id
and is rendered ``ch488``.  The motivating use case uses alphabetic names; use
Manual mode to rename such a channel if needed.

In-file imports name channels by file channel index through the same rule
(``ch0``, ``ch1``...), except where the source carries stored names, as an
OME-TIFF does from its OME-XML. :func:`metadata_channel_names` produces those
names and :func:`infile_channel_names` picks them per imported channel. A
metadata name is stored verbatim (``"488"`` stays ``"488"``), so the
numeric-token limitation above does not apply to it.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence


def channel_display_name(token: str) -> str:
    """Canonical display/storage name for a channel *token*.

    ``"" -> "ch0"``, ``"00" -> "ch00"``, ``"1" -> "ch1"`` (numeric legacy form);
    ``"DNA" -> "DNA"``, ``"SG_mask" -> "SG_mask"`` (name tokens, verbatim).
    """
    if not token:
        return "ch0"
    if token.isdigit():
        return f"ch{token}"
    return token


def metadata_channel_names(names: Sequence[str], count: int) -> tuple[str, ...]:
    """Stored names for ``count`` file channels from the file's metadata names.

    Each name is trimmed and its path separators become ``_``. A missing or
    blank name becomes ``C<index>``. Repeats are made unique with ``_2``,
    ``_3``... in channel order, so ``("GFP", "GFP")`` gives ``("GFP",
    "GFP_2")``.
    """
    out = []
    for i in range(count):
        name = names[i] if i < len(names) else ""
        name = str(name).strip().replace("/", "_").replace("\\", "_")
        out.append(name or f"C{i}")
    return tuple(_unique(out))


def infile_channel_names(stored: Sequence[str], channels: Iterable[int]) -> list[str]:
    """The names an in-file import stores for the file channels ``channels``.

    ``stored`` is the source's per-file-channel names. Empty, every channel
    gets its legacy :func:`channel_display_name` (``ch<index>``). Otherwise
    each channel takes its stored name, cleaned as in
    :func:`metadata_channel_names`, with ``C<index>`` for one ``stored``
    does not cover; the result is unique.
    """
    channels = [int(c) for c in channels]
    if not stored:
        return [channel_display_name(str(c)) for c in channels]
    full = metadata_channel_names(stored, max([len(stored), *(c + 1 for c in channels)]))
    return [full[c] for c in channels]


def _unique(names: Iterable[str]) -> list[str]:
    """``names`` in order, a repeat renamed ``<name>_<n>`` with the lowest free ``n >= 2``."""
    names = list(names)
    taken = set(names)
    seen: set[str] = set()
    out = []
    for name in names:
        if name in seen:
            n = 2
            while f"{name}_{n}" in taken:
                n += 1
            name = f"{name}_{n}"
            taken.add(name)
        seen.add(name)
        out.append(name)
    return out
