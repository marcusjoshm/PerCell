---
title: "feat: FIJI-style Process tools (operations, new-channel saving, Process panel, CLI)"
type: feat
status: active
date: 2026-12-04
branch: fiji-process-tools-core (part 1), then a part-2 branch from development
merge_target: development
---

# FIJI-style Process tools

Add the common filtering and image-processing tools of FIJI's **Process** menu to
PerCell, in two parts:

- **Part 1 (this branch, `fiji-process-tools-core`):** this plan; pure, tested
  domain functions for every operation; one registry describing every operation
  and its parameters; and a use case that saves a result as a **new channel**
  next to the original, recording the operation and parameters.
- **Part 2 (later, from `development` once part 1 is merged):** a **Process**
  task panel in the main window's sidebar and a `percell-batch-process` CLI, both
  built from the registry. Part 1 builds no GUI and no CLI.

Scope chosen 2026-12-04: "Core + FFT and 3D"; output "New channel in dataset";
placement originally "Process menu + CLI", changed the same day to **a Process
sidebar tab** (see Part 2).

Read before writing: `docs/architecture.md`, `docs/CONCEPTS.md`,
`interfaces/cli/batch_add_projection.py` + `application/use_cases/add_projection.py`
(how a derived array is added through the repository),
`application/use_cases/compute_lifetime.py` and `gui/add_layer_dialog._write_layer`
(the two existing "append a derived channel" paths), and `domain/image/gaussian.py`
(`nan_safe_gaussian_filter`, reused here).

---

## 1. Where things live

The registry's import path, the one part 2 builds on:

```python
from percell4.domain.image.process import REGISTRY   # dict[str, Operation], 69 entries
```

```
src/percell4/domain/image/process/        pure: numpy, scipy, scikit-image only
├── __init__.py        public API: REGISTRY, GROUPS, Operation, Param, ProcessStep,
│                      resolve_steps, run_chain, processed_channel_name, provenance helpers,
│                      operations_in_group
├── registry.py        Param / Operation schema, GROUPS, build_registry
├── catalog.py         REGISTRY: one Operation per menu entry, in FIJI's menu order
├── chain.py           ProcessStep, resolve_steps, run_chain, step_label, channel naming
├── provenance.py      the /metadata "channel_provenance" record (JSON), parse / add / replay
├── _util.py           FIJI circular and ellipsoid kernels, NaN helpers, mask helpers
├── basic.py           top level: Smooth ... Enhance Local Contrast
├── noise.py           Noise submenu
├── filters.py         Filters submenu, incl. the 3D filters and Kuwahara
├── binary.py          Binary submenu
├── math_ops.py        Math submenu
├── calculator.py      Image Calculator
├── fft.py             FFT submenu
└── morphology.py      Gray Morphology
src/percell4/domain/io/channel_stack.py   extract one channel from / append one to an
                                          intensity array (pure)
src/percell4/application/use_cases/process_channel.py   ProcessChannel use case
src/percell4/domain/errors.py             + ProcessChannelError
tests/test_domain/test_process/           registry, known values, chains, provenance
tests/test_application/test_process_channel.py
```

The domain layer stays pure (no h5py, Qt or napari), as `pyproject.toml`'s
import-linter contract requires; the use case names only the
`DatasetRepository` port.

## 2. The registry

```python
@dataclass(frozen=True)
class Param:
    name: str                 # snake_case, the keyword the function takes
    kind: "int" | "float" | "bool" | "choice" | "kernel"
    default: Any
    label: str                # widget label (FIJI's wording where it has one)
    minimum / maximum: float | None   # inclusive range for int / float
    choices: tuple[str, ...]  # for "choice"
    help: str                 # tooltip text
    def coerce(value) -> value   # validates and converts (accepts CLI strings too)

@dataclass(frozen=True)
class Operation:
    key: str                  # stable id: CLI name, provenance "op"
    display_name: str         # FIJI's menu text, e.g. "Gaussian Blur..."
    group: str                # one of GROUPS (menu / panel section)
    fn: Callable              # fn(image, **params) or fn(image, operand, **params)
    params: tuple[Param, ...]
    dims: "2d" | "3d"         # 2d: plane op (a stack runs plane by plane); 3d: needs a stack
    input_kind: "image" | "mask"     # mask: every pixel > 0 is foreground
    output_kind: "image" | "mask"    # image: float32; mask: uint8 0/255
    needs_second_image: bool  # Image Calculator, Inverse FFT, Custom Filter
    nan_safe: bool            # NaN pixels do not spread into their neighbours
    description: str          # one line, for tooltips / --help
    name_params: tuple[str, ...]     # parameters shown in the result channel's name
    def resolve_params(params) -> dict   # defaults filled, every value validated
    def apply(image, params=None, operand=None) -> ndarray   # never mutates its input
```

`GROUPS = ("Process", "Noise", "Filters", "Binary", "Math", "FFT", "Morphology")`.
"Process" is the menu's top level (including Image Calculator); the others are
its submenus; Gray Morphology is under Process > Morphology in FIJI. Every
default is validated when the catalog is imported, so a bad entry fails at
import, not in front of a user (the pattern `analysis/registry.py` uses).

Part 2 builds its widgets straight from this: `int`/`float` → spin box with the
range, `bool` → check box, `choice` → combo box, `kernel` → a small text editor;
`group` → section; `display_name` → button text; `description` / `help` →
tooltips; `needs_second_image` → a second-image picker; `dims == "3d"` → enabled
only for a stack; `input_kind == "mask"` → the source picker also lists masks.

## 3. The operations (69)

Keys in brackets. Defaults follow FIJI.

| Group | Operations |
|---|---|
| Process (8) | Smooth [`smooth`], Sharpen [`sharpen`], Find Edges [`find_edges`], Find Maxima [`find_maxima`: prominence, strict, exclude edges, light background; point mask], Enhance Contrast [`enhance_contrast`: saturated %, normalize, equalize], Subtract Background [`subtract_background`: rolling-ball radius, light background, sliding paraboloid, disable smoothing, create background], Enhance Local Contrast (CLAHE) [`enhance_local_contrast`: blocksize, bins, maximum slope], Image Calculator [`image_calculator`: operation, 32-bit result] |
| Noise (7) | Add Noise [`add_noise`], Add Specified Noise [`add_specified_noise`], Salt and Pepper [`salt_and_pepper`], Despeckle [`despeckle`], Remove Outliers [`remove_outliers`: radius, threshold, bright/dark], Remove NaNs [`remove_nans`], ROF Denoise [`rof_denoise`: theta] |
| Filters (16) | Convolve [`convolve`: kernel, normalize], Gaussian Blur [`gaussian_blur`], Median [`median`], Mean [`mean`], Minimum [`minimum`], Maximum [`maximum`], Unsharp Mask [`unsharp_mask`], Variance [`variance`], Top Hat [`top_hat`], Gaussian Blur 3D [`gaussian_blur_3d`], Median 3D [`median_3d`], Mean 3D [`mean_3d`], Minimum 3D [`minimum_3d`], Maximum 3D [`maximum_3d`], Variance 3D [`variance_3d`], Kuwahara Filter [`kuwahara`] |
| Binary (14) | Make Binary [`make_binary`], Convert to Mask [`convert_to_mask`], Erode [`erode`], Dilate [`dilate`], Open [`open`], Close- [`close`], Median [`binary_median`], Outline [`outline`], Fill Holes [`fill_holes`], Skeletonize [`skeletonize`], Distance Map [`distance_map`], Ultimate Points [`ultimate_points`], Watershed [`watershed`], Voronoi [`voronoi`] |
| Math (18) | Add, Subtract, Multiply, Divide, AND, OR, XOR, Min, Max, Gamma, Set, Log, Exp, Square, Square Root, Reciprocal, NaN Background, Abs [`add` ... `abs`; Min/Max are `min`/`max`] |
| FFT (5) | FFT [`fft`], Inverse FFT [`inverse_fft`], Bandpass Filter [`bandpass_filter`: large/small structure, stripe suppression + tolerance, autoscale, saturate], Swap Quadrants [`swap_quadrants`], Custom Filter [`custom_filter`] |
| Morphology (1) | Gray Morphology [`gray_morphology`: radius, element circle/square/cross, operator erode/dilate/open/close] |

Image Calculator and Gray Morphology are one dialog each in FIJI, so they are
one registry entry each with the operation as a parameter. Image Calculator's
operations are Add, Subtract, Multiply, Divide, AND, OR, XOR, Min, Max, Average,
Difference, Copy and Transparent-zero.

Left out, as agreed: Shadows, Batch, Repeat Command, the macro and expression
parsers, Calculator Plus, Multiple Image Processor, FFT Options, Show Circular
Masks, Frangi, Linear Kuwahara.

### Where PerCell differs from FIJI, on purpose

- **Results are float32 channels.** Every image result is float32; mask results
  are 0/255 (uint8 from the function, stored as a float32 channel).
- **FFT keeps the image's shape.** FIJI pads to a power of two; here the
  spectrum has the image's shape so it lines up with the image as a channel.
  The complex transform never leaves a function: **FFT** stores the log power
  spectrum (1..253, zero frequency at the centre); **Inverse FFT** takes the
  original image plus that spectrum (edited or not) as its second image, and
  applies FIJI's editing rules: 0 (filled black) removes those frequencies, 255
  (filled white) keeps only those. An unedited spectrum gives back the image.
  **Bandpass Filter** keeps the mean (FIJI hides the lost mean with autoscale).
- **Subtract Background** is a grey-scale opening by a ball or paraboloid, with
  ImageJ's 3x3 pre-smoothing and shrink-then-interpolate for radii over 10. Close
  to ImageJ's rolling ball, not bit-identical.
- **Make Binary's "default"** threshold is IsoData (FIJI's "Default" is a variant).
- **Find Maxima** outputs "Single Points" only; prominence is skimage's h-maxima;
  "exclude edges" drops maxima on the border.
- **Binary ops** use FIJI's Binary Options semantics (`iterations`, `count`),
  pixels beyond the edge counting as background ("pad edges" off).
- **Add Noise / Salt and Pepper** take a `seed` (default 0) so a recorded result
  reproduces exactly; on a stack each plane gets `seed + plane`.
- **NaN:** Gaussian Blur (and 3D), Mean (and 3D), Variance (and 3D), Unsharp Mask,
  Subtract Background, CLAHE, Enhance Contrast, ROF, FFT ops, Math, Image
  Calculator and Remove NaNs treat NaN as missing (`nan_safe=True`). Rank
  filters other than Mean and Variance propagate NaN, as in ImageJ.

## 4. How a result becomes a new channel

`ProcessChannel(repo, session).execute(source, steps, *, source_kind="channel",
operand=None, operand_kind="channel", name=None)`:

1. **Resolve** the steps against the registry (`resolve_steps`): unknown keys and
   bad parameters fail before any pixel is read. Steps may be `ProcessStep`, a
   bare key, `(key, params)` or `{"op": key, "params": {...}}`, so a CLI or a
   stored record can pass them directly. A short chain is just several steps;
   each step's output feeds the next.
2. **Check** the dataset: the source (a channel, or a Mask with
   `source_kind="mask"`) and any second image exist; a chain with a 3D step needs
   a stack (a time-lapse channel is `(T, H, W)`; a single-timepoint dataset's
   channels are 2D, so 3D filters are refused with a message saying so); the
   result name is free. The name is `<channel> · <operation> <key params>`, e.g.
   `GFP · Gaussian Blur sigma=2`, one `·` segment per step
   (`GFP · Median radius=1 · Find Edges`); `name=` overrides it.
3. **Compute, then write.** This follows the existing derived-channel path
   (Compute Lifetime, the Add Layer dialog's Channel branch): the result is
   appended as one more channel slice in **every** stored intensity projection
   with `DatasetRepository.rewrite_projections`, and `channel_names` /
   `n_channels` are updated in `/metadata`. Each projection's result is computed
   from that projection's own copy of the source, so the `max` projection holds
   the processed max image and `mean` the processed mean image. It runs in two
   passes: the first computes every projection's result and writes nothing, the
   second appends them, so an operation error leaves the dataset untouched. The
   z-series is untouched (a derived channel has no Z axis, like every channel
   added after import). Processing reads the stored full-resolution arrays, not
   a binned view.
4. **Record.** `/metadata` attribute `channel_provenance` holds a JSON object
   (the JSON-in-an-attribute form the stitch provenance already uses) mapping
   each processed channel to its record:

   ```json
   {"GFP · Gaussian Blur sigma=2": {
       "kind": "process", "source": "GFP", "source_kind": "channel",
       "operand": null, "operand_kind": null,
       "steps": [{"op": "gaussian_blur", "params": {"sigma": 2.0}}],
       "created_at": "2026-12-04T12:00:00+00:00", "percell_version": "..."}}
   ```

   Every parameter is recorded, defaults included, so changing a default later
   does not change what a record means. `steps_from_record(record)` turns it
   back into steps; `execute(record["source"], steps_from_record(record))`
   reproduces the channel (tested).
5. **Refresh** the Session's channel list (`refresh_resource_lists`), so the
   channel selector and viewer pick the new channel up, as other Creators do.

The original channel is never changed: it is copied out of each projection,
processed, and the result concatenated after the existing channels (tested
byte-for-byte). Errors are `NoDatasetError`, `NoChannelError` / `NoMaskError`,
`ProcessChannelError` (name taken, second image missing or not wanted, stack
needed), or `ValueError` / `KeyError` for bad steps; in every case the dataset
is unchanged.

## 5. Part 2: Process task panel and `percell-batch-process` CLI

Not built in part 1. Branch from `development` after part 1 merges.

### Process task panel (sidebar tab)

Process becomes a **tab in the main (orchestrator) window's left sidebar**, a
task panel like the others in `src/percell4/interfaces/gui/task_panels/`, placed
between Segmentation and Analysis:

    I/O, Viewer, Segmentation, Process, Analysis, FLIM, Workflows, Batch Tools, Data, Advanced

- New `src/percell4/interfaces/gui/task_panels/process_panel.py`, added to the
  `categories` list in `interfaces/gui/main_window.py` (today
  `("Segmentation", ...)` is followed directly by `("Analysis", ...)`; insert
  `("Process", self._create_process_panel)` between them). Inserting shifts the
  index of every later tab: `_batch_tools_index` is found by name and is safe;
  anything else that addresses a sidebar position by number must be checked.
- The panel groups the tools as FIJI's Process menu does: one collapsible
  section per `GROUPS` entry (`operations_in_group(group)`), each operation a
  button labelled `display_name`, tooltip `description`. Choosing one opens a
  parameter form generated from `op.params` (widget per `Param.kind`, ranges
  from `minimum`/`maximum`, defaults from `default`), a source picker (channels,
  plus masks when `input_kind == "mask"`), a second-image picker when
  `needs_second_image`, and a name field pre-filled with
  `processed_channel_name(source, resolve_steps([...]))`. 3D entries are
  disabled on a single-timepoint dataset.
- **Run** calls `ProcessChannel(repo, session).execute(...)` off the GUI thread
  (the existing worker pattern), then shows the result in the viewer the way
  Compute Lifetime does. Errors are shown with the use case's message. A live
  preview, if added, uses a Preview layer (CONCEPTS.md), never a stored channel.
- Optional: a small "chain" list to queue several steps before Run (the use case
  already takes a list).

### `percell-batch-process` CLI

Headless front-end, the same use case per dataset, following
`batch_add_projection.py` and the shared `_batch_report` helpers:

    percell-batch-process /data/h5/ --channel GFP --op gaussian_blur --param sigma=2
    percell-batch-process a.h5 b.h5 --channel GFP --op median --param radius=1 --op find_edges
    percell-batch-process /data/h5/ --channel GFP --op image_calculator \
        --param operation=subtract --second-image DAPI
    percell-batch-process /data/h5/ --list            # operations, from REGISTRY
    percell-batch-process --describe bandpass_filter  # its parameters and defaults

- `--op` repeats to build a chain; each `--param name=value` applies to the
  preceding `--op` and goes through `Param.coerce` (so `true`/`false`, numbers
  and kernels given as text all work). `--mask NAME` instead of `--channel` for
  binary ops on a mask; `--name` overrides the channel name.
- Optional `--from-record DATASET.h5:CHANNEL` replays a stored provenance record
  on other datasets (`steps_from_record`).
- Per-dataset isolation and exit codes as the other batch commands: a missing
  channel or taken name is reported per dataset and the batch continues.
- **Module name:** `interfaces/cli/batch_process.py` already exists (it backs
  `percell-batch-cellpose-laptrack`), so the new module must be named
  differently, e.g. `interfaces/cli/batch_process_image.py`, with
  `percell-batch-process = "percell4.interfaces.cli.batch_process_image:main"`
  in `pyproject.toml`. Add it to `docs/cli.md`.

## 6. Follow-ups noticed, not in either part

- Renaming or deleting a channel does not yet carry its `channel_provenance`
  record along; the record is harmless when stale (keyed by name, read
  tolerantly) but should follow a rename and be dropped on delete.
- 3D filters across a kept **z-series** (rather than a time-lapse stack) would
  need a derived z-series plus re-projection; out of scope here.
- Saving a binary result as a **Mask** instead of a channel would be a small
  extension of the use case (`write_mask` instead of `rewrite_projections`).

## 7. Verification (part 1)

- `python -c "from percell4.domain.image.process import REGISTRY; print(len(REGISTRY))"` → 69.
- `tests/test_domain/test_process/test_registry.py`: the card's 69 operations map
  one-to-one onto the registry; schema checks; for every operation: shape,
  dtype, no input mutation, mask outputs only 0/255; NaN-safe ops do not spread
  NaN; plane ops run per plane on a stack; 3D ops refuse a plane.
- `tests/test_domain/test_process/test_known_values.py`: one known-value check
  per operation, with a test that fails if an operation lacks one.
- `tests/test_domain/test_process/test_chain_and_provenance.py`: chains, names,
  provenance round trip, channel-stack helpers.
- `tests/test_application/test_process_channel.py`: new channel appears, original
  untouched in every projection, parameters recorded and replayable, errors
  leave the dataset unchanged, second image, mask source, time-lapse 2D and 3D.
- Full `pytest -q` shows no new failures against `development`;
  `ruff check src tests` is clean.
