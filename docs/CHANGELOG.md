# Changelog

Notable user-facing changes to PerCell, newest first, in
[Keep a Changelog](https://keepachangelog.com/) form. Versions are git tags
(`v0.4.0` is the tip of PerCell4 when the four generations were consolidated into
one repository; see [Versions](../README.md#versions)). Within a version, entries
are grouped by the month they were implemented, with dates drawn from the
repository's commit history; see [Key features](../README.md#key-features) in
the README for the current list.

## [Unreleased]

### Added

- **Read a file's Z or T layers as channels (December 2026).** The review
  table's **Axes** column adds **Z as channels** and **T as channels** beside
  **As read** and **Swap Z and T**; a scheme file's `axis_map` accepts the
  role `"C"` (for example `{"Z": "C", "T": "T"}`). Older scheme files load
  unchanged. See [Command-line tools](cli.md#percell-import--import-multi-dimensional-files-and-ome-zarr-stores).

- **FIJI-style Process tools (December 2026).** A new **Process** tab in the
  launcher's sidebar, between Segmentation and Analysis, holds 69 tools of
  FIJI's Process menu, grouped as FIJI groups them (Process, Noise, Filters,
  Binary, Math, FFT, Morphology). Each opens a dialog of its parameters with
  FIJI's defaults; **Run** saves the result as a new channel next to the
  original (never changed), named after the operation, with the operation
  and every parameter recorded in the dataset. `percell-batch-process` runs
  any of them, or a short chain, over many datasets, and `--from-record`
  replays a recorded channel on others. See the manual's
  [Process](manual/11-process.md) chapter and [Command-line tools](cli.md).
- **Per-particle FRET efficiency (FLIM-FRET analysis).** A new
  **Per-particle analysis** mode gives each particle (8-connected blob) of the
  donor + acceptor mask its own FRET efficiency, measured against a donor-only
  reference built the same way: the average of the donor-only particle means.
  A minimum particle size in px or µm² (default 1 px) applies to both sides.
  With single-cell also on, each particle carries the cell covering most of it.
  Rows add `particle_id`, `area_px` and `area_um2`; whole-field and single-cell
  CSVs are unchanged.
- **Whole-field presets decapping-sensor-v7 and v8.** Both measure three
  regions, each with its own mask: the condensate, a new optional
  **intermediate_mask** and the dilute mask. A single mNG filter mask and
  interaction mask apply to all three regions. v7 leaves Halo pixels outside the
  interaction mask out of each mean; v8 counts them as zero. Results match the
  mask-intensity-analysis CLI (commit 9f11fa1). Presets v2 to v6 are unchanged.
- **OME-Zarr import (September 2026).** The In-file mode of *Import
  Dataset*, single-cell workflows and `percell-import` accept OME-Zarr
  stores (`.zarr` / `.ome.zarr` folders), such as the IDR publishes. PerCell
  reads them itself, without Java or Bio-Formats, and imports the
  full-resolution level with the same z-series and projection choices as
  other in-file data; pixel sizes and z-spacing come from the store's
  metadata. Supported: Zarr v2 with OME-NGFF 0.4, single images and
  bioformats2raw multi-series stores. Zarr v3 / NGFF 0.5 stores, HCS plates
  and remote stores are listed as excluded with a reason.
- **Z-stacks: keep the full z-series, several projections, and view in 3D
  (September 2026).** Every import of z-stack data (the dialog's token and
  In-file modes, single-cell workflows and `percell-import --keep`) chooses
  what to keep: any of the max, mean and sum projections and/or the full
  z-series (float32, inside the `.h5`), starting at max only with a size
  estimate. Data without a Z axis imports exactly as before. A new
  **Projection** selector in the Session bar decides what every analysis
  tool and the viewer's channel layers read; headless commands take
  `--projection` (default max, else the dataset's only projection) and
  workflow runs record their projection in `run_config.json`. The Viewer
  panel's **Show z-series** adds the stored stack to napari, lazily and to
  scale, so napari's 2D/3D button gives Z/T sliders or a rotatable volume;
  segmentations and masks can be repeated through Z. **Add projection** (Data
  tab, `percell-batch-add-projection`) computes a new projection from a kept
  z-series without re-importing. Segmentations and masks record their
  `source_channel`, and measurements on datasets with named projections gain
  a `projection` column. `percell-inspect` and the Data tab list projections
  and the z-series. Datasets made before this change are unchanged: their
  single `/intensity` reads as their one projection, whatever projection a
  run asks for, and their measurements keep today's columns.

- **In-file import of multi-dimensional files (September 2026).** *Import
  Dataset* accepts a folder or individual files, reads their headers without
  decoding pixels, and suggests a discovery mode. The new **In-file** mode
  reads files whose channels, z-series and time points live inside one file
  (ImageJ hyperstacks, OME-TIFF and the vendor formats Bio-Formats supports)
  and shows a review table: one row per file series, with per-channel
  checkboxes, a Z/T axis swap, and a *Confirm axes* step for files whose axes
  are ambiguous. Z is projected at import (max, mean or sum); the dataset
  records `pixel_size_um`, `z_spacing_um`, `z_projection` and the source
  series, and `percell-inspect` shows them. The new `percell-import` command
  does the same headlessly and can write the suggested scheme to a JSON file,
  edit-and-replay style. Single-cell workflows accept in-file datasets.
  Bio-Formats needs Java; PerCell downloads a Java runtime and the pinned
  Bio-Formats 8.5.0 jar into its cache only after you agree (optional
  `bioformats` extra; see the installation guide).

- **Paper-strict wavelet filter, with levers.** The FLIM tab's Wavelet
  Filter group gains a Method picker: *LeeLab* (the historical shrinkage;
  see the Anscombe correction under Fixed) or *Paper (Wang 2021 BiShrink)*, a strict
  reading of Wang et al., Biomed. Opt. Express 12(6) 3463 and its supplement
  (`docs/reference/`). A *Show algorithm levers* toggle exposes every point
  where the two differ — which bands feed the MAD noise estimate, the power
  of σ in the threshold, whether the local variance divides the threshold or
  only gates it, the regulariser under the root, the window radius, the
  first-level basis, the Anscombe clamp order, the inverse-Anscombe flavour,
  and whether the coarsest level is shrunk — so each can be flipped on its
  own to see which piece moves a dataset (moving any lever relabels the
  method *Custom*). The variant is stamped on `g_filtered` as
  `wavelet_method` / `wavelet_params`, and Apply Wavelet recomputes when the
  cached variant differs from the requested one. `percell4-batch-phasor`
  takes the same choices via `--wavelet-method` and repeatable
  `--wavelet-param KEY=VALUE`.

### Fixed

- **A dataset with more than 20 channels opens as one named layer per channel
  (December 2026).** The viewer treated a `(C, H, W)` intensity with more than
  20 channels as one unnamed `Intensity` layer with a slider over the channels,
  even when the dataset named every channel, as a multiplexed OME-TIFF
  imported in In-file mode does. A leading axis whose every slice has a name in
  `channel_names` is now always split into channels, at any view bin, in the
  viewer and for the tools that read channels by name. Datasets without a name
  for every slice keep the old 20-channel rule.

- **OME-TIFF channels import as separate, named channels, without Java
  (December 2026).** An OME-TIFF whose planes are its channels (for example
  `CYX`, `ZCYX` or `TCYX`, with channel names in its OME-XML) used to need
  Bio-Formats, and so Java, to import at all; without it the file could only
  be kept as one stack. PerCell now reads OME-TIFF natively with tifffile, in
  the In-file mode the scanner already suggests for it, in *Import Dataset*,
  single-cell workflows and `percell-import`. Each OME channel becomes its own
  PerCell channel, named from the OME-XML (`C0`, `C1`, … where a name is
  missing; a repeated name gets `_2`, `_3`, …). Z and time are handled as
  before. The review table shows the names, and the scheme file carries them
  as `channel_names`, which you can edit before replaying. Plain and ImageJ
  TIFFs, and other formats, still go through Bio-Formats and keep `ch0`,
  `ch1`, … names.
- **Multi-plane TIFFs are no longer mis-imported by the token modes.** A
  hyperstack picked up by Subdirectory, Flat or Tokenless discovery used to be
  stored as one flat channel with no pixel size. Those modes now leave such
  files out, with the reason "multi-plane file, import with In-file mode".
- **The broken "none" Z-projection choice is gone.** It raised inside the
  importer; every import now projects Z. A saved workflow plan that still
  asks for "none" fails with a message naming the field.
- **Batch export no longer fails when some datasets have edge-touching cells and
  others do not.** With edge cells included as a size-normalized cohort, a
  dataset that added the synthetic edge row stored `label` and `cell_id` as
  64-bit integers while a dataset with no edge cells kept them 32-bit. The final
  export then stopped with `Field label has incompatible types: int32 vs int64`
  after every dataset had measured successfully. Both columns now keep their
  original type, and the export widens any column whose type still differs
  between datasets instead of failing the whole run.

- **The wavelet filter's Anscombe transform now follows the paper.** The
  LeeLab reference script clamps negative values *before* adding 3/8, which
  flattens every negative Fourier coordinate (`G·I` at a noisy pixel) to the
  same value, and inverts with a sixth-order rational formula that blows up
  for small reconstructed values. The default (LeeLab) filter now uses the
  paper's eq. 6 as written — clamp *after* adding 3/8 — and its literal
  algebraic inverse `(y/2)² − 3/8`. Filtered phasors move by up to ~0.04 at
  noisy pixels; Apply Wavelet recomputes any cached result stamped with the
  old settings (or with none). The script's exact behaviour remains
  reachable by moving the *Anscombe clamp* and *Inverse Anscombe* levers
  back (`--wavelet-param anscombe_clamp=before --wavelet-param
  inverse_anscombe=exact` on the command line).

### Changed

- **Unlabelled layers import as channels (December 2026).** In the In-file
  mode of *Import Dataset* and in `percell-import`, layers a file gives no
  axis (the pages of a plain multipage TIFF, or a generic `I`/`Q` stack axis
  in an OME-TIFF) now become channels named `C0`, `C1`, …: seven unlabelled
  layers import as C7 · Z1 · T1 instead of a seven-plane z-stack. The row is
  still flagged "axes assumed" until confirmed. Axes the file names (OME,
  ImageJ hyperstacks, OME-Zarr) keep their roles. Plain multipage TIFFs are
  now read natively with tifffile, without Java; ImageJ TIFFs still go
  through Bio-Formats.
- **The app and its command-line tools are now called `percell`.** Launch the
  app with `percell` (was `percell4-gui`); the batch tools are `percell-batch-*`
  and `percell-inspect` (were `percell4-*`). The old names still work as
  aliases for one release cycle, so existing scripts keep running; they will be
  removed in a later release. The Python package name (`percell4`) is unchanged.

## [0.4.0] — 2026-09-10

PerCell4: a standalone desktop application on HDF5 and pandas, integrating Cellpose,
napari, and pyqtgraph for single-cell segmentation, tracking, thresholding, FLIM phasor
analysis, and measurement across timepoints and conditions. Everything below was
implemented between 2026-03 and 2026-09 under the working version `0.1.0`.

### 2026-07 – 2026-09 — Calibration from LAS X metadata, Cellpose 4.2, segmentation previews

#### Added

- **FLIM calibration from a `.xml` metadata export.** The Batch TCSPC
  dialog's calibration step now also accepts the `.xml` file written by the
  standalone `extract_lif_metadata` tool (the Windows exe that runs on the
  LAS X acquisition PC). The export is the `.lif` header re-encoded as UTF-8,
  so everything the `.lif` path does — full-precision phase/modulation/
  frequency, the region → channel binding table, Auto-match — works
  identically from the sidecar. This matters when the `.lif` is tens of
  gigabytes and stuck on the microscope computer: drag it onto the exe there,
  and carry home a file measured in kilobytes instead.

- **FLIM calibration read straight from a Leica `.lif`.** The Batch TCSPC
  dialog's calibration step now accepts a `.lif` wherever it accepted a CSV.
  Pick the file and the phase, modulation, and laser frequency come out of the
  header at full precision — no retyping, and no OCR pass over a screenshot of
  the LAS X Phasor Calibration dialog. This matters because LAS X *displays*
  rounded values: it shows `25.45°` and `0.9994` for numbers it stored as
  `25.45322087` and `1.000587231`, so a hand-copied CSV starts about four
  decimal places short. Because a `.lif` names its own regions and detectors
  rather than your `.h5` channel names, a binding table maps the two: press
  **Auto-match** to fill the rows that follow unambiguously, and use the
  dropdowns for the rest. Anything left unbound blocks the run and says which
  dataset and channel is short, rather than letting an uncalibrated channel
  through. Calibration CSVs work exactly as before.

- **See what Cellpose will see before you run it.** Tick **Preview saturation
  + blur** under Cellpose in the Segment tab and the active channel is shown
  exactly as it will reach Cellpose — after the **Saturation** clip and the
  **Blur (sigma)** smoothing set just above. The preview re-renders as you edit
  either value, follows the channel you select and the time slider on a
  time-lapse, and stands in for the raw channel (which comes back when you
  untick). This matters because the only way to judge a sigma before was to
  run Cellpose, wait, and guess whether a fragmented cell came from too little
  blur or from the flow threshold. Both values at 0 means Cellpose sees the
  raw channel, so nothing is drawn. The preview is display-only: it is never
  saved to the `.h5`, never listed as a channel, and never affects
  segmentation.

- **A diameter reference circle for Cellpose, in the Segment tab.** Tick
  **Show diameter reference circle** under Cellpose and a magenta disc appears
  at the bottom-left of the image, exactly as many pixels across as the
  **Diameter (px)** field says. Resize the field and the disc follows, so you
  can size the value against real cells instead of running Cellpose to find out
  it was wrong. This matters because the 300 px default is only right for the
  pixel size it was tuned against — datasets acquired at a different objective
  or camera binning need a different value, and there was previously no way to
  judge that by eye. Setting **Diameter (px)** to 0 means auto-detect, so no
  circle is drawn. The circle is display-only: it is never saved to the `.h5`,
  never affects segmentation, and cannot be dragged or reshaped.

- **Cellpose 4.2 models are now selectable.** The Segment tab, workflow dialog,
  and batch CLIs (`--cellpose-model`) offer the Cellpose 4.x built-ins —
  `cpsam_v2` (new default; improved CellposeSAM, fewer spurious masks in
  low-contrast regions), `cpsam` (original, for reproducing prior runs),
  `cpdino`, and `cpdino-vitb` (DINOv3 backbones). The 4.x wrapper now forwards
  the chosen model via `CellposeModel(pretrained_model=...)` (previously the
  model name was dropped on 4.x).

#### Changed

- **The workflow config dialog's Thresholding Rounds editor is now a card list.**
  Each round is a full-width card showing only the fields for its selected method
  (Grouped Otsu, or Adaptive Local Thresholding), with per-card move/remove
  controls — replacing the wide multi-method table where every method's columns
  showed at once. The **Adaptive σ-clipping (single-window)** method is no longer
  offered in the dialog; it remains available in the batch CLI
  (`percell4-batch-threshold`), and saved configs that use it still run.
- **Detection defaults changed — read this before comparing new results to old.**
  Three defaults moved as part of the interface cleanup below. Runs where you set
  the values explicitly are unaffected; runs left on the defaults will differ.
  - Adaptive Local Clipping no longer estimates the smallest particle from the
    image. Previously the default run measured it per dataset (Laplacian-of-
    Gaussian); now it always uses the Smallest Particle Diameter you supply.
  - That field's default is **2 px** (was 3 px), so the default detection
    neighbourhood is 6 px wide rather than sized from the estimate.
  - The default CNR classification mode is now **CNR threshold** at 8.0, which
    always splits the mask in two. The previous default (Discover) split only
    when it found a statistically significant gap.
- **Interface cleanup: controls that existed for development are gone.**
  - "Pixel Binning:" replaces "View bin (k):" in the Session window, and the
    Data panel now reads "Imported at binning: N | Pixel binning: N". Tooltips
    reworded to drop the internal `k` vocabulary.
  - Adaptive Local Clipping drops "Largest particle only (single pass)",
    "Auto-detect smallest (LoG)", "Coarse window / largest Ø (×)", and
    "Coarse-k false-pos. rate". The last two are pinned to the eye-validated
    constants they defaulted to, so removing them changes nothing on its own.
    "Smallest particle Ø" is now "Smallest Particle Diameter" and
    "Min particle size" is now "Min. Particle Area".
  - CNR Subpopulation Classification drops the "Discover (auto gap)" mode and
    the separate "Segment by CNR (interactive)" button. The remaining modes read
    "CNR threshold" and "Auto Two Groups", and a new "Interactive" mode launches
    the histogram segmenter from the same green "Classify Mask by CNR" button.
  - The pre-cleanup interface is preserved on the `dev-features` branch.

- Default segmentation model is now **`cpsam_v2`** (was `cpsam`) — re-running
  Cellpose yields improved, slightly different masks.
- Minimum Cellpose is now **4.2** (`cellpose>=4.2,<5`); the legacy 3.x code path
  and the `cyto3`/`cyto2`/`cyto`/`nuclei` model names are removed. **Run
  `pip install -U cellpose` (or reinstall the package) to pull 4.2.x.** A saved
  workflow config referencing a removed model falls back to `cpsam_v2`.

#### Fixed

- **Adaptive Local Clipping time-lapse tests were failing.** The commit that
  added the coarse fill-factor and FDR controls passed two new arguments the
  test doubles did not accept; removing those controls makes them match again.

### 2026-06 — Overlap-aware stitching, adaptive clipping, CNR

#### Added

- **Overlap-aware mosaic tile stitching.** Phase-correlation registration on the
  tile **overlap region** (matching the Fiji/ImageJ Grid-Collection approach),
  solved once on a reference channel and reused for every channel and the FLIM
  decay stream. Includes a grid-prior band constraint, ImageJ-style outlier
  rejection, a nominal-overlap **grid fallback** when a channel is too low-contrast
  to register, and **None / Linear Blending** overlap fusion (None is the
  measurement-correct default and is forced for FLIM datasets). (2026-06-24 – 06-25)
- **Adaptive Local Clipping (ALC) puncta detection.** GUI module for per-cell
  band-pass + z-score puncta detection, with auto-window methods and a two-pass
  auto-extraction mode that sizes the window to the smallest particle. (module
  2026-06-05; auto-extraction 2026-06-22 – 06-24)
- **CNR subpopulation classification** (discover / guided / forced) plus an
  **interactive CNR histogram segmenter** for splitting a feature mask into
  populations. (2026-06-23)
- **Time-lapse parity** for ALC auto-extraction and CNR classification — per-frame
  across the GUI panel, the workflow, and `percell4-batch-threshold`. (2026-06-25)
- **Iterative Otsu thresholding**, existing-mask reuse, and headless puncta
  thresholding via `percell4-batch-threshold --strategy {adaptive-clip,auto-extract}`.
  (2026-06-08 – 06-24)
- **Segment-tab Cellpose settings parity** so interactive and headless
  (`percell4-batch-cellpose-laptrack`) runs share the same controls. (2026-06-03)

#### Changed

- Faster load times for large datasets. (2026-06-06)

#### Fixed

- Channels renamed at import (Manual mode) are now valid stitch registration
  references. (2026-06-25)

### 2026-05 — Time-lapse tracking, phasor masks, batch CLIs

#### Added

- **Time-lapse tracking + lineage** (powered by laptrack): import `_tN` series as a
  single multi-timepoint dataset, segment every frame, track each cell with one ID
  across time, link dividing cells parent → daughter, and view trajectories in a
  napari Tracks layer. (2026-05-21)
- **Workflow tracking + `percell4-batch-cellpose-laptrack`** headless
  compress → segment → track pipeline for overnight batch runs. (2026-05-22)
- **Phasor analysis depth:** GMM phasor segmentation, phasor cache + `.npz` I/O,
  "apply current phasor as mask", clear-within-ROI, FLIM filter options, and a
  FLIM-FRET analysis workflow. (2026-05-03 – 05-25)
- **Phasor-masks workflow** (single-cluster GMM ellipse → dual-threshold masks) with
  a shared ROI across a treatment cohort, plus the `percell4-batch-phasor-masks`
  CLI. (2026-05-27)
- **Dataset-wide spatial binning**, binned-TIFF export, batch phasor/wavelet
  compute, and batch image export. (2026-05-18 – 05-19)
- **Dilute-phase mask generation** — adaptive per-dataset round loop layered on
  grouped thresholding for phase-separated biology. (2026-05-18)
- **Session selection window** and channel override for Cellpose / FLIM. (2026-05-12 – 05-13)
- **`percell4-batch-rename` / `percell4-batch-delete`** resource CLIs; segmentation-QC
  recovery options. (2026-05-26)
- **Whole-field multichannel analyses** and per-particle multichannel CSV. (2026-05-28 – 05-29)
- **Pixel-size visibility + TIFF-metadata roundtrip**; README revamp with the
  step-by-step workflow protocol. (2026-05-21)
- **Windows-via-WSL** install path. (2026-05-14)

### 2026-04 — Workflows, batch compress, hexagonal architecture

#### Added

- **Single-cell thresholding workflow:** `BaseWorkflowRunner` generator-driven state
  machine with interactive QC and pause/resume via `run_state.json`. (2026-04-10 – 04-11)
- **Grouped segmentation:** cluster cells by a metric → per-group autothresholding →
  threshold QC → `/masks/<round>`, multiple rounds per workflow. (2026-04-03 – 04-04)
- **Batch TIFF compression** (`CompressDialog`, Auto/Manual modes, channel → layer
  assignment), the **Add Layer to Dataset** dialog, and the **Export Images** dialog.
  (2026-04-04 – 04-05)
- **TCSPC append + cross-format token matching** — append `.bin` decay onto an
  existing dataset by matching tokens. (2026-04-29)
- **napari multi-label selection** tool. (2026-04-17)
- **Phasor UX:** active-mask histogram filter, Save Phasor PNG, `nipy_spectral`
  density colormap. (2026-04-30)

#### Changed

- _Internal:_ hexagonal-architecture refactor (domain / application / adapters /
  ports seams; CLI adapter validates the seam). (2026-04-16)

#### Fixed

- Structured worker errors with an actionable torch error dialog, and a startup
  warning when the Windows MSVC redistributable is too old. (2026-04-17)

### 2026-03 — Foundation

#### Added

- Project scaffolding and the **HDF5 `DatasetStore` + `ProjectIndex`** (one `.h5`
  per experiment). (2026-03-25 – 03-26)
- **TIFF import pipeline** (scanner, assembler, readers, importer) with tile
  stitching and Z-projection. (2026-03-26)
- **Cellpose segmentation** + ROI import + interactive label cleanup (edge removal,
  min-area filter). (2026-03-26)
- **Per-cell measurements** — per-channel metrics over bbox-optimized masked scopes.
  (2026-03-26)
- **FLIM phasor** computation + wavelet filter + phasor-plot window; TCSPC
  `.sdt` / `.bin` import with per-channel calibration. (2026-03-26)
- **Multi-window GUI** (launcher, napari viewer, data plot, cell table) on a single
  `CellDataModel`; cross-window selection and a cell filter shared across windows;
  single-pass multi-ROI measurement. (2026-03-26 – 03-27)

## [0.3.0] — 2026-03-09

PerCell3. Single-cell microscopy analysis platform built on OME-Zarr and SQLite,
integrating Cellpose and napari for custom single-cell workflows. Superseded by
PerCell4, which moved storage to HDF5 and added the standalone GUI.

## [0.2.0] — 2026-02-18

PerCell (second generation). Cellpose segmentation integrated with ImageJ macros
in one package behind an interactive command-line interface. Its own packaging
called itself `1.0.0`; in this lineage it is `0.2.0`.

## [0.1.0] — 2025-06-30

microscopy-analysis-single-cell. The first version: an automated workflow for
LAS X-exported data with Cellpose segmentation, an interactive CLI, and support for
single- and multi-timepoint experiments.
