# Icons: from raw pictures to the tray icon

Part of the [project documentation](README.md).

This document explains how the 36 Hare icons in `data/hare-icons/implemented-hare-icons/` are built from raw artwork in `data/hare-icons/hare-candidates/`, and how to add or edit an icon. The application code lives in `chinese_daily/icons.py` with tests in `tests/test_icons.py`.

## Runtime behaviour

- Every `*.png` in `data/hare-icons/implemented-hare-icons/` is a square, opaque 512 px picture of a Hare on the flag plate, named `hare-NN-name.png` (36 files in total).
- The app scales the selected icon as needed: 16–256 px for the tray and window icon, and 150 px (scaled by screen DPI) for the seal on the home and done pages. Each image is clipped to a rounded tile with a 4% margin and 20% corner radius, and a red "lesson waiting" dot (radius 21% of the tile) overlays the top-right corner when a round or follow-up is due.
- The tray icon and seal rotate to a different Hare every hour without repeating the previous one, and each app start picks a Hare different from the current launcher icon.
- Scaled images are cached by file modification time, so replaced files take effect at the next hourly rotation or restart.
- At startup (when using the main data folder), the app atomically writes the chosen Hare to `data/hare-icons/chinese-daily.png` (and `chinese-daily.ico` on Windows) and saves its filename in `data/hare-icons/launcher-hare.txt`. Desktop panels read launcher icons on startup, so manual restarts may not update the pinned taskbar icon until the next login.
- When `data/hare-icons/implemented-hare-icons/` is absent or empty, the app falls back to the dark `学` tile.

## Directory layout

| Path | Contents |
|---|---|
| `data/hare-icons/implemented-hare-icons/` | The 36 active 512 px icons. |
| `data/hare-icons/chinese-daily.png`, `launcher-hare.txt` | Written by the app at startup (plus `chinese-daily.ico` on Windows). |
| `data/hare-icons/hare-candidates/` | Unmodified source pictures (read-only). Baidu downloads keep their original names (`u=…` or hash). |
| `data/hare-icons/hare-workspace/` | Build assets: `cutouts/`, `plate.py`, plate PNGs, `compose.sh`, `psd/`, `psd-build/`, `brick-fur/`, and `retired/` (retired icons, scripts, and cut-outs). |

`data/hare-icons/` is a separate private git repository (`BING-XI/chinese-daily-hare-icons`) ignored by this public repository. A fresh clone displays the `学` fallback tile until that repository is cloned into place:

```bash
git clone https://github.com/BING-XI/chinese-daily-hare-icons.git data/hare-icons
```

In the sections below, `hare-workspace/` refers to `data/hare-icons/hare-workspace/`.

## Build pipeline

Six stages turn raw artwork into an icon.

### 1. Cut out the Hare

In Photoshop, **Select > Subject**, invert, and clear produces a transparent PNG of the same dimensions in `hare-workspace/cutouts/`, driven per image by `cutout.jsx`:

- **Pre-thicken outlines:** Most images run the Minimum filter at radius 1 px before selection so thin line art stays legible at 22 px. Exceptions are `brick` (no black line art), `angry` and `tracker` (small sources with bold outlines), and `phone` (Minimum runs *after* cutting because thickening first confused Select Subject).
- **Expand selection by 1 px** before clearing (except `tracker`) to remove pale background fringes.
- **Pre-transparent sources:** `stand-c` needs no cutout; `angry`, `wish`, `glance`, `bashful`, `wave`, and `greet` are cleaned in step 2.

Where Minimum leaves a silhouette edge unlined, `silhouette.py` adds an outer stroke in step 2 without touching interior line art. Colour-flooding via ImageMagick is not used because it breaks on thin outlines and misses enclosed pockets between ears and head.

### 2. Per-image cleanup scripts

Small Pillow scripts (`python3 -I script.py`) in `hare-workspace/psd-build/` and `hare-workspace/brick-fur/` finish individual cut-outs:

| Script | Target icons | Purpose |
|---|---|---|
| `pockets.py` | `phone` | Flood-fills an enclosed background wedge inside a bounded box that Select Subject missed. |
| `darkengrey.py` | `phone` | Darkens neutral grey outlines to near-black while leaving pink shading intact. |
| `blackoutline.py` | `sunglasses` | Converts semi-transparent grey-teal sky fringes along the outline to black. |
| `silhouette.py` | `wander` | Draws a silhouette outline (typically 2 px) along unlined outer edges such as the right foot. |
| `trim_fringe.py` | `glance`, `bashful`, `wave`, `greet` | Removes white matte outside transparent PNG outlines (`8.png`, `2.png`, `hare-standing-cap.png`, `16.png`). |
| `angry_clean.py` | `angry`, `wish` | Whitens cream sticker borders and warm shading and trims fringes on transparent sources; mirrors `angry` so its cropped ear meets the tile edge (`--no-flip` for `wish`). |
| `furmask.py`, `recolour_fur.py` | `brick` | Recolours cream fur to white and peach shading to light grey inside a fur-only mask from `cutouts/brick.before-colour.png` into `cutouts/brick.png`. |

### 3. Choose the crop box

Each icon defines a square crop box `x:y:side` in its cut-out's pixel coordinates inside `compose.sh` (coordinates may extend outside the image into transparency):

- Prefer head-and-shoulders framing (head covering half to two thirds of the tile width, ear tips near the top) so icons remain recognisable at 22 px.
- Account for the hidden 4% tile margin and top-right lesson dot.
- Keep watermarks, captions, and source margins outside the crop box.

### 4. Flag plate

All icons share one background plate (`hare-workspace/plate-580.png`), built by `plate.py` from `new2.jpg`:

- The five stars are extracted from `new2.jpg` by yellowness, scaled to 85%, and placed at `(46, 34)` so the large star clears the rounded corner.
- The red faceted background is synthesised as an 8 × 8 grid of slightly irregular shaded quads sampled from uncovered regions of `new2.jpg` (Content-Aware Fill smears uncovered areas rather than reconstructing crisp facets).

### 5. Compose

`hare-workspace/compose.sh` scales the plate to 512 px, resamples each cut-out by `512 / side` using Lanczos filtering, composites it onto the plate, and writes `hare-NN-name.png` into `implemented-hare-icons/` (or a custom output directory argument).

A fresh run reproduces all **29 scripted icons** byte for byte. The **7 hand-edited PSD icons** (`01-stand`, `11-brick`, `19-angry`, `30-window`, `31-cheeky`, `32-note`, and `36-wish`) are currently exported directly from Photoshop and will be overwritten by a full `compose.sh` run unless their edits are folded back into `cutouts/`.

### 6. Layered PSD files

`hare-workspace/psd/<name>.psd` provides a 512 × 512 editable document with four layers:

1. `GUIDE: tile edge + lesson dot` (hidden; shows the clip mask and dot, and should never be exported visible).
2. `Hare` (embedded full-resolution smart object; `brick` adds a second `Outline` smart object).
3. `Flag: stars` and `Flag: facets` (split plate layers).

Flattened Photoshop exports differ slightly along edges from `compose.sh` output because Photoshop's resampling differs from ImageMagick's Lanczos filter.

## The 36 icons

Sources sit in `data/hare-icons/hare-candidates/` (Baidu downloads listed by leading number). "Cut" means step 1 with Minimum 1 px. Numbers **21** (`21-whistle`, kept in `hare-workspace/retired/` with crop box `75:395:380` if ever restored) and **35** are skipped. Eight icons (`26`–`28`, `30`, `33`–`34`, `37`–`38`) show the whole figure rather than head and shoulders.

| Icon | Source | Notes |
|---|---|---|
| 01 stand | `u=2297786643,…` | Cut; hand-edited PSD exported at 512 px. |
| 02 cheer | `u=609016507,…` | Cut. |
| 03 laugh | `u=1755741380,…` | Cut; crop excludes white margins. |
| 04 wink | `u=3086014548,…` | Cut. |
| 05 content | `738d2233…` | Cut. |
| 06 closeup | `u=3860530688,…` | Cut; crop excludes a watermark. |
| 07 smug | `15191201.jpg` | Cut. |
| 08 shout | `u=523176092,…` | Cut; right half of a landscape image. |
| 09 annoyed | `u=4239727056,…` | Cut. |
| 10 glance | `8.png` | Head and chest; `trim_fringe.py`; crop `-40:40:200`; small source (114 px of art). |
| 11 brick | `3a6959ae…` | Select Subject + 12 px black sticker outline (`brick-rabbit.png` + `brick-band.png` merged to `brick.png`), fur whitened (`brick-fur/`); hand-edited PSD exported at 512 px. |
| 12 giggle | `630d9efb…` | Cut; crop stays above the speech bubble. |
| 13 phone | `u=409885501,…` | Select Subject then Minimum 1 px; `pockets.py`, `darkengrey.py`. |
| 14 salute | `hare-saluting-sky-book.png` | Cut (sky background). |
| 15 happy | `u=1224740342,…` | Cut. |
| 16 sulk | `15155041.jpg` | Cut. |
| 17 rifle | `a83b86c2…` | Cut. |
| 18 sunglasses | `05201321825018.jpg` | Cut; `blackoutline.py`; small source (200 px). |
| 19 angry | `hare-angry.gif` | Pre-transparent; `angry_clean.py` (mirrored), box `-22:-22:250`; hand-edited PSD exported at 512 px. |
| 20 stand-c | `FullbodySheetHARE.webp` | Pre-transparent; crop starts outside image bounds. |
| 22 tears, 23 headphones | `new.jpg` | Single cut split at `x = 283` into `tears.png` and `headphones.png`. |
| 24 astonished | `63f7-hwzkfpv4767181.jpg` | Cut including the crate it leans on, extending off the bottom edge. |
| 25 tracker | `tracker_hare.jpg` | Cut without Minimum or grow; small source (288 px wide). |
| 26 wander | `newset/1.jpg` | Cut; `silhouette.py` restores foot outline; whole figure, crop `-30:147:517`. |
| 27 smirk | `newset/10.jpg` | Cut; whole figure, crop `-46:145:531`. |
| 28 sentry | `newset/11.jpg` | Cut; whole figure, crop `-149:329:1234`. |
| 29 bashful | `2.png` | Pre-transparent; `trim_fringe.py`; box `8:-12:280`. |
| 30 window | `5.jpg` | Manually masked in PSD (dim room); whole figure, hand-edited PSD exported at 512 px. |
| 31 cheeky | `3.jpg` | Cut; box `0:11:430`; hand-edited PSD exported at 512 px. |
| 32 note | `4.jpg` | Cut; small source (180 px); box `-44:-10:270`; hand-edited PSD exported at 512 px. |
| 33 sit | `27.jpg` | Cut; whole figure; box `-28:229:600`. |
| 34 paw | `23.jpg` | Cut; whole figure; box `-42:177:600`. |
| 36 wish | `21.png` | Pre-transparent (`angry_clean.py --no-flip`); hand-edited PSD (`Lines` + `Wish`) exported at 512 px. |
| 37 wave | `hare-standing-cap.png` | Pre-transparent; `trim_fringe.py`; whole figure, box `-290:-22:1300`. |
| 38 greet | `16.png` | Pre-transparent; `trim_fringe.py`; whole figure, box `-35:-23:560`. |

## Scripting Photoshop under Wine

Photoshop 28.0.0 runs under Wine via LinDobe (`~/.local/bin/adobewine photoshop /tmp/hare-psd/script.jsx`). Scripts from `psd-build/` run from `/tmp/hare-psd/` (visible to Photoshop as `Z:\tmp\hare-psd`), read tab-separated Windows-path job files beside them, write logs there, disable dialogs (`app.displayDialogs = DialogModes.NO`), and exit when finished. `WarnRunningScripts 0` in `PSUserConfig.txt` suppresses the script warning dialog.

Verified working calls in ExtendScript under Wine:

- `app.open`, **Select > Subject** via `executeAction(stringIDToTypeID("autoCutout"))`, and selection operations (`invert`, `expand`, `feather`, `clear`, `fill`, `bounds`).
- **Magic Wand:** `setd` on `Chnl`/`fsel` with `putObject(cTID("T   "), cTID("Pnt "), point)` (`Hrzn`/`Vrtc` in `#Pxl`), plus `Tlrn`, `AntA`, and `Cntg` (nesting under `Pnt ` directly fails).
- **Levels:** `activeDocument.activeLayer.adjustLevels(0, 255, 1.0, 0, 255)` or an `Lvls` descriptor nested inside an `Adjs` list (`Chnl`/`Cmps`, `Inpt`, `Outp`, `Gmm `).
- **Hue/Saturation:** `HStr` descriptor with an `Adjs` list holding one `Hst2` object (`Chnl`/`Cmps`, `Clrz`, `H   `, `Strt`, `Lght`, and `stringIDToTypeID` for `presetKind`/`presetKindCustom`).
- **Content-Aware Fill:** `Fl  ` event with `Usng` = `FlCn`/`contentAware` (requires a selection; works technically, though unsuitable for the plate).
- `applyMinimum`, saving/loading selections in extra channels, layer creation/reordering/removal/`duplicate` across documents, `resizeCanvas`, `crop`, `resizeImage`, `flatten`, PNG/PSD save, and **Place Embedded** (`Plc `) for smart objects.

Key caveats:

- `charIDToTypeID` accepts strictly 4-character IDs; longer identifiers (`presetKind`, `presetKindCustom`, `contentAware`, `sampleAllLayers`) must use `stringIDToTypeID`.
- `paste` centres layers and misplaces transparent-margin cut-outs, so use `duplicate` instead.
- Saving a PNG requires a single flattened layer, no extra channels, and an existing target directory.

## Adding or changing an icon

### Adding an icon

1. Place the source image in `data/hare-icons/hare-candidates/`.
2. Add a row to `hare-workspace/psd-build/cut-job.tsv` (relative source path, Minimum radius, grow px, cut-out name), run `run-cutouts.sh`, and copy `/tmp/hare-psd/out/<name>.png` into `hare-workspace/cutouts/`.
3. Run any needed cleanup scripts and inspect the cut-out on red at 2× zoom for fringes, speckles, or trapped background pockets.
4. Append `NN:name:cutout:x:y:side` to `compose.sh` and run `./compose.sh`.
5. Inspect the output at 22, 32, and 48 px alongside existing icons.
6. Build its layered PSD (see below).

### Changing an icon

- **Via Photoshop:** Edit `hare-workspace/psd/<name>.psd`, keep the guide layer hidden, and export a 512 px PNG over `implemented-hare-icons/hare-NN-name.png`. Update `cutouts/` or `compose.sh` as well if you want full rebuilds to preserve the change. Remember that the 7 hand-edited icons (`01-stand`, `11-brick`, `19-angry`, `30-window`, `31-cheeky`, `32-note`, `36-wish`) currently come from Photoshop exports rather than `compose.sh`.
- **Via cut-out or crop:** Update `cutouts/` or `compose.sh`, run `./compose.sh` (into a scratch directory first if you do not want to overwrite the 7 hand-edited icons), rebuild the PSD, and verify only the target icon changed.

## Rebuilding everything

- **Cut-outs:** `hare-workspace/psd-build/run-cutouts.sh` runs `cutout.jsx` across `cut-job.tsv` into `/tmp/hare-psd/out/`. Split `new.png` at `x = 283` into `tears.png` and `headphones.png`, and run `blackoutline.py` on `sunglasses.png`. Non-`cut-job.tsv` icons use: `stand-c` (pre-transparent), `brick` (`brick-split.jsx` + `brick-fur/`), `phone` (Minimum after cut + `pockets.py` + `darkengrey.py`), `angry` (`angry_clean.py`), `wish` (`angry_clean.py --no-flip`), and `glance`/`bashful`/`wave`/`greet` (`trim_fringe.py`).
- **Plate:** `python3 -I plate.py <new2.jpg> <plate-580.png>` writes the plate and its `-facets` and `-stars` layers (scaled 512 px copies live in `psd-build/layers/`).
- **Icons:** Run `hare-workspace/compose.sh` (and re-export the 7 hand-edited PSDs afterwards if overwriting `implemented-hare-icons/` directly).
- **PSDs:** Copy `psd-build/` assets into `/tmp/hare-psd/` (`layers/` with `facets-512.png`, `stars-512.png`, and `guide.py`'s guide; bounding-box-cropped `src/<name>.png` matching `psd-job.tsv`), then run `build-psds.jsx` to generate `psd/*.psd` and flattened `check/*.png` previews.

## Known limits

- The flag plate's facets are synthesised approximations; only the five stars come directly from `new2.jpg`.
- Small sources soften at large sizes (such as the 150 px HiDPI seal): `10 glance` (114 px of art), `32 note` (158 px), `36 wish` (167 px), `30 window` (168 px), `29 bashful` (183 px), `18 sunglasses` (200 px), `19 angry` (228 px), and `25 tracker` (288 px wide).
- The 8 whole-figure icons (`26`–`28`, `30`, `33`–`34`, `37`–`38`) render smaller faces at 22 px than head-and-shoulders icons.
- Several icons retain small ground shadows beneath the feet from their source artwork.
- `hare-workspace/cutouts/before-fixes/` preserves earlier cut-outs for icons `13`, `18`, `19`, and `24`.
