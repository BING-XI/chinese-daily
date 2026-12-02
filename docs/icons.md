# Icons: from raw pictures to the tray icon

Part of the [project documentation](README.md).

How the Hare icons in `data/hare-icons/implemented-hare-icons/` are made from the raw pictures in
`data/hare-icons/hare-candidates/`, and how to add one or change one. The app's side of it is
`chinese_daily/icons.py`, with tests in `tests/test_icons.py`.

## What the app does with them

- Every `*.png` in `data/hare-icons/implemented-hare-icons/` is an icon: a square, opaque 512 px
  picture of a Hare on the flag plate, named `hare-NN-name.png`. There are 28.
- The app scales one to the size it needs: the tray from 16 px, the window icon up to 256 px, and the
  seal on the home and done pages 150 px times the screen's scale. Each picture is clipped to a
  rounded tile with a margin of 4% and a corner radius of 20%, and the red "lesson waiting" dot is
  drawn in the top right corner (radius 21% of the tile). So the 4% margin round each edge is never
  seen, and the top right is often under the dot.
- The tray icon is another Hare every hour, never the same one twice running, and the seal follows
  it. A start also takes a new Hare, never the one the launcher shows.
- A new or replaced file is used the next time that Hare is drawn, the scaled copies being kept by
  file time: so at the next hourly switch, or at the next start.
- The window icon and the launcher's icon (`data/hare-icons/chinese-daily.png`, 256 px) use the same
  pictures.
- At every start the app writes the Hare it chose into the launcher's icon and its name
  (`data/hare-icons/launcher-hare.txt`), so the launcher, tray, window and seals change together.
  The launcher keeps that Hare while the app runs (the tray and seal move on hourly). The panel
  reads the launcher's icon only when it starts, so a manual restart may show the new Hare there
  only at the next login.
- Without pictures, or with a picture missing, the icon is the old 学 tile.

## Where things are

| Where | What |
|---|---|
| `data/hare-icons/implemented-hare-icons/` | the 28 icons in use |
| `data/hare-icons/chinese-daily.png`, `data/hare-icons/launcher-hare.txt` | written by the app at each start |
| `data/hare-icons/hare-candidates/` | the raw pictures, as found: image search results and downloads. Only ever read. Files from Baidu keep their names (`u=…`, or a hash) |
| `data/hare-icons/hare-workspace/` | everything the icons are built from: `cutouts/`, `plate.py`, the plate pictures, `compose.sh`, `psd/`, `psd-build/`, `brick-fur/` |

Below, `hare-workspace/` means `data/hare-icons/hare-workspace/`.

## The process

Six steps turn a raw picture into an icon.

### 1. Cut the Hare out

In Photoshop, **Select > Subject**, invert, clear: the background becomes transparent, and the result
is saved as a PNG of the same size in `hare-workspace/cutouts/`. The work is done by script
(`cutout.jsx`), one line per picture.

- **Thicken the lines first.** Every picture gets the Minimum filter at radius 1 px before the
  selection, except brick, angry and tracker: dark lines grow by a pixel on each side, so that thin
  line art survives being shrunk to 22 px. Brick has no black line art, and angry and tracker are
  small and already have a bold outline (which made the angry sticker blocky).
- **Grow the selection by 1 px** before clearing (except tracker), so that the pale fringe of the old
  background goes too.
- **Exceptions.** `stand-c` came with a transparent background and needed nothing. The phone Hare
  gets its Minimum *after* the cut (thickening first confused Select Subject). The brick and angry
  Hares have their own steps, below.

The Minimum grows every dark line, not only the silhouette. Where the cut leaves part of the
silhouette itself without a line, `silhouette.py` (step 2) draws one there, and the interior line art
is left alone.

Flooding the background by colour was tried first, with ImageMagick. It stops at thin outlines,
leaves a speckle of half-covered pixels, and cannot reach pockets between ears and head, so it is not
used.

### 2. Fix what the cut missed

Small Pillow scripts finish particular pictures (system Python 3, run as `python3 -I script.py`).
They are kept in `hare-workspace/psd-build/` and `hare-workspace/brick-fur/`.

| Script | On | What it does |
|---|---|---|
| `pockets.py` | phone | opens a wedge of background that Select Subject filled in (a flood from a seed, kept inside a box) |
| `darkengrey.py` | phone | deepens the grey outline to near-black; only neutral greys, so the pink shading stays |
| `blackoutline.py` | sunglasses | the half-transparent fringe along the outline, grey-teal from the old sky, becomes black |
| `silhouette.py` | wander | draws a line along the silhouette where the cut left none (the right foot's edge), and nowhere else; the width is in cut-out pixels, usually 2 |
| `angry.py` | angry | enlarges 4x, drops the pale fringe, gives the outermost ring the line's colour, and carries the body below the picture with a closed, rounded outline |
| `furmask.py`, `recolour_fur.py` | brick | the cream fur becomes white and the peach shading light grey, inside a mask of the fur only. Run on `cutouts/brick.before-colour.png` (the cut-out as Photoshop made it) to remake `cutouts/brick.png` |

### 3. Choose the crop

Each icon has a crop box in the cut-out's own pixels, `x:y:side`: the square that becomes the tile. It
may start outside the picture, where the outside is transparent. The boxes are the list inside
`compose.sh`.

- Head and shoulders, with the head about half to two thirds of the tile's width (more for close-ups)
  and the ear tips near the top. Full-body pictures become a white blob at 22 px.
- Remember the hidden 4% margin, and the dot in the top right corner.
- Keep the box clear of anything baked into the picture: watermarks, captions, white margins.

### 4. The plate

All the icons share one background, the flag: `hare-workspace/plate-580.png`, made by `plate.py` from
`new2.jpg`.

- The five stars are the real ones, cut out of `new2.jpg` by their yellowness, scaled to 85% and set
  at (46, 34) so that the big star clears the tile's rounded corner.
- The facets are an imitation, not recovered pixels: a grid of 8 x 8 slightly irregular quads, each
  shaded from dark to light, in colours sampled from the parts of `new2.jpg` that no rabbit covers.
  The rabbits cover most of that picture. Patching was tried, and Content-Aware Fill too: it is
  scriptable here (see above), but it is unsuitable for the plate. It fills from what the rabbits
  leave, so that it smears the remaining red into plausible blur instead of recovering the design;
  and what is under a rabbit cannot come back from pixels that are not there.

### 5. Compose

`hare-workspace/compose.sh` builds every icon: it scales the plate to 512, scales the cut-out by
`512 / side` (Lanczos) and places it so that the crop box's corner is the tile's corner. It writes
`data/hare-icons/implemented-hare-icons/hare-NN-name.png` for each line of its list, or into a
folder given as an argument. A fresh run reproduces the installed icons byte for byte.

### 6. The layered file

`hare-workspace/psd/<name>.psd` is each icon for editing in Photoshop, 512 x 512, with these layers:

1. `GUIDE: tile edge + lesson dot`, hidden: the rounded tile the app clips to, and where the dot
   goes. Never export it.
2. `Hare`: the cut-out as a smart object with the full-resolution picture embedded, so that it can be
   moved or scaled without going soft. For brick, `Outline` is a second smart object.
3. `Flag: stars` and `Flag: facets`: the plate in two layers.

Flattened, they differ from the installed icons only by thin lines along edges (Photoshop's
resampling against Lanczos).

## The 28 icons

Sources are in `data/hare-icons/hare-candidates/`; Baidu files are given by the first number in their
name. "Cut" is step 1 above, with Minimum 1 px; the three newest show the whole figure rather than
head and shoulders.

| Icon | Source | Notes |
|---|---|---|
| 01 stand | `u=2297786643,…` | cut |
| 02 cheer | `u=609016507,…` | cut |
| 03 laugh | `u=1755741380,…` | cut; the crop leaves out white margins |
| 04 wink | `u=3086014548,…` | cut |
| 05 content | `738d2233…` | cut |
| 06 closeup | `u=3860530688,…` | cut; the crop leaves out a watermark |
| 07 smug | `15191201.jpg` | cut |
| 08 shout | `u=523176092,…` | cut; the right part of a landscape picture |
| 09 annoyed | `u=4239727056,…` | cut |
| 10 glance | `u=390284281,…` | cut; small source (281 px wide) |
| 11 brick | `3a6959ae…` | Select Subject; a black band 12 px wide just outside it, on a layer below (the sticker outline); fur whitened (`brick-fur/`). `cutouts/brick-rabbit.png` and `brick-band.png` are the two layers, `brick.png` is them merged |
| 12 giggle | `630d9efb…` | cut; the crop stays above the speech bubble |
| 13 phone | `u=409885501,…` | Select Subject, then Minimum 1 px; `pockets.py`, `darkengrey.py` |
| 14 salute | `hare-saluting-sky-book.png` | cut (a sky background) |
| 15 happy | `u=1224740342,…` | cut |
| 16 sulk | `15155041.jpg` | cut |
| 17 rifle | `a83b86c2…` | cut |
| 18 sunglasses | `05201321825018.jpg` | cut; `blackoutline.py`. Small source (200 px) |
| 19 angry | `u=600697239,…gif` | Select Subject plus a polygon of the body added to the selection (its body runs off the picture, and the selection lost it); `angry.py`, so its cut-out is 912 x 976 and its box 976 |
| 20 stand-c | `FullbodySheetHARE.webp` | already transparent; the crop starts outside the picture |
| 21 whistle | `u=839982237,…` | cut; the crop leaves out a watermark |
| 22 tears, 23 headphones | `new.jpg` | one cut of both; split at x = 283 into `tears.png` and `headphones.png` |
| 24 astonished | `63f7-hwzkfpv4767181.jpg` | cut, the box it leans on included; the box runs off the bottom of the tile |
| 25 tracker | `tracker_hare.jpg` | cut without Minimum or grow; small source (288 px wide) |
| 26 wander | `newset/1.jpg` | cut; `silhouette.py` gives the missing foot outline; the whole figure, crop `-30:147:517` |
| 27 smirk | `newset/10.jpg` | cut; the whole figure, crop `-46:145:531` |
| 28 sentry | `newset/11.jpg` | cut; the whole figure, crop `-149:329:1234` |

## Photoshop by script

Photoshop 2027 runs under Wine through the LinDobe launcher. A script is run with
`~/.local/bin/adobewine photoshop /tmp/hare-psd/script.jsx`. The scripts in `psd-build/` expect to
sit in `/tmp/hare-psd/` (seen from Photoshop as `Z:\tmp\hare-psd`), read their job from text files
beside them (tab-separated, Windows paths), write a log there, and quit Photoshop when done. They
set `app.displayDialogs = DialogModes.NO`. The "are you sure you want to run this script?" prompt is
off: `WarnRunningScripts 0` is in `PSUserConfig.txt` in the Photoshop settings folder of the LinDobe
prefix.

The following work there, and the scripts use them. All were tried on 28.0.0 under Wine.

- `app.open`, **Select > Subject** as `executeAction(stringIDToTypeID("autoCutout"))`, and the
  selection operations: invert, expand, feather, clear, fill, bounds.
- **The magic wand.** The DOM has no Magic Wand, so it is `setd` on the selection channel: a `null`
  reference to `Chnl`/`fsel`, then the click point as the value (`T   `) of that property, a
  `putObject(cTID("T   "), cTID("Pnt "), point)` whose point holds `Hrzn` and `Vrtc` in `#Pxl`,
  then `Tlrn`, `AntA` and `Cntg`. The point must not be put under a descriptor key of its own: with
  `putObject(cTID("Pnt "), ...)` Photoshop answers "The command 'Set' is not currently available".
- **Levels**, through the DOM: `activeDocument.activeLayer.adjustLevels(0, 255, 1.0, 0, 255)`. A
  `Lvls` descriptor also works: an `Adjs` list of one `Lvls` object with a `Chnl`/`Cmps` reference,
  `Inpt` and `Outp` lists, and a `Gmm ` double (a gamma below 1 darkens, above 1 lightens).
- **Hue/Saturation** as an `HStr` descriptor: an `Adjs` list of one `Hst2` object with a
  `Chnl`/`Cmps` reference, `Clrz` false and the integers `H   `, `Strt`, `Lght`. The optional
  `presetKind` needs `presetKindType`/`presetKindCustom`, all through `stringIDToTypeID`.
- **Content-Aware Fill** as the `Fl  ` event (not `fill`), with `Usng` = `FlCn`/`contentAware` and,
  optionally, `Opct` = `#Prc` 100 and `Md  ` = `BlnM`/`Nrml`. It needs a selection. It works, but is
  unsuitable for the plate (step 4).
- The Minimum filter: `applyMinimum`.
- A selection stored in and loaded from an extra channel.
- Layers: add, move, remove, and `duplicate` into another document, which keeps the position.
- `resizeCanvas`, `crop`, `resizeImage`, `flatten`, PNG and PSD saves.
- **Place Embedded** as the raw command `Plc `, which gives a smart object.

The IDs are the fiddly part, and the reason the first attempts read as failures of Photoshop.
`charIDToTypeID` takes exactly four characters; every longer name (`presetKind`, `presetKindCustom`,
`contentAware`, `sampleAllLayers`) must go through `stringIDToTypeID`, or the call stops with "Illegal
Argument" before Photoshop sees it. `Lvls` and `HStr` also want the adjustment nested in an `Adjs`
list, and the Fill event is `Fl  `, not the word "fill".

What does not work, however it is called:

- `paste`: it centres what is pasted, so a layer with transparent margins lands in the wrong place.
- A PNG save needs one layer, no extra channel, and a folder that exists; otherwise it fails with
  "The parameters for command Save are not currently valid".

## Adding a Hare

1. Put the picture in `data/hare-icons/hare-candidates/`.
2. Cut it out with `hare-workspace/psd-build/run-cutouts.sh`: add a line to `cut-job.tsv` (source
   relative to `data/hare-icons/hare-candidates/`, Minimum radius, grow, cut-out name), run the
   script, and copy `/tmp/hare-psd/out/<name>.png` into `hare-workspace/cutouts/`.
3. Fix what needs fixing, and check it on red at 2x: speckle, pale fringe, lost parts, background
   pockets.
4. Add a line to the list in `compose.sh`, `NN:name:name:x:y:side`, and run `./compose.sh`.
5. Look at the result at 22, 32 and 48 px, and beside the others.
6. Build its PSD (step 6).

## Changing one

- **In Photoshop:** edit `hare-workspace/psd/<name>.psd`, hide the guide, and save as a 512 px PNG
  over `data/hare-icons/implemented-hare-icons/hare-NN-name.png`. The compose script will overwrite
  that, so change the cut-out or the crop box too if the change should survive a rebuild.
- **The cut-out or the crop:** put the new cut-out in `cutouts/` or change the line in `compose.sh`,
  run `./compose.sh`, rebuild the PSD, and check that only that icon changed.

## Rebuilding everything

- Cut-outs: `hare-workspace/psd-build/run-cutouts.sh` runs `cutout.jsx` over the 20 lines of
  `cut-job.tsv` and writes PNGs to `/tmp/hare-psd/out/` (copy the ones you want into
  `hare-workspace/cutouts/`). From there, split `new.png` at x = 283 into `tears.png` and
  `headphones.png`, and run `blackoutline.py`
  on `sunglasses.png`. The other four are not in `cut-job.tsv`: `stand-c` is already transparent,
  `brick` uses `brick-split.jsx` and `brick-fur/`, `phone` takes Minimum after the cut plus
  `pockets.py` and `darkengrey.py`, and `angry` adds the body polygon before `angry.py`.
- Icons: `hare-workspace/compose.sh`, which puts the cut-outs on the plate.
- Plate: `python3 -I plate.py <new2.jpg> <plate-580.png>` writes the plate and its two layers
  (`-facets`, `-stars`). Facets and stars scaled to 512 are kept in `psd-build/layers/`.
- PSDs, from the scripts in `psd-build/`, copied into `/tmp/hare-psd/`:
  1. `layers/` holds the plate's layers scaled to 512 (`facets-512.png`, `stars-512.png`) and the
     guide drawn by `guide.py`.
  2. For each icon that has a PSD, crop its `cutouts/<cutout>.png` to its content (its bounding box)
     into `src/<name>.png`, and shift the crop box by that bounding box's corner. `psd-job.tsv` is
     that list: name, files (`file=layer name;…`, top layer first), x, y, side, width, height.
     Brick's two files are `brick.png` and `brick-band.png`, cropped alike.
  3. `build-psds.jsx` reads `psd-job.tsv` and writes `psd/*.psd` and a flattened `check/*.png` of
     each. It also opens two of them again and logs the size of what their smart objects embed.
  To rebuild some, give it only their rows. `brick-split.jsx` (job in `brick-job.txt`: the source
  picture) is needed only to cut the brick Hare into its two layers again.

## Known limits

- The facets of the plate are imitations of the artwork's; the stars are real.
- Four sources are small: 18 sunglasses (200 px), 19 angry (228 px), 10 glance (281 px wide) and 25
  tracker (288 px wide). They are soft at large sizes, such as the 150 px seal on a HiDPI screen.
- Icons 26–28 show the whole figure, so the Hare is smaller than in the head-and-shoulders icons: at
  22 px it is a small white figure with a cap, and its face is less clear.
- A few Hares carry their picture's own shadows (a dark patch under the feet).
- `hare-workspace/cutouts/before-fixes/` holds the cut-outs as they were before the last fixes to
  13, 18, 19 and 24 (24 without its box).
