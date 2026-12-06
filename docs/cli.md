# Command-line Tools

PerCell ships 16 headless console scripts: one imports multi-dimensional microscopy files into `.h5` datasets, and the rest run batch operations across `.h5` datasets. All of them install on `PATH` from `pip install -e .`. The pre-0.5 `percell4-*` names still work as aliases of the same tools and will be removed in a later release.

The thirteen batch and inspection tools documented below share these conventions (the [two development harnesses](#development-harnesses) at the end of this page are dev-time tools and follow their own, noted there):

- **Positional `paths`** accept one or more `.h5` files or directories. Directories are globbed non-recursively for `*.h5`.
- **`--dry-run`** (where supported) classifies each dataset as a live run would but does not mutate files. Use it on destructive operations to audit what will change.
- **`--quiet`** (where supported) suppresses per-item detail lines. The per-dataset summary and final totals always print. `percell-batch-threshold`, `percell-batch-measure`, and `percell-inspect` have no `--quiet`.
- **`--verbose`** enables DEBUG logging, with a `-v` short form everywhere except `percell-batch-threshold` and `percell-batch-measure`, which accept only the long form. `percell-inspect` has neither.
- **Exit codes:** `0` if at least one dataset made progress, `1` if every dataset was skipped or failed, `2` on argparse / validation failure (no I/O performed).
- **GUI files first.** Close any open PerCell4 GUI session against the target files before running — the batch tools write to the same `.h5` files the GUI reads.

Every tool also runs as a module (`python -m percell4.interfaces.cli.<module>`), which is what the in-app Batch Tools Console uses — see [Modules without an entry point](#modules-without-an-entry-point).

## Command index

| Command | What it does | |
|---|---|---|
| `percell-batch-cellpose-laptrack` | Compress TIFFs, segment every timepoint with Cellpose, track with laptrack. | [↓](#percell-batch-cellpose-laptrack--headless-compress--segment--track) |
| `percell-batch-export` | Export dataset layers as TIFFs into a target directory. | [↓](#percell-batch-export--tiff-export) |
| `percell-batch-phasor` | Compute FLIM phasor maps and the wavelet filter in place. | [↓](#percell-batch-phasor--compute-phasor--wavelet-filter) |
| `percell-batch-phasor-masks` | Fit a GMM phasor ellipse and write two dual-threshold masks per channel. | [↓](#percell-batch-phasor-masks--fit-gmm-ellipse--write-dual-threshold-masks) |
| `percell-batch-export-phasor` | Render the cached phasors to publication-style PNGs. | [↓](#percell-batch-export-phasor--export-cached-phasors-as-pngs) |
| `percell-batch-whole-field` | Create a `/labels/whole_field` baseline gating layer. | [↓](#percell-batch-whole-field--whole-field-segmentation) |
| `percell-batch-rename` | Rename a channel, mask, or segmentation across many datasets. | [↓](#percell-batch-rename--rename-a-resource-across-datasets) |
| `percell-batch-delete` | Delete one named resource, or every resource of a kind, across datasets. | [↓](#percell-batch-delete--delete-resources-across-datasets) |
| `percell-batch-describe` | Set, append to, or clear the in-file experiment description. | [↓](#percell-batch-describe--set-the-experiment-description-across-datasets) |
| `percell-batch-threshold` | Run one thresholding round and write `/masks` + `/groups` back. | [↓](#percell-batch-threshold--headless-grouped-thresholding) |
| `percell-batch-measure` | Measure existing masks and export a timestamped run folder of CSVs. | [↓](#percell-batch-measure--measure--particle-analysis--csv-export) |
| `percell-inspect` | Print (or JSON-dump) each dataset's metadata, description, and layers. | [↓](#percell-inspect--print-dataset-metadata--layers) |
| `percell-import` | Import multi-dimensional files (channels, z, time inside one file): OME-TIFF, plain multipage TIFF and OME-Zarr natively, other formats through Bio-Formats. | [↓](#percell-import--import-multi-dimensional-files-and-ome-zarr-stores) |
| `percell-batch-add-projection` | Add a max, mean or sum projection computed from a dataset's stored z-series. | [↓](#percell-batch-add-projection--add-a-projection-from-the-stored-z-series) |
| `percell-batch-process` | Run a FIJI-style Process operation (or a short chain) and save the result as a new channel. | [↓](#percell-batch-process--fiji-style-process-operations-across-datasets) |
| `percell-batch-validate-puncta` | **Dev harness.** Race puncta detectors against ground truth and lock a winner. | [↓](#percell-batch-validate-puncta--race-puncta-detectors-against-ground-truth) |
| `percell-window-bakeoff` | **Dev harness.** Score auto-window-size finders against the SG-mask IoU oracle. | [↓](#percell-window-bakeoff--score-auto-window-size-finders-against-the-sg-mask-oracle) |

## `percell-batch-cellpose-laptrack` — headless compress + segment + track

End-to-end headless pipeline for multi-timepoint experiments: compress TIFFs, run Cellpose on every timepoint, then track cells across time with laptrack (unless `--no-track`). Each source is either a **TIFF source directory** (imported to `<output-dir>/<source_dirname>.h5`) or an **already-compressed `.h5`** (the compress step is skipped). It exposes the full GUI Segment-tab Cellpose controls so headless runs reproduce interactive tuning, and is designed for overnight batch runs on a remote workstation.

**Inputs and output.** TIFF directory sources require `--output-dir` (each `<source_dirname>.h5` lands there). For an `.h5` source, omit `--output-dir` to **segment it in place**, or pass `--output-dir` to **copy it there first** and segment the copy (the original is left untouched). Time-lapse datasets are tracked unless `--no-track`; `--skip-segmentation` instead runs laptrack on an existing segmentation only (no Cellpose).

```bash
percell-batch-cellpose-laptrack SOURCES [--output-dir DIR] [options]
```

| Option | Purpose |
|---|---|
| `sources` | One or more dataset TIFF source directories and/or `.h5` files (positional, **required**). |
| `--output-dir OUTPUT_DIR` | Directory for the output `.h5` files. **Required for TIFF directory sources.** For `.h5` sources: omit to segment in place, or give it to copy-then-segment. |
| `--seg-channel SEG_CHANNEL` | Channel name to segment. Default: first channel. Matched against `--channel-names` when given. |
| `--channel-names CHANNEL_NAMES` | Comma-separated names to rename the imported channels, in order (e.g. `'DAPI,GFP,RFP'`). Must match the imported channel count. |
| `--seg-name SEG_NAME` | Name for the segmentation layer. Default: `cellpose_<n_cells>`. With `--skip-segmentation`, this is the **existing** segmentation layer to track (required). |
| `--skip-segmentation` | Skip Cellpose and only run laptrack on an existing segmentation. Requires `--seg-name` (the existing `(T,H,W)` layer) and a time-lapse dataset. |
| `--cellpose-model {cpsam_v2,cpsam,cpdino,cpdino-vitb}` | Cellpose 4.x model. Default: `cpsam_v2` (improved CellposeSAM — better in low-contrast regions). `cpsam` = original; `cpdino` / `cpdino-vitb` = DINOv3 backbones (vitb is smaller). Requires cellpose >= 4.2. |
| `--cellpose-diameter CELLPOSE_DIAMETER` | Cell diameter in pixels; `0` = auto-detect. Default: `30`. |
| `--gpu` | Use GPU for Cellpose. |
| `--device DEVICE` | Explicit torch device for Cellpose (e.g. `xpu`, `cuda:1`). Overrides the device stored in the launcher's Advanced panel; omit to use that stored setting. Only applies with `--gpu`. An unusable device falls back to CPU with a warning on stderr. |
| `--flow-threshold FLOW_THRESHOLD` | Flow error threshold; higher = more permissive. Default: `0.4`. |
| `--cellprob-threshold CELLPROB_THRESHOLD` | Cell probability threshold. Default: `0.0`. |
| `--min-size MIN_SIZE` | Minimum cell size in pixels. Default: `15`. |
| `--saturation SATURATION` | Saturation % for an ImageJ-style Enhance Contrast LUT applied to the segmentation channel before Cellpose; `0` disables. Default: `1`. The on-disk `/intensity` is never modified. |
| `--blur-sigma BLUR_SIGMA` | Gaussian blur sigma applied after the saturation LUT and before Cellpose; `0` disables. Default: `0`. The on-disk `/intensity` is never modified. |
| `--no-remove-edge-cells` | Keep cells touching the image border (default: remove them). |
| `--edge-margin EDGE_MARGIN` | Pixels from the border counted as edge when removing edge cells. Default: `0` (strict border-touching). |
| `--no-track` | Skip tracking even for time-lapse datasets. |
| `--quiet` | Suppress per-dataset progress lines. |
| `--verbose`, `-v` | Enable DEBUG logging. |
| `--projection {max,mean,sum}` | Z-projection to read intensity from. Default: `max` when the dataset holds it, else its only projection. A dataset holding several projections and no `max` fails with a message naming them until you pass this; the other datasets still run. Datasets imported before projections were named read their one image either way. |

The Cellpose defaults match the GUI Segment tab with two exceptions, so pass them explicitly when you want a headless run to reproduce an interactive one: `--cellpose-diameter` defaults to `30`, where the GUI Segment tab seeds `300`; and `--gpu` is off unless passed, where the GUI's **Use GPU** checkbox starts checked.

Examples:

```bash
percell-batch-cellpose-laptrack /scratch/tiffs/dish_1/ /scratch/tiffs/dish_2/ --output-dir /scratch/h5/
percell-batch-cellpose-laptrack /scratch/tiffs/timelapse_a/ --output-dir /scratch/h5/ --gpu --cellpose-diameter 240
# Re-segment an already-compressed .h5 in place with tuned thresholds:
percell-batch-cellpose-laptrack /scratch/h5/dish_1.h5 --cellprob-threshold -1.0 --saturation 2.0
# Copy an .h5 elsewhere, then segment the copy (original untouched):
percell-batch-cellpose-laptrack /scratch/h5/dish_1.h5 --output-dir /scratch/h5_reseg/
# Track-only: re-run laptrack on an existing segmentation, no Cellpose:
percell-batch-cellpose-laptrack /scratch/h5/movie.h5 --skip-segmentation --seg-name cellpose_88
# Verbose: surface Cellpose/laptrack native logs + per-frame timing:
percell-batch-cellpose-laptrack /scratch/h5/movie.h5 --verbose
```

## `percell-batch-export` — TIFF export

Batch-export dataset layers as TIFFs across one or more `.h5` files. For each input dataset it writes one TIFF per intensity channel, per `/labels/<name>`, and per `/masks/<name>` into `--output-dir`, using a flat `<h5_stem>_<layer>.tif` layout (no per-dataset subfolders). The GUI equivalent lives at `I/O` → **Export Images**.

Exports are written into the target directory rather than in place; the source `.h5` files are never modified. The output directory is created if missing, and existing files with matching names are overwritten silently — point `--output-dir` at a fresh directory to preserve prior runs. Phasor, lifetime, and decay arrays are **not** exported (use the phasor-npz export for those). Per-dataset status headers and final totals always print.

```bash
percell-batch-export PATHS --output-dir DIR [options]
```

| Option | Purpose |
|---|---|
| `paths` | One or more `.h5` files, or directories containing `.h5` files. Directories are globbed non-recursively (`*.h5`). Positional, **required**. |
| `--output-dir OUTPUT_DIR`, `-o OUTPUT_DIR` | Target directory for the `.tif` outputs. Created if missing; existing files with matching names are overwritten. **Required.** |
| `--quiet` | Suppress per-dataset error detail lines. Per-dataset status headers and final totals always print. |
| `--view-bin N` | Bin factor applied to every layer at read time. Default `1` (native resolution — the established export contract). `N > 1` produces downsampled TIFFs using the same lens the GUI applies for `view_bin=N` (`sum_bin_2d` for intensity, `mode_labels` for `/labels`, `majority_vote_mask` for `/masks`). Output filenames are unchanged regardless of bin — track the value yourself (e.g. `--output-dir out_bin4/`) if you mix runs. |
| `--verbose`, `-v` | Enable DEBUG logging. |
| `--projection {max,mean,sum}` | Z-projection to read intensity from. Default: `max` when the dataset holds it, else its only projection. A dataset holding several projections and no `max` fails with a message naming them until you pass this; the other datasets still run. Datasets imported before projections were named read their one image either way. |

Examples:

```bash
# Native-resolution export of two datasets
percell-batch-export dish_1.h5 dish_2.h5 --output-dir /tmp/exports

# Every .h5 in a directory, suppressing per-dataset error detail
percell-batch-export *.h5 --output-dir out/ --quiet

# Globbed directory, downsampled to match the GUI's view-bin 4 lens
percell-batch-export /scratch/dishes/ --output-dir ~/exports/ --view-bin 4
```

## `percell-batch-phasor` — compute phasor + wavelet filter

Batch-computes phasor and applies the wavelet filter across one or more `.h5` datasets. For every channel under `/decay/*` it computes the phasor `(g, s)` maps and applies the wavelet filter, writing `/phasor/<ch>/g`, `/s`, `g_filtered`, `s_filtered`, and `lifetime_filtered` in place into each dataset. Paths may be individual `.h5` files or directories, which are globbed non-recursively (`*.h5`).

Channels with an existing `/phasor/<ch>/g` are skipped unless `--overwrite` is set. Channels missing calibration (`flim_cal_phase_<ch>`, `flim_cal_mod_<ch>`, `flim_frequency_mhz`) are skipped with a clear report line. With `--remove`, the tool runs in inverse mode and deletes `/phasor/<ch>/` instead of computing. The per-dataset summary line and final totals always print, even under `--quiet`.

```bash
percell-batch-phasor PATHS [options]
```

| Option | Purpose |
|---|---|
| `paths` | One or more `.h5` files, or directories containing `.h5` files. Directories are globbed non-recursively (`*.h5`). **Required.** |
| `--filter-level FILTER_LEVEL` | Wavelet filter level (1..30). Default: `9`. |
| `--wavelet-method {leelab,paper}` | Wavelet algorithm preset. `leelab` (default) is the reference `ComplexWaveletFilter.py` shrinkage with the paper's Anscombe transform (clamp after +3/8, algebraic inverse; pass `--wavelet-param anscombe_clamp=before --wavelet-param inverse_anscombe=exact` to reproduce the script to the bit); `paper` is the strict Wang et al. 2021 BiShrink (MAD from the finest-level ±45° bands, σ² threshold divided by the local signal std, 7×7 window, no regulariser, algebraic inverse Anscombe). |
| `--wavelet-param KEY=VALUE` | Override one lever of the chosen preset (repeatable). Keys: `noise_bands` (`all`, `finest_diagonal`), `sigma_exponent` (float), `local_variance` (`gate`, `divide`), `regularize` (bool), `window_radius` (int, `0` = LeeLab rule), `biort` (`Legall`, `near_sym_a`, `near_sym_b`), `anscombe_clamp` (`before`, `after`), `inverse_anscombe` (`exact`, `algebraic`), `shrink_coarsest` (bool). The preset with any lever moved is stamped on the dataset as `custom`. |
| `--overwrite` | Recompute channels even when `/phasor/<ch>/g` already exists. Default: skip channels with existing phasor. |
| `--remove` | Inverse mode: delete `/phasor/<ch>/` (all of g, s, g_filtered, s_filtered, lifetime_filtered) for every channel in each dataset instead of computing. Mutually exclusive with `--overwrite`. `--filter-level` is ignored when `--remove` is set. |
| `--quiet` | Suppress per-channel skip / error detail lines. The per-dataset summary line and final totals always print. |
| `--verbose`, `-v` | Enable DEBUG logging. |

Examples:

```bash
percell-batch-phasor dish_1.h5 dish_2.h5
percell-batch-phasor /scratch/dishes/ --filter-level 5
percell-batch-phasor *.h5 --overwrite --quiet
percell-batch-phasor *.h5 --wavelet-method paper
percell-batch-phasor *.h5 --wavelet-method paper --wavelet-param regularize=true
percell-batch-phasor /scratch/dishes/ --remove
```

## `percell-batch-phasor-masks` — fit GMM ellipse + write dual-threshold masks

Batch-fits a phasor ellipse and writes two dual-threshold phasor masks per channel across one or more `.h5` datasets. For each requested channel of each dataset, it fits a single-cluster GMM ellipse on the phasor cloud above `--t-fit`, then writes two intensity-thresholded ellipse-membership masks (`--t-mask-a → suffix-a`, `--t-mask-b → suffix-b`) directly into that input file in place (there is no copy / `--output-dir` mode). It reads unfiltered `/phasor/<ch>/g` and `/s` — wavelet-filtered maps are never used here, matching the manual recipe. When a dataset lacks pre-computed phasor maps, they are computed on the fly using the same primitives `percell-batch-phasor` uses.

Up-front validation: every requested channel must be present in every dataset; suffixes must be non-empty and must differ; no mask name may collide with an existing channel name in any dataset. Validation failures exit `2` without performing any I/O. Close any open PerCell4 GUI session against the target files before running, and use `--dry-run` to audit the planned writes first.

```bash
percell-batch-phasor-masks PATHS --channels CHANNELS [options]
```

| Option | Purpose |
|---|---|
| `paths` | One or more `.h5` files, or directories containing `.h5` files. Directories are globbed non-recursively (`*.h5`). |
| `--channels CHANNELS [CHANNELS ...]` | One or more channel names to fit. Every channel must be present (in both `metadata.channel_names` and `/decay/`) in every input dataset. **Required.** |
| `--t-fit T_FIT` | Intensity threshold defining the GMM fit subset. Default: `10.0`. |
| `--t-mask-a T_MASK_A` | Intensity threshold applied to mask-a after the ellipse-membership step. Default: `0.0`. |
| `--t-mask-b T_MASK_B` | Intensity threshold applied to mask-b after the ellipse-membership step. Default: `5.0`. |
| `--suffix-a SUFFIX_A` | Suffix appended to each channel name for mask-a. Default: `_phasor_1`. |
| `--suffix-b SUFFIX_B` | Suffix appended to each channel name for mask-b. Default: `_phasor_5`. |
| `--roi-source TARGET=SOURCE` | Use `SOURCE`'s fitted ROI for `TARGET`. Repeat the flag for multiple targets. `SOURCE` must itself be self-fitting (not appear as a target in any other `--roi-source`). Treatment-group comparisons (e.g. Untreated → As-treated) use this to share a single ROI across the cohort. |
| `--dry-run` | Print the planned operations and exit `0` without performing any phasor / mask I/O. |
| `--quiet` | Suppress per-channel skip / error detail lines. The per-dataset summary line and final totals always print. |
| `--verbose`, `-v` | Enable DEBUG logging. |

Examples:

```bash
# Self-fit ellipse per dataset, default thresholds + suffixes
percell-batch-phasor-masks dish_1.h5 dish_2.h5 --channels mNG mScarlet

# Shared ROI across a treatment cohort
percell-batch-phasor-masks untreated_a.h5 AsTreated_a.h5 AsTreated_b.h5 \
    --channels mNG \
    --roi-source AsTreated_a.h5=untreated_a.h5 \
    --roi-source AsTreated_b.h5=untreated_a.h5

# Custom thresholds, quiet output
percell-batch-phasor-masks *.h5 --channels DAPI --t-mask-a 1.0 --t-mask-b 10.0 --quiet

# Audit a planned run without writing
percell-batch-phasor-masks /scratch/dishes/ --channels mNG --t-fit 20.0 --dry-run
```

## `percell-batch-export-phasor` — export cached phasors as PNGs

Renders the phasor cache to PNG images across one or more `.h5` datasets. For each dataset it writes one raw PNG per channel under `/phasor/<ch>` (`<h5_stem>_<ch>_phasor.png`) and, for every channel that also has `g_filtered` + `s_filtered`, one filtered PNG (`<h5_stem>_<ch>_phasor_filtered.png`). Each image mirrors the GUI phasor window: intensity-weighted 2D histogram, universal semicircle overlay, labeled G/S axes. This is the tool for pulling publication-ready phasor plots out of a batch without opening each dataset in the GUI.

Read-only with respect to the `.h5` files — nothing is written back into the datasets, so it is safe to run against files a GUI session has open. It does **not** compute phasors: channels with no `/phasor/<ch>/g` are reported as skipped, so run `percell-batch-phasor` first. Outputs use a flat layout (no per-dataset subfolders) and existing files at those paths are overwritten silently — point `--output-dir` at a fresh directory to preserve prior runs. The output directory is probed for writability up front, so a bad path fails fast before any dataset is processed.

```bash
percell-batch-export-phasor PATHS --output-dir DIR [options]
```

| Option | Purpose |
|---|---|
| `paths` | One or more `.h5` files, or directories containing `.h5` files. Directories are globbed non-recursively (`*.h5`). **Required.** |
| `--output-dir OUTPUT_DIR`, `-o OUTPUT_DIR` | Target directory for the `.png` outputs. Created if missing. Existing files with matching names are overwritten. **Required.** |
| `--quiet` | Suppress per-channel error / skip / empty detail lines. Per-dataset status headers and final totals always print. |
| `--verbose`, `-v` | Enable DEBUG logging. |

Examples:

```bash
percell-batch-export-phasor dish_1.h5 dish_2.h5 --output-dir /tmp/phasors
percell-batch-export-phasor /scratch/dishes/ --output-dir ~/phasors/
percell-batch-export-phasor *.h5 --output-dir out/ --quiet
```

## `percell-batch-whole-field` — whole-field segmentation

Creates `/labels/whole_field` (every pixel = 1) in each input `.h5` dataset, mutating each file in place. Useful as a baseline gating layer for whole-field measurements or as a default segmentation before per-cell Cellpose runs. Shape is taken from `/metadata.native_shape`, falling back to the first `/decay/<channel>` if absent. Pre-existing `/labels/whole_field` is silently overwritten.

Each dataset is classified as succeeded or failed and tallied into a final totals line. Use `--dry-run` to get that same classification without touching any file. Close any open PerCell4 GUI session against the target files before running.

```bash
percell-batch-whole-field PATHS [options]
```

| Option | Purpose |
|---|---|
| `paths` | One or more `.h5` files, or directories containing `.h5` files. Directories are globbed non-recursively (`*.h5`). **Required.** |
| `--dry-run` | Classify each dataset as succeeded / failed exactly as a live run would, but do not mutate any file. |
| `--quiet` | Suppress per-resource detail lines. The per-dataset summary line and final totals always print. |
| `--verbose`, `-v` | Enable DEBUG logging. |

Examples:

```bash
percell-batch-whole-field dish_1.h5 dish_2.h5
percell-batch-whole-field /scratch/dishes/ --dry-run
```

## `percell-batch-rename` — rename a resource across datasets

Renames `(kind, old_name) → new_name` in place in each input `.h5`. Datasets that don't have the source name are reported as skipped, not failed. Datasets where the target name already exists are recorded as per-dataset errors — the batch continues to the next file rather than aborting. Close any open PerCell4 GUI session against the target files first; the batch CLI writes to the same `.h5` files the GUI reads.

Channel renames go through `DatasetStore.rename_channel`, which moves `/decay/<name>`, `/phasor/<name>`, and updates `/metadata.channel_names` plus the per-channel FLIM calibration attrs together. Masks and segmentations go through `DatasetStore.rename_item` against `/masks/<name>` and `/labels/<name>` respectively.

```bash
percell-batch-rename PATHS --kind {channel,mask,segmentation} --from-name FROM_NAME --to-name TO_NAME [options]
```

| Option | Purpose |
|---|---|
| `paths` | One or more `.h5` files, or directories containing `.h5` files. Directories are globbed non-recursively (`*.h5`). **Required.** |
| `--kind {channel,mask,segmentation}` | Resource kind to rename. Choices: `channel`, `mask`, `segmentation`. **Required.** |
| `--from-name FROM_NAME` | Current name of the resource in each `.h5`. **Required.** |
| `--to-name TO_NAME` | New name to rename the resource to. **Required.** |
| `--dry-run` | Classify each dataset as succeeded / skipped / failed exactly as a live run would, but do not mutate any file. |
| `--quiet` | Suppress per-resource skip / error detail lines. The per-dataset summary line and final totals always print. |
| `--verbose`, `-v` | Enable DEBUG logging. |

Examples:

```bash
percell-batch-rename dish_1.h5 dish_2.h5 \
    --kind channel --from-name mScar --to-name mScarlet
percell-batch-rename /scratch/dishes/ \
    --kind mask --from-name thresh_old --to-name thresh_new
percell-batch-rename *.h5 \
    --kind segmentation --from-name cellpose_qc \
    --to-name cp_mask --dry-run
```

## `percell-batch-delete` — delete resources across datasets

Deletes either a single named resource (`--name`) or every resource of the given kind (`--all`) — a channel, mask, segmentation, or FLIM phasor/wavelet resource — in each input `.h5`. The two flags are mutually exclusive and exactly one is required. Edits happen in place; datasets that don't have the resource are reported as skipped, not failed. Use `--dry-run` first on destructive operations to classify each dataset (succeeded / skipped / failed) exactly as a live run would without mutating any file.

Channel deletes go through `DatasetStore.delete_channel`, which removes `/decay/<name>`, `/phasor/<name>`, the `channel_names` metadata entry, and the per-channel FLIM calibration attrs together. Masks and segmentations go through `DatasetStore.delete_item` against `/masks/<name>` and `/labels/<name>`.

FLIM phasor resources are keyed by CHANNEL name: `--kind phasor` removes the whole `/phasor/<channel>` group (base g/s and the wavelet output), while `--kind wavelet` removes only the wavelet output (`g_filtered`/`s_filtered`/`lifetime_filtered`), keeping the base phasor. Close any open PerCell4 GUI session against the target files before running — the batch CLI writes to the same `.h5` files the GUI reads.

```bash
percell-batch-delete PATHS --kind {channel,mask,segmentation,phasor,wavelet} (--name NAME | --all) [options]
```

| Option | Purpose |
|---|---|
| `paths` | One or more `.h5` files, or directories containing `.h5` files. Directories are globbed non-recursively (`*.h5`). |
| `--kind {channel,mask,segmentation,phasor,wavelet}` | Resource kind to delete. For `phasor`/`wavelet` the resource is keyed by channel name. **Required.** |
| `--name NAME` | Name of the resource to delete in each `.h5`. For `--kind phasor`/`wavelet` this is the CHANNEL name (e.g. `mNG`). Mutually exclusive with `--all`; exactly one of `--name` / `--all` is required. |
| `--all` | Delete every resource of the given `--kind` found in each `.h5`. Channels are enumerated from `metadata.channel_names`; masks from `/masks/*`; segmentations from `/labels/*`. Mutually exclusive with `--name`. Combine with `--dry-run` to audit which resources will be removed before running. |
| `--dry-run` | Classify each dataset as succeeded / skipped / failed exactly as a live run would, but do not mutate any file. |
| `--quiet` | Suppress per-resource skip / error detail lines. The per-dataset summary line and final totals always print. |
| `--verbose`, `-v` | Enable DEBUG logging. |

Examples:

```bash
# Delete one named resource per dataset
percell-batch-delete dish_1.h5 dish_2.h5 \
    --kind segmentation --name cellpose_qc
percell-batch-delete /scratch/dishes/ \
    --kind mask --name thresh_488 --dry-run

# Delete a FLIM phasor (by channel name); wavelet keeps the base phasor
percell-batch-delete *.h5 --kind phasor --name mNG --dry-run
percell-batch-delete *.h5 --kind wavelet --all

# Delete EVERY resource of a kind
percell-batch-delete /scratch/dishes/ --kind mask --all --dry-run
percell-batch-delete *.h5 --kind channel --all
```

## `percell-batch-describe` — set the experiment description across datasets

Sets, appends to, or clears the free-text **experiment description** stored inside each input `.h5`. The description is where the sample, its preparation, the experimental condition, and anything else worth recognising later actually lives — the filename can't hold a sentence. Because it is stored in the file, it travels with the dataset through copies and moves.

Exactly one verb is required, so a run can never write without saying what it is doing. `--set` replaces whatever is there; `--append` adds the new text below the existing text separated by a blank line; `--clear` removes the description. Setting or appending empty text clears rather than storing a blank placeholder. Datasets with no description to clear are reported as skipped, not failed. Close any open PerCell4 GUI session against the target files first; the batch CLI writes to the same `.h5` files the GUI reads.

The `--append` verb is what makes a whole experiment cheap to label: run it once over the folder with the prep and condition every dish shares, then add each dish's own detail on top.

```bash
percell-batch-describe PATHS (--set TEXT | --append TEXT | --clear) [options]
```

| Option | Purpose |
|---|---|
| `paths` | One or more `.h5` files, or directories containing `.h5` files. Directories are globbed non-recursively (`*.h5`). **Required.** |
| `--set TEXT` | Replace each dataset's description with `TEXT`. Mutually exclusive with `--append` / `--clear`; exactly one verb is required. |
| `--append TEXT` | Add `TEXT` below each dataset's existing description, separated by a blank line. Appending to a dataset with no description writes `TEXT` alone. |
| `--clear` | Remove each dataset's description entirely. |
| `--dry-run` | Classify each dataset as succeeded / skipped / failed exactly as a live run would, but do not mutate any file. |
| `--quiet` | Suppress per-dataset detail lines. The per-dataset summary line and final totals always print. |
| `--verbose`, `-v` | Enable DEBUG logging. |

Examples:

```bash
# Label one dish
percell-batch-describe dish_1.h5 \
    --set 'HeLa p14, fixed 4% PFA 15min, permeabilized 0.1% TX-100'

# Add the shared prep note to every dish in an experiment
percell-batch-describe /scratch/experiment_7/ \
    --append '2h 10uM drug at 37C, 5% CO2'

# See which files would be touched, without touching them
percell-batch-describe /scratch/experiment_7/ --append 'shared notes' --dry-run

# Then add what is unique to one dish
percell-batch-describe /scratch/experiment_7/dish_3.h5 \
    --append 'bubble in the upper-left quadrant'

# Remove a description
percell-batch-describe dish_3.h5 --clear
```

## `percell-batch-threshold` — headless grouped thresholding

Runs one grouped-threshold round across datasets and writes `/masks/<round>` + `/groups/<round>` back into each `.h5` in place. Requires each dataset to already carry a segmentation (`/labels`); it does not segment, measure, or export — pair it with `percell-batch-measure` to get CSVs (it prints the exact follow-up command on success). It refuses to overwrite an existing same-name `/masks/<round>` unless `--overwrite` is passed, and auto-picks the segmentation per dataset when `--segmentation` is omitted.

`--strategy` selects the thresholding engine: `grouped-otsu` (default) groups cells by `--metric` with `--algorithm` (k-means/GMM) then runs per-group Otsu; `iterative-otsu` peels the brightest layer each round (see the iterative-otsu options); and the per-cell `adaptive-clip` and `auto-extract` detectors find puncta inside each cell, ignoring the `--algorithm`/`--metric` grouping. `adaptive-clip` requires `--d-min-um`. Opt into `--cnr-classify` (ALC strategies only) to additionally split foci by contrast-to-noise ratio into `<round>_low` / `<round>_high` masks plus a `/classification/<round>` table.

```bash
percell-batch-threshold DATASETS --round-name ROUND_NAME --channel CHANNEL \
    [--strategy {grouped-otsu,iterative-otsu,adaptive-clip,auto-extract}] \
    [--algorithm {gmm,kmeans}] [--segmentation SEGMENTATION] [--overwrite] [options]
```

| Option | Purpose |
|---|---|
| `datasets` | One or more `.h5` files, or directories (every `*.h5` within, non-recursive). **Required.** |
| `--round-name ROUND_NAME` | Mask/group name to write (the round name). **Required.** |
| `--channel CHANNEL` | Channel name to threshold. **Required.** |
| `--metric METRIC` | Per-cell metric used to group cells before thresholding (default `mean_intensity`). |
| `--algorithm {gmm,kmeans}` | Grouping algorithm (default `kmeans`). |
| `--gmm-criterion {bic,silhouette}` | GMM component-count criterion (default `bic`). |
| `--gmm-max-components GMM_MAX_COMPONENTS` | Max GMM components (default `4`). |
| `--kmeans-n-clusters KMEANS_N_CLUSTERS` | K-means cluster count (default `3`). |
| `--gaussian-sigma GAUSSIAN_SIGMA` | Pre-threshold Gaussian sigma (default `1.0`). For `--strategy adaptive-clip` or `auto-extract` this is the detector's per-cell presmooth sigma (px). |
| `--strategy {grouped-otsu,iterative-otsu,adaptive-clip,auto-extract}` | Thresholding strategy (default `grouped-otsu`, the legacy per-group Otsu). `iterative-otsu` peels the brightest layer each round; `adaptive-clip` runs the per-cell single-window adaptive sigma-clipping detector; `auto-extract` runs the per-cell two-pass auto-extraction detector. The two per-cell strategies ignore `--algorithm`/`--metric` grouping. |
| `--d-min-um D_MIN_UM` | Smallest particle diameter to detect, as a value in `--d-min-unit` (**Required** for `--strategy adaptive-clip`). Sets the local-background window and size filter; the noise floor is a robust per-cell MAD. |
| `--d-min-unit {um,px}` | Unit for `--d-min-um` (default `um`). `um` resolves via the dataset pixel size; `px` is used directly, for datasets without a pixel size. |
| `--k K` | Adaptive-clip sigma multiplier (default `1.0`; raise to be more conservative). |
| `--smallest-particle-um SMALLEST_PARTICLE_UM` | Smallest particle diameter (in `--smallest-particle-unit`) to override auto-detection. Omit to auto-detect it from the image; the largest particle is always measured (LoG). |
| `--smallest-particle-unit {um,px}` | Unit for `--smallest-particle-um` (default `um`). `um` resolves via the dataset pixel size; `px` is used directly, for datasets without a pixel size. |
| `--cnr-classify` | After the feature mask is produced, split its foci by contrast-to-noise ratio at `--cnr-threshold` into `<round>_low` / `<round>_high` masks plus a per-focus CNR table at `/classification/<round>`. Guided mode only; valid only with `--strategy adaptive-clip` or `auto-extract`. Time-lapse data is classified per timepoint (masks gain a T axis; the table gains a timepoint column). |
| `--cnr-threshold CNR_THRESHOLD` | Guided CNR split threshold (**Required** with `--cnr-classify` unless `--cnr-forced` is passed). |
| `--cnr-forced` | Forced always-2 subpopulation classification (GMM two-group split). Overrides `--cnr-threshold`: the boundary is placed by a data-driven `GaussianMixture` two-group fit regardless of the threshold value. |
| `--iterative-scope {groups,per-cell,whole-field}` | Iteration unit (default `per-cell`). `groups` reuses `--algorithm` grouping. |
| `--dilation-radius DILATION_RADIUS` | Guard-ring radius (px) removed around each captured layer (default `5`). |
| `--max-rounds MAX_ROUNDS` | Hard cap on peel iterations per dataset (default `10`). |
| `--iterations ITERATIONS` | Run EXACTLY this many peel iterations per unit, ignoring the stop criteria (blocks `--max-rounds` / `--stop-criteria` / `--stop-combine`). Omit to use the criteria-driven mode. |
| `--stop-criteria STOP_CRITERIA` | Comma-separated stopping criteria (default `bg-floor,positive-fraction-high`). One of: `bg-floor`, `separability`, `positive-fraction-high`, `min-positive`, `diminishing-returns`, `peak-prominence`, `min-area-components`. |
| `--stop-combine {any,all}` | Stop a unit when ANY (default) or ALL active criteria fire. |
| `--stop-param CRITERION.KEY=VALUE` | Override a stopping-criterion parameter (repeatable), e.g. `--stop-param bg-floor.k=2.5 --stop-param positive-fraction-high.max_frac=0.6`. |
| `--segmentation SEGMENTATION` | Existing `/labels` layer to group against. Auto-picked per dataset if omitted. |
| `--overwrite` | Overwrite an existing `/masks/<round>` instead of erroring. |
| `--verbose` | Verbose logging. |
| `--projection {max,mean,sum}` | Z-projection to read intensity from. Default: `max` when the dataset holds it, else its only projection. A dataset holding several projections and no `max` fails with a message naming them until you pass this; the other datasets still run. Datasets imported before projections were named read their one image either way. |

Examples:

```bash
# Grouped Otsu (default) with k-means grouping
percell-batch-threshold dish_1.h5 dish_2.h5 --channel GFP \
    --round-name GFP_bright --algorithm kmeans --kmeans-n-clusters 3

# GMM grouping, overwrite an existing round
percell-batch-threshold /scratch/dishes/ --channel RFP \
    --round-name RFP_pos --algorithm gmm --gmm-criterion bic --overwrite

# Per-cell adaptive sigma-clipping puncta detector (1 µm smallest particle)
percell-batch-threshold /scratch/dishes/ --channel GFP \
    --round-name puncta --strategy adaptive-clip --d-min-um 1.0 --k 1.0

# Iterative Otsu, peel the brightest layer per cell
percell-batch-threshold dish_1.h5 --channel GFP \
    --round-name peel --strategy iterative-otsu --iterative-scope per-cell

# Auto-extraction detector, then split foci into low/high CNR subpopulations
percell-batch-threshold /scratch/dishes/ --channel GFP \
    --round-name puncta --strategy auto-extract \
    --cnr-classify --cnr-threshold 2.0
```

## `percell-batch-measure` — measure + particle analysis + CSV export

Measures per-cell metrics + particle analysis over **existing** masks and exports a timestamped run folder of CSVs/parquet (`combined.csv`, `per_dataset/*.csv`, `particles.csv`, summaries). Requires each dataset to already carry a segmentation (`/labels`) and at least one mask (`/masks`) — it does not segment or threshold. Measurements never go back into the `.h5`: results are written beneath `--output` (default cwd), and a fresh `run_<timestamp>_<id>/` subfolder is always created there.

`--mask` is repeatable and defaults to every `/masks` layer present (with a warning). Particle filtering is controlled by `--min-particle-area` + `--particle-unit`, edge-touching-cell handling by `--edge-mode` + `--edge-margin`, and the exported column set by `--csv-preset`. Column defaults are shared with the GUI workflow so CLI and GUI exports match.

```bash
percell-batch-measure DATASETS... [--segmentation SEGMENTATION] [--mask MASKS] \
    [--min-particle-area MIN_PARTICLE_AREA] [--particle-unit {px,um2}] \
    [--edge-mode {exclude,include_as_normal,include_as_size_normalized_cohort}] \
    [--edge-margin EDGE_MARGIN] [--csv-preset {default,all}] [--output OUTPUT] [--verbose]
```

| Option | Purpose |
|---|---|
| `datasets` | One or more `.h5` files, or directories (every `*.h5` within, non-recursive). **Required.** |
| `--segmentation SEGMENTATION` | Existing `/labels` layer to measure against. Auto-picked per dataset if omitted. |
| `--mask MASKS` | Mask name to measure; repeatable. Default: every `/masks` layer present. |
| `--min-particle-area MIN_PARTICLE_AREA` | Minimum particle area; components below it are dropped. Default `0` (keep all). |
| `--particle-unit {px,um2}` | Unit for `--min-particle-area`. Choices `px`, `um2`; default `px`. |
| `--edge-mode {exclude,include_as_normal,include_as_size_normalized_cohort}` | How edge-touching cells are handled at measurement. Choices `exclude`, `include_as_normal`, `include_as_size_normalized_cohort`; default `exclude`. |
| `--edge-margin EDGE_MARGIN` | Pixel margin for the edge-cell test. Default `0` (strict border). |
| `--csv-preset {default,all}` | CSV columns: `default` (area/integrated/mean + count/total-area/mean-intensity) or `all` (every metric). |
| `--output OUTPUT` | Parent directory for the timestamped run folder (default cwd). A new `run_<timestamp>_<id>/` subfolder is always created beneath it. |
| `--verbose` | Verbose logging. |
| `--projection {max,mean,sum}` | Z-projection to read intensity from. Default: `max` when the dataset holds it, else its only projection. A dataset holding several projections and no `max` fails with a message naming them until you pass this; the other datasets still run. Datasets imported before projections were named read their one image either way. |

Examples:

```bash
percell-batch-measure dish_1.h5 dish_2.h5 --segmentation cellpose \
    --mask pbody --min-particle-area 9 --output ~/runs
percell-batch-measure /scratch/dishes/ --mask grouped --csv-preset all

# Filter particles in microns² and keep edge cells as a size-normalized cohort
percell-batch-measure /scratch/dishes/ --mask grouped \
    --min-particle-area 0.5 --particle-unit um2 \
    --edge-mode include_as_size_normalized_cohort --edge-margin 5
```

## `percell-inspect` — print dataset metadata + layers

Read-only triage: prints each dataset's file size, metadata (channels, resolution, pixel size, timepoints), the free-text [experiment description](#dataset-descriptions), and every layer (intensity, segmentations, masks, groups, tracks) with name/shape/dtype. Shapes and dtypes are read straight from the HDF5 headers without decoding arrays, so it stays fast even on multi-gigabyte stacks.

It mutates nothing — no file is opened for writing and nothing is staged back into the `.h5`. Directory arguments expand to every `*.h5` they contain (non-recursive). Pass `--json` to emit a machine-readable JSON array of per-dataset records instead of the human-readable text report.

`--grep` turns it into a search: only datasets whose description contains the given text are reported, so you can find the right dataset in a folder of many without opening any of them in the launcher. Matching is case-insensitive and matches anywhere in the description; datasets with no description never match. A filter that matches nothing exits `1`.

```bash
percell-inspect DATASETS [DATASETS ...] [--json] [--grep TEXT]
```

| Option | Purpose |
|---|---|
| `datasets` | One or more `.h5` files, or directories (every `*.h5` within, non-recursive). **Required** — at least one. |
| `--json` | Emit a JSON array of per-dataset records instead of human-readable text. |
| `--grep TEXT` | Report only datasets whose description contains `TEXT` (case-insensitive substring). Applies to both output modes. Exits `1` when nothing matches. |

Examples:

```bash
# Human-readable inventory for two datasets
percell-inspect dish_1.h5 dish_2.h5

# JSON records for every .h5 in a directory
percell-inspect /scratch/dishes/ --json

# Which of these dishes were PFA-fixed?
percell-inspect /scratch/dishes/ --grep PFA
```

## `percell-import` — import multi-dimensional files and OME-Zarr stores

Imports microscopy files whose channels, z-series and time points live inside one file — ImageJ hyperstacks, OME-TIFF, the other formats Bio-Formats reads, and OME-Zarr stores — into `.h5` datasets. Each series of each file becomes one dataset. `--keep` chooses what each dataset stores from its z-stack: any of the `max`, `mean` and `sum` projections and/or the full z-series (`zseries`, float32, for 2D and 3D viewing). The default keeps one projection by `--z-method` (max). Analysis always runs on a projection, so a dataset kept with `zseries` alone is view-only until a projection is added. Files without a Z axis ignore `--keep` and import as before. The dataset stores the pixel size, the z-spacing and what it kept, which `percell-inspect` prints.

It scans the same way as the **In-file** mode of the import dialog: it reads file headers only, never pixel data, then probes the multi-plane files and prints the suggested scheme. Single-plane files are listed as excluded; import them with the dialog's Flat or Subdirectory mode. Unlike the batch tools above, its positional arguments are image files or folders, not `.h5` datasets.

`--scan-only --scheme-out scheme.json` writes the suggested scheme to an editable JSON file; `--scheme scheme.json` imports exactly the sources it lists. A source whose axes are ambiguous (for example a stack with no z-spacing, which may be a time series) carries a `needs_confirmation` reason and blocks the import with exit `2` until the scheme confirms it — set `needs_confirmation` to `""`, or fix its `axis_map`.

**Unlabelled layers and the axis map.** Layers the file gives no axis — the pages of a plain multipage TIFF, or a generic stack axis such as tifffile's `I` or `Q` in an OME-TIFF — are suggested as channels, named `C0`, `C1`, …: seven unlabelled layers import as `T1 C7 Z1`, not as a z-stack. Such a source is still flagged (`axes assumed, no axis metadata in file (layers default to channels)`) until confirmed. Axes the file names (OME `DimensionOrder`, ImageJ `slices`/`frames`, OME-Zarr) keep their roles. Each source's `axis_map` gives the file's Z and T axes a role each, `"Z"`, `"T"` or `"C"`, never the same twice: `{"Z": "Z", "T": "T"}` reads the file as it is, `{"Z": "T", "T": "Z"}` swaps them, `{"Z": "C", "T": "T"}` makes each z-plane a channel and `{"Z": "Z", "T": "C"}` each time point. A file with several channels splits each into `<name>_z0`, `<name>_z1`, … (or `_t0`, …). `channel_indices` count the channels after the axis map: after changing `axis_map`, set `channel_indices` to `[]` (every channel) or list the channels to keep; an index past the last channel is refused. Scheme files written before the `"C"` role still load and import as before.

**OME-TIFF.** A TIFF whose header carries OME-XML (usually named `.ome.tif` or `.ome.tiff`, but any `.tif` name works) is read natively with tifffile, without Java or Bio-Formats. Each OME channel becomes its own channel in the dataset, named from the OME-XML `Channel` name: a `CYX` stack with channels `DAPI`, `GFP` and `mCherry` imports as three channels with those names. A channel without a name is stored as `C0`, `C1`, … by its index, and a repeated name gets `_2`, `_3`, …. Z and time axes are handled as for any in-file source, RGB samples become three channels, and each OME `Image` is one series. The scan prints the names, and the scheme file lists them under the source's `channel_names`; edit them there to store other names on replay. A multi-file OME-TIFF (planes spread over several files) is listed as excluded.

**Plain multipage TIFF.** A TIFF without OME-XML or an ImageJ header, whose pages all have one shape, is also read natively with tifffile, without Java. Its pages are unlabelled layers, so they become channels `C0`, `C1`, … (see above); tifffile's own shape metadata with named axes (`{"axes": "ZYX"}`) keeps those axes. X/Y pixel size comes from the TIFF resolution tags when their unit is inch or centimetre. ImageJ TIFFs and other TIFF flavours go through Bio-Formats and keep `ch0`, `ch1`, … names, except that layers Bio-Formats had to assume an axis for become channels `C0`, `C1`, … as well.

**OME-Zarr.** A `.zarr` or `.ome.zarr` folder is one source, given directly or found inside a scanned folder. PerCell reads it natively, without Java or Bio-Formats, and imports only the full-resolution level; the smaller pyramid levels are ignored. It reads Zarr v2 stores with OME-NGFF 0.4 metadata: single images and bioformats2raw stores with several series (as the IDR publishes). Pixel sizes come from the store's scale metadata and are left unset when the unit is missing. The store's channel names are shown in the scan but not applied; channels are stored as `ch0`, `ch1`, …. Zarr v3 / OME-NGFF 0.5 stores, HCS plates, remote (`https://`, S3) stores, and arrays with Zarr filters or other codecs than Blosc, Zstd, zlib, gzip and LZ4 are listed as excluded with a reason.

Every other in-file format goes through Bio-Formats, which needs Java. PerCell never downloads anything unless you pass `--provision-java`, which fetches a Java runtime and the Bio-Formats jar into PerCell's per-user cache (see [installation](installation.md)). Exit codes: `0` done, `1` Java unavailable, an import failed or an output exists without `--overwrite`, `2` usage error, nothing importable, or a source needs confirmation.

```bash
percell-import [SOURCES ...] [--output-dir DIR] [--scan-only] [--scheme-out PATH]
               [--scheme PATH] [--z-method {mip,mean,sum}] [--keep LIST]
               [--z-step UM] [--overwrite] [--provision-java] [--json]
```

| Option | Purpose |
|---|---|
| `sources` | Image files, OME-Zarr stores or folders to scan (folders are not recursive; a `.zarr` folder is one store). Omit when using `--scheme`. |
| `--output-dir DIR` | Folder for the `.h5` outputs, one per source, named after the file (and series). Required unless `--scan-only`. |
| `--scan-only` | Print the suggested scheme and import nothing. |
| `--scheme-out PATH` | Write the scheme to a JSON file you can edit and replay. |
| `--scheme PATH` | Import the sources listed in this scheme file instead of scanning. |
| `--z-method {mip,mean,sum}` | Z projection for a scan (default `mip`). A scheme file keeps its own. `sum` is not comparable across files with different z-counts. Ignored when `--keep` is given. |
| `--keep LIST` | What to store from each z-stack, comma-separated: any of `max`, `mean`, `sum` and `zseries`. The full z-series costs about 4 bytes per voxel before compression (a 3 × 97 × 1024 × 1024 stack is about 1.2 GB). Overrides a scheme file's own choice and is written to `--scheme-out`. |
| `--z-step UM` | Z step in µm to record when a file carries none (otherwise 3D renders cube voxels). |
| `--overwrite` | Replace existing `.h5` outputs as a whole (their segmentations and masks are lost). |
| `--provision-java` | Download Java and Bio-Formats into the PerCell cache before scanning. |
| `--json` | Print the scheme (and the imported paths) as JSON instead of text. |

Examples:

```bash
# See what a folder of stacks would become, and keep the scheme
percell-import /data/stacks/ --scan-only --scheme-out scheme.json

# Import exactly what the (edited) scheme lists
percell-import --scheme scheme.json --output-dir /data/h5/

# First run on a machine without Java
percell-import stack_01.tif --output-dir /data/h5/ --provision-java

# An OME-TIFF channel stack: one named channel per OME channel, no Java needed
percell-import cells.ome.tif --output-dir /data/h5/

# A plain 7-page TIFF: 7 channels C0..C6, no Java needed. Write the scheme,
# set the source's "needs_confirmation" to "" (or change its "axis_map"),
# then import it
percell-import layers.tif --scan-only --scheme-out scheme.json
percell-import --scheme scheme.json --output-dir /data/h5/

# An OME-Zarr store from the IDR: no Java needed
percell-import /data/idr0168/cell_01.zarr --output-dir /data/h5/ --keep max,zseries

# Keep the full z-series for 3D viewing, plus max and mean projections
percell-import stack_01.tif --output-dir /data/h5/ --keep max,mean,zseries
```

## `percell-batch-add-projection` — add a projection from the stored z-series

Adds a `max`, `mean` or `sum` projection to datasets that were imported keeping their full z-series (`percell-import --keep ...,zseries`, or **Full z-series** in the import dialog), so you never need to re-import to analyse a different projection. The projection is computed plane by plane from the stored z-series, at the dataset's creation bin, and written in one step: a failure or interruption leaves the dataset unchanged. A z-series-only dataset becomes analysable once it has a projection. The launcher's Data tab offers the same action (**Add projection**).

A dataset that kept no z-series, or already stores the projection, is reported as skipped and the batch continues. Exit codes: `0` at least one dataset gained the projection, `1` none did, `2` usage error.

```bash
percell-batch-add-projection PATHS ... --projection {max,mean,sum}
```

| Option | Purpose |
|---|---|
| `paths` | `.h5` files or folders of them (not recursive). |
| `--projection {max,mean,sum}` | The projection to add. Required. |

Example:

```bash
# Every dataset in the folder gains a mean projection
percell-batch-add-projection /data/h5/ --projection mean
```

## `percell-batch-process` — FIJI-style Process operations across datasets

Runs any of the 69 FIJI-style Process operations — the tools of the launcher's **Process** tab (see the [manual](manual/11-process.md)) — or a short chain of them, on one channel (or mask) of each dataset. The result is saved as a **new channel** next to the original, in every stored projection; the original is never changed. The channel is named `<source> · <operation> <key params>` (for example `GFP · Gaussian Blur sigma=2`, or `GFP · Median radius=1 · Find Edges` for a chain) unless `--name` gives one, and the operation and every parameter, defaults included, are recorded in `/metadata` under `channel_provenance`, so `--from-record` can replay it on other datasets.

`--op` repeats to build a chain: each step's output feeds the next. Each `--param NAME=VALUE` applies to the `--op` before it and is checked against that operation's parameter (so `true`/`false`, numbers and choices all work); unset parameters take FIJI's defaults. A kernel (Convolve) is given as rows separated by `;`, for example `--param "kernel=0 -1 0; -1 5 -1; 0 -1 0"`. 3D filters need a time-lapse dataset (they filter across time); on a single-timepoint dataset they are refused per dataset. `--list` prints every operation and `--describe KEY` one operation's parameters, defaults and ranges; `--help` lists the operation keys.

An unknown operation, a bad parameter, a missing `--channel`/`--mask`, or a second image missing or not wanted is a usage error, reported before any dataset is opened. A dataset that lacks the source channel or mask, or already has a channel of the result's name, is reported as skipped and the batch continues. Exit codes: `0` at least one dataset gained the channel (and for `--list` / `--describe`), `1` none did, `2` usage error.

```bash
percell-batch-process PATHS ... (--channel NAME | --mask NAME) --op KEY [--param NAME=VALUE ...] [--op KEY ...]
                      [--second-image NAME | --second-mask NAME] [--name NAME] [--verbose]
percell-batch-process PATHS ... --from-record DATASET.h5:CHANNEL [--channel NAME]
percell-batch-process --list
percell-batch-process --describe KEY
```

| Option | Purpose |
|---|---|
| `paths` | `.h5` files or folders of them (not recursive). |
| `--channel NAME` | The channel to process. |
| `--mask NAME` | Process a mask instead of a channel; every pixel above zero is foreground. For the binary operations (`erode`, `fill_holes`, …). |
| `--op KEY` | An operation to run (keys from `--list`). Repeat for a chain. |
| `--param NAME=VALUE` | A parameter of the preceding `--op`. Repeat for several. |
| `--second-image NAME` | The second channel, for `image_calculator`, `inverse_fft` and `custom_filter`. |
| `--second-mask NAME` | Use a mask as the second image instead. |
| `--name NAME` | Name of the new channel (default: generated from the source and the steps). |
| `--from-record DATASET.h5:CHANNEL` | Replay the steps recorded for `CHANNEL` in `DATASET.h5`. The source and second image are as recorded unless `--channel` / `--mask` / `--second-image` / `--second-mask` is given. |
| `--list` | List every operation, grouped as in FIJI's Process menu, with its description, and exit. |
| `--describe KEY` | Print one operation's parameters, defaults and ranges, and exit. |
| `--verbose`, `-v` | Enable DEBUG logging. |

The operations, by group (keys as `--op` takes them):

| Group | Operations |
|---|---|
| Process | `smooth`, `sharpen`, `find_edges`, `find_maxima`, `enhance_contrast`, `subtract_background`, `enhance_local_contrast`, `image_calculator` |
| Noise | `add_noise`, `add_specified_noise`, `salt_and_pepper`, `despeckle`, `remove_outliers`, `remove_nans`, `rof_denoise` |
| Filters | `convolve`, `gaussian_blur`, `median`, `mean`, `minimum`, `maximum`, `unsharp_mask`, `variance`, `top_hat`, `gaussian_blur_3d`, `median_3d`, `mean_3d`, `minimum_3d`, `maximum_3d`, `variance_3d`, `kuwahara` |
| Binary | `make_binary`, `convert_to_mask`, `erode`, `dilate`, `open`, `close`, `binary_median`, `outline`, `fill_holes`, `skeletonize`, `distance_map`, `ultimate_points`, `watershed`, `voronoi` |
| Math | `add`, `subtract`, `multiply`, `divide`, `and`, `or`, `xor`, `min`, `max`, `gamma`, `set`, `log`, `exp`, `square`, `square_root`, `reciprocal`, `nan_background`, `abs` |
| FFT | `fft`, `inverse_fft`, `bandpass_filter`, `swap_quadrants`, `custom_filter` |
| Morphology | `gray_morphology` |

Examples:

```bash
# Blur the GFP channel of every dataset in a folder
percell-batch-process /data/h5/ --channel GFP --op gaussian_blur --param sigma=2

# A chain: median, then edges
percell-batch-process a.h5 b.h5 --channel GFP --op median --param radius=1 --op find_edges

# Subtract DAPI from GFP into a channel named GFP-DAPI
percell-batch-process /data/h5/ --channel GFP --op image_calculator \
    --param operation=subtract --second-image DAPI --name GFP-DAPI

# Fill the holes in a mask (saved as a 0/255 channel)
percell-batch-process /data/h5/ --mask cells --op fill_holes

# Replay a channel made in one dataset on all the others
percell-batch-process /data/h5/ --from-record ref.h5:"GFP · Subtract Background radius=50"

# What does the bandpass filter take?
percell-batch-process --describe bandpass_filter
```

## Dataset descriptions

Every `.h5` dataset can carry one free-text **description** — the sample, how it was prepared, the experimental condition, or anything else that makes the dataset recognisable weeks later. It is stored inside the file, so it survives copying and moving, and it is the answer to "which of these twelve dishes am I looking at?" when the filename no longer tells you.

Three surfaces read and write it:

- **The launcher's Data tab** shows the loaded dataset's description read-only under **Dataset Info**, and the **Description → Edit…** control in **Dataset Management** opens an editor for it.
- **[`percell-batch-describe`](#percell-batch-describe--set-the-experiment-description-across-datasets)** sets, appends to, or clears it across one file or a whole folder.
- **[`percell-inspect`](#percell-inspect--print-dataset-metadata--layers)** prints it, and `--grep` searches a folder by it.

---

## Development harnesses

Two of the sixteen console scripts are **development and validation harnesses, not analysis commands**. They install on `PATH` alongside everything else — which is why they are documented here rather than left to be discovered by accident — but they answer method-development questions ("which detector should this project trust?", "what multiplier should the auto-window finder use?") rather than producing measurements for a paper. Nothing you would run over a folder of dishes on a Friday night.

They exist because the choice of a detector and of a window-size heuristic are the two places where an ad-hoc decision would silently propagate into every downstream number. Turning both choices into a scored, reproducible race — against exhaustively hand-labeled ground truth in one case and an IoU oracle in the other — is what lets the project state a detector benchmark instead of an opinion. The puncta harness below is how that benchmark was produced (see `docs/methods/headless-puncta-thresholding.md`).

Both harnesses differ from the batch tools above: they take **one dataset argument set and no `--dry-run` / `--quiet`**, they accept `--verbose`, `-v`, and their exit codes report a *decision* rather than per-dataset progress. Both also run as modules (`python -m percell4.interfaces.cli.batch_validate_puncta …`) without reinstalling.

## `percell-batch-validate-puncta` — race puncta detectors against ground truth

Races puncta-detection methods against hybrid ground truth over a grid of parameters, ranks them by F-beta, and — when a method clears the bar — locks the winning `PunctaDetectorSettings` to JSON so the exact operating point is reproducible.

Inputs are one dataset `.h5` (whose `/labels/<seg-name>` and channel feed the detection path) plus a directory of **Tier-A** napari-point CSVs (`y, x` columns, optional `field`): the exhaustive recall ceiling and the only source of precision. An optional approved **Tier-B** `/masks/<name>` supplies a recall *floor*, scored at the first `--tol` value. The sweep is the Cartesian product of `--detectors` × `--backgrounds` × `--k` × `--tol` × `--threshold-rel` × `--min-spot-px`.

The harness is a guardrail, not the selector: its score is centroid-based, so it confirms a method finds foci in roughly the right places and is stable, but it cannot see per-granule pixel shape or dilute-phase pickup. It narrows the field; the final operating point is chosen by visual spot-test over the candidate `/masks`.

**Exit codes:** `0` when a method qualified and was locked, `1` when nothing cleared the bar (keep interactive QC) or on a load error.

```bash
percell-batch-validate-puncta DATASET --gt-dir DIR --channel CHANNEL [options]
```

| Option | Purpose |
|---|---|
| `dataset` | Path to the dataset `.h5` file (positional, **required**). |
| `--gt-dir GT_DIR` | Directory of Tier-A napari-point CSVs (`y,x` columns). **Required.** |
| `--channel CHANNEL` | Channel name to detect on (must exist in `/metadata.channel_names`). **Required.** |
| `--seg-name SEG_NAME` | Segmentation label set name. Default: `cellpose_qc`. |
| `--field-name FIELD_NAME` | Tier-A field name this dataset corresponds to. Default: the dataset file stem. |
| `--tier-b-mask TIER_B_MASK` | Existing approved `/masks/<name>` to use as the recall floor, scored at the first `--tol` value. |
| `--detectors DETECTORS [DETECTORS ...]` | Detector names to sweep. Default: `log`. |
| `--backgrounds BACKGROUNDS [BACKGROUNDS ...]` | Background-estimator names to sweep. Default: `gaussian-peak`. |
| `--seed-detector SEED_DETECTOR` | Detector for the permissive pass-1 seed step. Default: `log`. Set to `otsu` to run Otsu on both passes. |
| `--k K [K ...]` | Sigma multiplier(s) for the gate / `bg-k-sigma` / h-maxima. Default: `2.5`. |
| `--threshold-rel THRESHOLD_REL [THRESHOLD_REL ...]` | `log`/`dog` `threshold_rel` values to sweep — the multiscale recall knob (lower = more detections = higher recall). Default: `0.1`. |
| `--tol TOL [TOL ...]` | Matching tolerance (px) values to sweep. Default: `4.0`. Keep it fixed for an apples-to-apples lock. |
| `--scale-min SCALE_MIN` | `min_sigma` of the scale range. Default: `1.0`. |
| `--scale-max SCALE_MAX` | `max_sigma` of the scale range. Default: `4.0`. |
| `--min-spot-px MIN_SPOT_PX [MIN_SPOT_PX ...]` | Minimum spot area in pixels to sweep (filters noise specks). Default: `2`. |
| `--precision-floor PRECISION_FLOOR` | Minimum Tier-A precision required to lock. Default: `0.9`. |
| `--beta BETA` | F-beta beta (recall weight). Default: `2.0`. |
| `--out OUT` | Write the locked `PunctaDetectorSettings` JSON here when a method locks. |
| `--verbose`, `-v` | Enable DEBUG logging. |
| `--projection {max,mean,sum}` | Z-projection to read intensity from. Default: `max` when the dataset holds it, else its only projection. A dataset holding several projections and no `max` fails with a message naming them until you pass this; the other datasets still run. Datasets imported before projections were named read their one image either way. |

Examples:

```bash
# Minimal race: default log detector, Tier-A ground truth only
percell-batch-validate-puncta DS1.h5 --gt-dir labels/ --channel GFP

# Add a Tier-B recall floor and write the locked settings
percell-batch-validate-puncta DS1.h5 --gt-dir labels/ --channel GFP \
    --tier-b-mask old_qc --out locked.json

# The sweep that produced the project's detector benchmark
percell-batch-validate-puncta DS1.h5 \
    --gt-dir labels/ --channel mNG --seg-name cp_mask \
    --tier-b-mask old_qc \
    --detectors log dog --backgrounds gaussian-peak \
    --threshold-rel 0.04 0.05 0.06 --tol 4 \
    --scale-min 1.0 --scale-max 4.0 --out locked.json
```

## `percell-window-bakeoff` — score auto-window-size finders against the SG-mask oracle

Bakes off the auto-window-size finders used by the adaptive-clipping detector. For every dataset that carries a hand-approved `/masks/SG_mask` ground truth, the IoU-argmax window over `--window-grid` is the **oracle** target; each finder's `auto_window` is then scored by `|auto − ideal|` plus its own mask IoU and recall. `k` is pinned for the whole run and recorded in the report, so a bake-off compares window choice and nothing else.

`--c` overrides the `granule-size` finder's multiplier, which is how that constant gets calibrated rather than guessed. `--holdout` names the fields reserved for validation; every non-holdout score is flagged `in_sample` and the printed table says so, because a finder calibrated and scored on the same field is not evidence. A flat IoU peak is flagged too — it means the oracle itself did not discriminate.

**Exit codes:** `0` when at least one labeled field was scored, `1` when no `SG_mask` was found anywhere or a dataset failed to load.

```bash
percell-window-bakeoff DATASETS --channel CHANNEL [options]
```

| Option | Purpose |
|---|---|
| `datasets` | One or more dataset `.h5` files (positional, **required**). |
| `--channel CHANNEL` | Channel name to detect on (e.g. `G3BP1`). **Required.** |
| `--finders FINDERS [FINDERS ...]` | Finder names to bake off. Default: every registered finder. An unknown name exits `1` and lists the known ones. |
| `--window-grid WINDOW_GRID [WINDOW_GRID ...]` | Window sizes for the oracle sweep (forced odd). Default: `15 31 51 71 91 111 131`. |
| `--k K` | Pinned detector `k` for the whole run. Default: `3.0`. |
| `--gaussian-sigma GAUSSIAN_SIGMA` | Pre-smooth sigma applied when loading each field. Default: `1.0`. |
| `--sg-mask-name SG_MASK_NAME` | Ground-truth mask name under `/masks`. Default: `SG_mask`. |
| `--cp-name CP_NAME` | Cell-labels name used to restrict scoring to in-cell pixels. Default: none (whole field). |
| `--holdout [HOLDOUT ...]` | Field names held out for validation; non-holdout scores are flagged in-sample. |
| `--c C` | Override the `granule-size` finder's multiplier `c` — the calibration knob. |
| `--out OUT` | Write the full report (oracles, IoU/recall curves, per-field scores, ranking) as JSON to this path. |
| `--verbose`, `-v` | Enable DEBUG logging. |
| `--projection {max,mean,sum}` | Z-projection to read intensity from. Default: `max` when the dataset holds it, else its only projection. A dataset holding several projections and no `max` fails with a message naming them until you pass this; the other datasets still run. Datasets imported before projections were named read their one image either way. |

Examples:

```bash
# Sweep the default grid on one labeled dataset and keep the full report
percell-window-bakeoff DS.h5 --channel G3BP1 --k 3.0 \
    --window-grid 15 31 51 71 91 111 131 --out report.json

# Two datasets, in-cell scoring, one held out, with a calibrated multiplier
percell-window-bakeoff A.h5 B.h5 --channel G3BP1 --cp-name cp_mask \
    --finders otsu-mean granule-size --holdout B --c 4.5
```

---

## Modules without an entry point

Two modules in `src/percell4/interfaces/cli/` are not console scripts, and are not meant to be:

- **`run_pipeline.py`** — an importable headless pipeline (`from percell4.interfaces.cli.run_pipeline import run_pipeline`) that drives load → segment → threshold → measure through the same `Session`, use cases, and repository the GUI uses, with a `NullViewerAdapter` standing in for napari. It is deliberately **not** wired to a console script: its job is to prove the hexagonal seam is real — no Qt and no napari anywhere in its import chain — rather than to be a user-facing command. Run it as `python -m percell4.interfaces.cli.run_pipeline dataset.h5 …` if you want to exercise it.
- **`catalog.py`** — the runtime catalog behind the in-app **Batch Tools Console**. It enumerates the installed `percell-*` console entry points (dropping any whose module no longer imports, so a stale install never lists a phantom tool) and resolves a typed command line into `[sys.executable, "-m", <module>, *args]`. That is why the console runs batch tools in the *current* virtual environment regardless of what is on `PATH`, and why every command on this page has an equivalent `python -m percell4.interfaces.cli.<module>` form.

---

Back to the [README](../README.md).
