"""CLI: run a FIJI-style Process operation (or a short chain) over many datasets.

Headless front-end for the Process tools (plan
``docs/plans/2026-12-04-fiji-process-tools.md``, part 2): the same
``ProcessChannel`` use case the launcher's Process tab runs, once per dataset.
Each result is saved as a new channel next to the original, with the
operation and every parameter recorded in ``/metadata`` so it can be
reproduced; the original channel is never changed. A dataset that lacks the
source channel, or already has a channel of the result's name, is reported and
the batch continues.

Usage:
    percell-batch-process /data/h5/ --channel GFP --op gaussian_blur --param sigma=2
    percell-batch-process a.h5 b.h5 --channel GFP --op median --param radius=1 --op find_edges
    percell-batch-process /data/h5/ --channel GFP --op image_calculator \\
        --param operation=subtract --second-image DAPI
    percell-batch-process /data/h5/ --from-record ref.h5:"GFP · Gaussian Blur sigma=2"
    percell-batch-process --list
    percell-batch-process --describe bandpass_filter

Exit codes:
    0 -- at least one dataset gained the channel (or --list / --describe)
    1 -- no dataset gained it (all skipped or failed)
    2 -- usage error (unknown operation, bad parameter, missing source); no
         dataset is opened

Programmatic use:
    from percell4.interfaces.cli.batch_process_image import main
    exit_code = main(["a.h5", "--channel", "GFP", "--op", "smooth"])

The module is not ``batch_process.py``: that name already backs
``percell-batch-cellpose-laptrack``.
"""

from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path
from typing import Any

from percell4.domain.image.process import (
    GROUPS,
    PROVENANCE_METADATA_KEY,
    REGISTRY,
    Operation,
    ProcessStep,
    chain_needs_second_image,
    operations_in_group,
    parse_provenance,
    resolve_steps,
    steps_from_record,
)
from percell4.interfaces.cli._batch_report import resolve_paths

PROG = "percell-batch-process"


class _UsageError(Exception):
    """A problem with the command line; reported before any dataset is opened."""


# ── Building the chain from repeated --op / --param ──────────


class _OpAction(argparse.Action):
    """``--op KEY``: start a new step. Order is kept across --op and --param."""

    def __call__(self, parser, namespace, values, option_string=None):  # noqa: ANN001
        steps = list(getattr(namespace, "steps", None) or [])
        steps.append({"op": values, "params": {}})
        namespace.steps = steps


class _ParamAction(argparse.Action):
    """``--param NAME=VALUE``: a parameter of the preceding ``--op``."""

    def __call__(self, parser, namespace, values, option_string=None):  # noqa: ANN001
        steps = getattr(namespace, "steps", None)
        if not steps:
            parser.error(f"--param {values} must follow the --op it applies to")
        name, sep, value = values.partition("=")
        if not sep or not name.strip():
            parser.error(f"--param expects NAME=VALUE, got {values!r}")
        steps[-1]["params"][name.strip()] = value


def _cli_value(op: Operation, name: str, value: Any) -> Any:
    """A kernel on one command line may separate its rows with ``;``."""
    if isinstance(value, str) and name in {p.name for p in op.params}:
        if op.param(name).kind == "kernel":
            return value.replace(";", "\n")
    return value


# ── --list / --describe / --help text ────────────────────────


def _markers(op: Operation) -> str:
    marks = []
    if op.dims == "3d":
        marks.append("3D stack")
    if op.input_kind == "mask":
        marks.append("binary input")
    if op.needs_second_image:
        marks.append("second image")
    return f" [{', '.join(marks)}]" if marks else ""


def _operation_index(*, with_descriptions: bool) -> str:
    width = max(len(key) for key in REGISTRY) + 2
    lines = []
    for group in GROUPS:
        lines.append(f"  {group}:")
        for op in operations_in_group(group):
            text = op.display_name + _markers(op)
            if with_descriptions and op.description:
                text += f" -- {op.description}"
            lines.append(f"    {op.key.ljust(width)}{text}")
    return "\n".join(lines)


def _describe(key: str) -> str:
    op = REGISTRY.get(key)
    if op is None:
        raise _UsageError(f"unknown operation {key!r}; see {PROG} --list")
    lines = [f"{op.key}: {op.display_name} ({op.group}){_markers(op)}"]
    if op.description:
        lines.append(f"  {op.description}")
    if op.output_kind == "mask":
        lines.append("  Output: a binary 0/255 image, saved as a channel.")
    if not op.params:
        lines.append("  No parameters.")
        return "\n".join(lines)
    lines.append("  Parameters (--param NAME=VALUE):")
    for p in op.params:
        default = p.default
        if p.kind == "kernel":
            default = "; ".join(" ".join(f"{v:g}" for v in row) for row in default)
        detail = f"{p.kind}, default {default}"
        if p.kind == "choice":
            detail += f", one of {', '.join(p.choices)}"
        elif p.minimum is not None or p.maximum is not None:
            low = "" if p.minimum is None else f"{p.minimum:g}"
            high = "" if p.maximum is None else f"{p.maximum:g}"
            detail += f", range {low}..{high}"
        lines.append(f"    {p.name} ({detail})")
        if p.help:
            lines.append(f"        {p.help}")
    return "\n".join(lines)


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog=PROG,
        description=(
            "Run a FIJI-style Process operation, or a short chain of them, on a "
            "channel (or mask) of each .h5 dataset. The result is saved as a new "
            "channel next to the original, which is never changed; the operation "
            "and its parameters are recorded so the channel can be reproduced."
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=(
            "Operations (--op KEY), grouped as in FIJI's Process menu:\n"
            f"{_operation_index(with_descriptions=False)}\n\n"
            f"Use --describe KEY for an operation's parameters and defaults.\n\n"
            "Examples:\n"
            f"  {PROG} /data/h5/ --channel GFP --op gaussian_blur --param sigma=2\n"
            f"  {PROG} a.h5 b.h5 --channel GFP --op median --param radius=1 --op find_edges\n"
            f"  {PROG} /data/h5/ --channel GFP --op image_calculator \\\n"
            "      --param operation=subtract --second-image DAPI\n"
            f"  {PROG} /data/h5/ --mask cells --op fill_holes\n"
            f"  {PROG} --describe bandpass_filter\n"
        ),
    )
    parser.add_argument(
        "paths", nargs="*",
        help="One or more .h5 files, or directories of them (not recursive).",
    )
    source = parser.add_mutually_exclusive_group()
    source.add_argument("--channel", metavar="NAME", help="The channel to process.")
    source.add_argument(
        "--mask", metavar="NAME",
        help="Process a mask instead of a channel (every pixel above zero is foreground).",
    )
    parser.add_argument(
        "--op", metavar="KEY", dest="steps", action=_OpAction, default=None,
        help="An operation to run. Repeat to build a chain: each step's output feeds the next.",
    )
    parser.add_argument(
        "--param", metavar="NAME=VALUE", dest="_param", action=_ParamAction, default=None,
        help=(
            "A parameter of the preceding --op. Unset parameters take their defaults. "
            "Booleans take true/false; a kernel takes rows separated by ';'."
        ),
    )
    operand = parser.add_mutually_exclusive_group()
    operand.add_argument(
        "--second-image", metavar="NAME",
        help="The second channel for an operation that takes one "
        "(Image Calculator, Inverse FFT, Custom Filter).",
    )
    operand.add_argument(
        "--second-mask", metavar="NAME",
        help="Use a mask as the second image instead of a channel.",
    )
    parser.add_argument(
        "--name", metavar="NAME",
        help="Name of the new channel (default: '<source> · <operation> <key params>').",
    )
    parser.add_argument(
        "--from-record", metavar="DATASET.h5:CHANNEL",
        help=(
            "Replay the steps recorded for CHANNEL in DATASET.h5 on every dataset "
            "(source and second image as recorded, unless given)."
        ),
    )
    parser.add_argument(
        "--list", action="store_true",
        help="List every operation with its description, and exit.",
    )
    parser.add_argument(
        "--describe", metavar="KEY",
        help="Print one operation's parameters, defaults and ranges, and exit.",
    )
    parser.add_argument(
        "--verbose", "-v", action="store_true", help="Enable DEBUG logging.",
    )
    return parser


# ── Resolving the run ────────────────────────────────────────


def _read_record(spec: str) -> dict[str, Any]:
    head, sep, channel = spec.partition(".h5:")
    if not sep or not channel:
        raise _UsageError(f"--from-record expects DATASET.h5:CHANNEL, got {spec!r}")
    path = Path(head + ".h5")
    if not path.is_file():
        raise _UsageError(f"--from-record: {path} does not exist")
    from percell4.store import DatasetStore

    records = parse_provenance(DatasetStore(path).metadata.get(PROVENANCE_METADATA_KEY))
    record = records.get(channel)
    if record is None:
        known = ", ".join(sorted(records)) or "none"
        raise _UsageError(
            f"--from-record: {path.name} has no Process record for {channel!r} "
            f"(recorded channels: {known})"
        )
    return record


def _plan(args: argparse.Namespace) -> dict[str, Any]:
    """Steps, source and second image for every dataset; ``_UsageError`` if bad."""
    record = None
    if args.from_record:
        if args.steps:
            raise _UsageError("give either --op steps or --from-record, not both")
        record = _read_record(args.from_record)
        steps = steps_from_record(record)
    else:
        if not args.steps:
            raise _UsageError("give at least one --op (see --list), or --from-record")
        steps = []
        for raw in args.steps:
            op = REGISTRY.get(raw["op"])
            if op is None:
                raise _UsageError(f"unknown operation {raw['op']!r}; see {PROG} --list")
            params = {k: _cli_value(op, k, v) for k, v in raw["params"].items()}
            steps.append(ProcessStep(raw["op"], params))

    try:
        resolved = resolve_steps(steps)
    except (ValueError, KeyError) as exc:
        # KeyError's str() quotes its message; args[0] is the message itself.
        raise _UsageError(str(exc.args[0]) if exc.args else str(exc)) from None

    if args.channel or args.mask:
        source, source_kind = (args.channel, "channel") if args.channel else (args.mask, "mask")
    elif record is not None:
        source, source_kind = record["source"], record.get("source_kind") or "channel"
    else:
        raise _UsageError("give the image to process with --channel NAME or --mask NAME")

    if args.second_image or args.second_mask:
        operand, operand_kind = (
            (args.second_image, "channel") if args.second_image else (args.second_mask, "mask")
        )
    elif record is not None and record.get("operand"):
        operand, operand_kind = record["operand"], record.get("operand_kind") or "channel"
    else:
        operand, operand_kind = None, "channel"

    needs_operand = chain_needs_second_image(resolved)
    if needs_operand and operand is None:
        names = ", ".join(s.op.key for s in resolved if s.op.needs_second_image)
        raise _UsageError(f"{names} needs a second image: give --second-image NAME")
    if operand is not None and not needs_operand:
        raise _UsageError("none of these operations takes a second image")

    return {
        "steps": resolved,
        "source": source,
        "source_kind": source_kind,
        "operand": operand,
        "operand_kind": operand_kind,
    }


def _process_one(path: Path, plan: dict[str, Any], name: str | None):
    from percell4.adapters.hdf5_store import Hdf5DatasetRepository
    from percell4.application.session import Session
    from percell4.application.use_cases.process_channel import ProcessChannel

    repo = Hdf5DatasetRepository()
    session = Session()
    session.set_dataset(repo.open(path))
    return ProcessChannel(repo, session).execute(
        plan["source"],
        [ProcessStep(s.op.key, s.params) for s in plan["steps"]],
        source_kind=plan["source_kind"],
        operand=plan["operand"],
        operand_kind=plan["operand_kind"],
        name=name,
    )


def main(argv: list[str] | None = None) -> int:
    """CLI entry point. Returns the process exit code."""
    parser = _build_parser()
    args = parser.parse_args(argv)
    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.WARNING,
        format="%(levelname)s %(name)s: %(message)s",
    )

    if args.list:
        print("Process operations (--op KEY), grouped as in FIJI's Process menu:")
        print(_operation_index(with_descriptions=True))
        return 0
    if args.describe:
        try:
            print(_describe(args.describe))
        except _UsageError as exc:
            print(f"error: {exc}", file=sys.stderr)
            return 2
        return 0

    try:
        plan = _plan(args)
    except _UsageError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    if not args.paths:
        print("error: give one or more .h5 files or directories", file=sys.stderr)
        return 2

    paths = resolve_paths(args.paths)
    if not paths:
        print("error: no .h5 files matched the given paths", file=sys.stderr)
        return 1

    from percell4.domain.errors import NoChannelError, NoMaskError, ProcessChannelError

    added = skipped = failed = 0
    for path in paths:
        try:
            result = _process_one(path, plan, args.name)
        except (NoChannelError, NoMaskError, ProcessChannelError) as exc:
            skipped += 1
            print(f"[skipped] {path.name}: {exc}")
        except Exception as exc:  # noqa: BLE001 - per-dataset isolation
            failed += 1
            logging.getLogger(__name__).debug("failed on %s", path, exc_info=True)
            print(f"[failed]  {path.name}: {exc}")
        else:
            added += 1
            print(f"[added]   {path.name}: {result.channel_name}")
    print(f"\nTotals: {added} added, {skipped} skipped, {failed} failed")
    return 0 if added else 1


if __name__ == "__main__":
    sys.exit(main())
