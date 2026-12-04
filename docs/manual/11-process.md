# 11. Process

## Overview

The **Process** tab holds the filtering and image-processing tools of FIJI's **Process** menu: smoothing, background subtraction, noise, rank filters, binary operations, image arithmetic, FFT filtering and grey-scale morphology. It sits in the sidebar between **Segmentation** and **Analysis**.

Every tool saves its result as a **new channel** next to the original, in every stored projection of the dataset. The original channel is never changed. The new channel is named after its source and the operation, for example `GFP · Gaussian Blur sigma=2`, and the operation and every parameter are recorded in the dataset, so the channel can be reproduced (see [Reproducing a processed channel](#reproducing-a-processed-channel)). A processed channel is an ordinary channel: segment it, threshold it or measure it like any other.

> **Note:** *Screenshot to come* — the Process tab (see the [screenshot list](shot-list.md)).

---

## Dialog descriptions

### The Process tab

The tools are grouped as in FIJI's Process menu. Click a group's title to open or fold it; **Process** (the menu's top level) is open at start. Hover over a tool for a one-line description.

| Group | Tools |
|---|---|
| **Process** | Smooth, Sharpen, Find Edges, Find Maxima, Enhance Contrast, Subtract Background, Enhance Local Contrast (CLAHE), Image Calculator |
| **Noise** | Add Noise, Add Specified Noise, Salt and Pepper, Despeckle, Remove Outliers, Remove NaNs, ROF Denoise |
| **Filters** | Convolve, Gaussian Blur, Median, Mean, Minimum, Maximum, Unsharp Mask, Variance, Top Hat, the 3D filters (Gaussian Blur, Median, Mean, Minimum, Maximum and Variance 3D), Kuwahara Filter |
| **Binary** | Make Binary, Convert to Mask, Erode, Dilate, Open, Close-, Median, Outline, Fill Holes, Skeletonize, Distance Map, Ultimate Points, Watershed, Voronoi |
| **Math** | Add, Subtract, Multiply, Divide, AND, OR, XOR, Min, Max, Gamma, Set, Log, Exp, Square, Square Root, Reciprocal, NaN Background, Abs |
| **FFT** | FFT, Inverse FFT, Bandpass Filter, Swap Quadrants, Custom Filter |
| **Morphology** | Gray Morphology |

The buttons are enabled once a dataset is open. The **3D** filters work across time, so they need a time-lapse dataset; on a single-timepoint dataset they stay disabled and their tooltip says why. Below the groups, a line reports the last result or error; the status bar shows it too.

### The tool dialog

Clicking a tool opens its dialog. The fields come from the tool's own parameters, with FIJI's defaults:

- **Source:** The channel to process. The active channel is chosen at start. For the **Binary** tools that work on a binary image (Erode, Dilate, Fill Holes and the rest), the list also offers the dataset's masks, marked **(mask)**; every pixel above zero counts as foreground.
- **Second image:** Only for **Image Calculator**, **Inverse FFT** and **Custom Filter**: the channel (or mask) to combine with the source.
- One field per parameter: a number box (limited to the allowed range), a tick box, a list of choices, or, for **Convolve**, a text box for the kernel (one row per line, values separated by spaces; odd width and height). Hover over a field for its meaning.
- **New channel:** The name of the result. It follows the source and the parameters until you type in it. It must not be the name of an existing channel.
- **Run** — Process and save the new channel. **Cancel** closes the dialog without changes.

A problem with the parameters (for example a kernel with an even side) is shown in red in the dialog, and nothing runs.

### Where PerCell differs from FIJI

- **Results are 32-bit.** Every result is a 32-bit (floating-point) channel. Binary results hold 0 and 255.
- **FFT keeps the image's size.** **FFT** saves the log power spectrum as a channel the size of the image. Edit nothing, or use it as the **Second image** of **Inverse FFT**: 0 removes those frequencies, 255 keeps only those.
- **NaN pixels** (for example a background set by **NaN Background**) are treated as missing by the smoothing, mean, variance, background, contrast, FFT and Math tools, so they do not spread into their neighbours.
- **Add Noise** and **Salt and Pepper** take a **Seed:** so the same result can be made again.
- **Find Maxima** outputs single points only. **Make Binary**'s **default** method is IsoData.

---

## Instructions

### Processing a channel

1. Open a dataset and choose the **Process** tab.
2. Open the group and click the tool, for example **Filters → Gaussian Blur...**.
3. Check **Source:**, set the parameters, and change **New channel:** if you want another name.
4. Click **Run**. The tab shows *Running…* while it works; you can keep using PerCell.
5. When it finishes, the new channel appears in the Session bar's channel list and in the viewer.

### Cleaning up a mask with binary tools

1. Click a **Binary** tool, for example **Fill Holes**.
2. In **Source:**, choose the mask (marked **(mask)**).
3. Click **Run**. The result is saved as a 0/255 channel; threshold it in [Analysis](06-analysis.md) to make it a mask again.

### Subtracting one channel from another

1. Click **Process → Image Calculator...**.
2. Choose **Source:** and **Second image:**, and set **Operation:** to **subtract**.
3. Click **Run**. The new channel holds *Source − Second image*.

### Processing many datasets

The same tools run over many datasets with `percell-batch-process`, from a terminal or the [Batch Tools](09-batch-tools.md) window. For example, to blur the GFP channel of every dataset in a folder:

```bash
percell-batch-process /data/h5/ --channel GFP --op gaussian_blur --param sigma=2
```

`percell-batch-process --list` lists the tools and `--describe KEY` one tool's parameters. See [Command-line tools](../cli.md#percell-batch-process--fiji-style-process-operations-across-datasets).

### Reproducing a processed channel

Each processed channel's operation and parameters (defaults included) are stored in the dataset. To make the same channel in other datasets, replay the record:

```bash
percell-batch-process /data/h5/ --from-record reference.h5:"GFP · Gaussian Blur sigma=2"
```
