# Writing on the pen display

This document describes the writing pad, stroke checking, whole-character freehand drawing, scoring, and how fonts are split into strokes. Reading tests are in [Reading tests and meaning](reading.md), and scheduling is in [Memory, scores and scheduling](memory.md).

## Writing pad

When a pen display (Wacom, Huion, or XP-Pen) is connected and **Characters** is enabled, words are also tested by writing. The lesson window shows the prompt and hides the characters, while a full-screen writing pad opens on the pen display (`chinese_daily/drawing.py`). Each page holds up to three characters so the boxes stay large; words of four or more characters appear alone. Boxes have wider gaps between separate words than between characters of the same word, laid out in one or two rows to maximise box size.

Each word on the pad carries a label showing its pinyin (32 pt beside 22 pt ink meanings, or 22 pt for pinyin alone). Completed character components and their meanings appear beneath the boxes (and in the lesson window), drawing unnamed Make Me a Hanzi components from `content/parts.toml` using the hanzi font's strokes; single-picture characters (such as 刀 and 也) show no component list. On two-word pages where two rows give bigger boxes, each word gets its own row with its label, component notes, and **Skip** button in a column to the left.

When a label is too wide for its space, it shortens before shrinking: standard labels trim the first meaning at its first semicolon, and meaning-only prompts keep the fewest semicolon-separated pieces needed to distinguish the word from every other begun word. If still too wide, a label above its boxes shrinks down to 25% without truncation while keeping clear of the preceding word's **Skip** button (side-column labels and component notes shrink down to 60% before eliding).

You may write words and characters in any order because each stroke routes to the box it lands in. Multi-word pages put a **Skip** button beside each word's label (in both autocorrect and freehand mode), and a bottom toolbar adds single-word **Skip**, **Hint** (autocorrect), **Clear** (freehand), and **Next ⏎** on answer mode: a skipped word accepts no more strokes, scores 0%, shows the answer once the page finishes, and changes the button to **Undo skip**.

### Given strokes and re-tests

Until you have written a character in full without any stroke hinted on two separate days (`GIVE_UNTIL = 2`), it starts with one third of its strokes (rounded down, chosen at random) pre-drawn in the same style as your own strokes. Remaining strokes must fit with them, and only strokes you write count towards the score. On the third unaided day, the character stays in autocorrect mode with zero given strokes as a bridge before entering freehand mode on the following day (`WHOLE_FROM = 3`).

On a writing re-test (after an earlier writing try that day was not right), any character you wrote right in that try is pre-filled in read-only grey (`LessonWindow._fill_in_right`). Pre-filled characters count for nothing in the score, are omitted from per-character scores and unaided-day counts (`DrawingResult.chars`, `DrawingPad.unaided`), remain pre-filled across subsequent re-tests until the word passes, and are named on the result's Writing line. Any typed pinyin or meaning fields on the same page pre-fill as on a reading re-test. Pre-filling is omitted when it would leave nothing to write or type, or when another word on the same page shares a character with the re-tested word.

## Stroke feedback and checking

Strokes may be drawn in any order and in either direction (`chinese_daily/strokes.py`), because only the resulting shape on the page counts. Each stroke is checked on two criteria:

- **Shape:** Normalised discrete Fréchet distance against remaining unwritten strokes across five small rotations (as in Hanzi Writer's quiz), ignoring short entry or exit pen flicks (up to 15% of stroke length). When Noto Serif differs noticeably from Make Me a Hanzi's Kai median on a turning stroke (`KAI_FALLBACK_DIFF = 0.30`), the Kai median is accepted as an alternate shape. Comparisons are skipped early whenever endpoint distances already exceed the acceptance threshold.
- **Place:** Position, angle, and length relative to strokes already written, using an adaptive scale-and-position fit where the bounding box itself contributes half a stroke's weight. The fit weights strokes by consensus so one stray stroke cannot pull the rest off target, and later strokes can relabel earlier ones whenever every stroke still fits. A stroke that fails the adaptive fit still passes if it matches a printed stroke directly in box coordinates, so tracing over a hint always counts.

In autocorrect mode, a right stroke snaps into the printed stroke at its canonical size and position in the box. A wrong stroke flashes red and fades while the top of the pad names the reason (`Wrong place`, `Wrong shape`, `Wrong angle`, `Too short`, `Too long`, or `Already written`). After two consecutive misses in a box (or when you tap **Hint**), the pad hints the unwritten stroke closest to your last miss in pale red.

### Accidental taps, combined corners, turning parts, and nearly right strokes

- **Accidental taps:** Any mark smaller than 40 units across (on the 1024-unit character square, `TAP = 40`) disappears on pen lift and counts for nothing in both autocorrect and freehand modes.
- **Strokes combined at a corner:** Strokes that meet at a corner (such as 女's 提 and 撇, 子's ㇇ and 亅, or 口 drawn as one loop) may be drawn without lifting the pen. The checker splits the drawn path at up to three sharpest corners over 60° (falling back to shallower bends over 30° if no sharp-corner split matches) and accepts it if each piece passes as a stroke, the printed strokes meet where the path turned (within 100 units, and within 30% / 180 units of the joined stroke's end), and all pieces fit one placement together. When every split piece matches strictly, the split takes precedence over a loose ("nearly right") single-stroke match or one that only matched by trimming a 15% flick.
- **Turning strokes written in parts:** A stroke that turns a corner (> 60° with legs at least 80 units long) may be written piece by piece, lifting the pen at the corner (for example, 又's ㇇ drawn as a horizontal followed by the rest). Each piece is accepted immediately and renders its corresponding portion of the printed stroke; the full stroke completes once every segment is present in any order. Parts use tighter limits than whole strokes (`PART_PLACE = 80`, length ratio `0.6–1.6`, angle `30°`) and never qualify as "nearly right". If you later draw the full turning stroke whole, previously accepted parts lying along it (average distance ≤ 100 units) are dropped uncounted; any part that does not lie along it is re-evaluated as a separate stroke (fading red as wrong in autocorrect, or left for messy-stroke checking in freehand).
- **Nearly right strokes:** A stroke failing place, angle, or length by up to 25% over the limit (or shape up to `SHAPE_NEARLY = 0.585`), or a hooked stroke (亅, 乚, 戈, 心) written without its upward end hook (`without_hook`), snaps to the printed stroke, displays an ink note (`Nearly right: wrong place`, `Nearly right: no hook`), and counts as written.

## Drawing a character whole

Once a character has been written in full without hints on three separate days (`WHOLE_FROM = 3`, counted across any word containing it — two days with given strokes plus one unaided autocorrect bridge day), that character automatically switches to freehand mode regardless of whether the other characters in its word are still in autocorrect mode.

In freehand mode, strokes remain as drawn in ink with no per-stroke feedback, hints, or pre-drawn strokes. **Undo** (at the start of the word's label line, dimmed when no strokes are drawn, **Ctrl+Z**, or **Backspace** when no text box has focus) removes the last stroke, **Ctrl+Shift+Z** restores it until a new stroke is drawn, **Clear** in the bottom toolbar empties the word's freehand boxes, and **Done** (at the end of the label line, or **Enter** in the lesson window) grades all freehand characters. Right strokes snap to printed strokes, wrong strokes stay red, extra strokes after completion count as wrong, and missing strokes appear in pale red with the answer. Any whole-drawn character that scores under 75% (or whose word is skipped) reverts to stroke-by-stroke mode across all words (`whole_misses`) until written unaided on a later day.

### Whole-character OCR check

Because stroke tolerances alone can pass one character that looks like another (such as 末 for 未, 已 for 己, or 不 written like 木), every whole-drawn character is evaluated offline by PaddleOCR's PP-OCRv5 server text recogniser (`chinese_daily/recognise.py`, ONNX in `data/paddleocr/`). If the model assigns the target character less than 2% probability (`LEAST = 0.02`), the drawing is flagged as misread: the recognised character appears in red in the corner of the box, your raw strokes remain drawn over pale red printed strokes, the result reports `Read as …`, and the word's score caps at 74% (`MISREAD_SCORE`). Pressing **A** (**Accept my writing**) removes the cap.

### Messy strokes and untidy characters

In a whole-drawn character that is not misread, wrong strokes are checked as **messy** (`Writing.messy` in `chinese_daily/strokes.py`): poor proportions are excused, but incorrect crossings are not. A messy stroke must match the shape of an unwritten printed stroke (or combined strokes, or the remaining leg of a partially written turning stroke, or a full turning stroke replacing its partial pieces) within wider bounds: up to `300` units off place (`3 × PLACE`), `1/3` to `3×` printed length, and up to `45°` off angle. If an unmatched stroke and open printed strokes still remain after an initial pass, the checker also tests shifting a short chain of already-accepted whole strokes (such as parallel sweeps in 家 that slid by one slot during the strict pass while a stroke was set aside), committing the shift only when every moved accepted stroke stays within strict relabel tolerances (`SETTLE`) and the messy pass covers strictly more printed strokes. Hookless targets (`_hookless_printed`) are checked against their hookless lengths and junctions. Short slanting strokes without sharp corners (arc length < 330 units and slant between 20° and 80°, `_is_dot`) qualify as dots and may point in any direction down to 20% of printed length.

Every messy stroke must preserve topological junctions with all other strokes: it cannot pass through a stroke where print stops or stays apart, nor stop short of or miss a stroke that it crosses in print. When the OCR model is at least 90% confident in the target character, minor non-crossing touching clashes are relaxed (`relax_clash`) while true crossings remain enforced. A stroke counts as stopping at another if it ends within 40 units of it, or within 15% of its own length capped at 60 units (`APART`, `APART_MOST`).

Messy strokes render in purple, incur no wrong-stroke penalty, and earn 0.75 of a stroke for each printed stroke they cover. A character that reaches 75% with messy strokes, or scores under 75% with only messy strokes (no outright wrong strokes) when the OCR model recognises it with at least 90% confidence (`SURE = 0.9`), is marked **Untidy** (scoring at least 75%), counts as right, stays in freehand mode, and does not trigger copying.

## Autocorrect and freehand

Every unfinished character box displays an **Autocorrect | Freehand** switch in a band above the box (kept outside the box so strokes starting near the edge do not trigger it). Switches and pad buttons (**Skip**, **Undo**, **Done**, and the bottom toolbar buttons) activate only on pen lift without dragging off, so a stroke beginning over a switch and continuing into a box draws normally.

- Switching **Freehand → Autocorrect** checks all strokes drawn so far in order, keeps right strokes, counts the rest as wrong, and shows a brief summary message on the pad.
- Switching **Autocorrect → Freehand** keeps already-checked strokes and skips OCR for that box (because it was not drawn completely freehand). On an unstarted box, switching to Freehand hides given strokes, and switching back before drawing restores them.

Manual mode switches apply to the current test only.

## Copying missed characters

Whenever a writing test leaves any character under 75% (or a word skipped), a **Copy** page follows the result, displaying only the missed characters (each as a printed box beside an empty freehand box, with two-word spacing between pairs) alongside interactive stroke-order animations (`StrokeAnimation`) in the lesson window. Each pair is labelled with that single character's reading in its word (32 pt) and its meanings for that reading (22 pt ink) so homophones like 在 and 再 stay distinct.

Every copy is drawn whole with **Undo** and **Done** and has no mode switch. After the 1-second guard, **Enter** or **Done** grades the copy first, then changes the button to **Next** so the next press advances. **Back** shows the test result and **Next** returns to the copy. Copying moves no memory score, does not count as an unaided writing day, and logs strokes to `data/strokes.jsonl` with `"copy": true`.

## Characters written as another

If you draw another known character in place of the asked character during a freehand test, the app treats it as a character mix-up rather than a writing miss when all four conditions hold:

1. The OCR reader identifies the other character with at least 50% probability (`MIXUP_LEAST = 0.5`).
2. Both characters appear in words you have learned, and the recognised character does not belong to another box on the same pad.
3. The strokes fail as the target character (under 75%).
4. The number of drawn strokes equals or is closer to the other character's stroke count than the target's.

The result shows **Written as …** and **Not counted**. No try is recorded, the word does not repeat for it, the character is not copied, and it remains in freehand mode. Instead, a **Mixed-up characters** comparison page and pad-written test follow immediately (see [Look-alike characters](reading.md#look-alike-characters)). Pressing **A** (**Accept my writing**) overrides the mix-up and counts the try normally. Autocorrect boxes never trigger mix-up detection because strokes are filtered against the target character as you write.

## Scoring

A writing try scores the weighted share of the word's strokes written from memory:

- Each right stroke scores smoothly by accuracy: 100% if exact, ~97% for a typical good stroke, ~94% at the checker limit, and ~92% at the nearly-right limit (`stroke_worth`).
- Messy strokes in freehand mode count 0.75 of a stroke; hinted, given, and unwritten strokes count 0.
- Each wrong stroke subtracts 0.25 of a stroke (`MISTAKE_COST`).
- **75% or higher is right** (`WRITE_RIGHT`); under 50% is a miss.

Multi-character words display and store per-character scores (`attempts.chars`). Finishing the last stroke (or skipping the last remaining word) submits the test and draws any missing strokes in pale red.

### Writing inside a lesson

- New words pass reading first, then alternate across directions. For due words, writing precedes reading (because reading reveals the characters) and speaking comes after both.
- Multi-character words whose characters each already have ≥ 80% writing consolidation inherit their weakest character's writing memory (`memory.inherit`), so one right try passes them.
- Each character written at ≥ 75% inside a longer word earns a right practice writing try for the standalone single-character word (if previously passed in writing, capped at a 30-day half-life), dropping that character's standalone writing test from the round if it passes. Longer words are therefore scheduled ahead of standalone single-character words.
- Words well learned in both reading and writing (≥ 87% consolidation in each) prompt from pinyin alone (requiring typed meaning, 35% of prompts) or meanings alone (requiring typed pinyin, 65% of prompts) when unambiguous among begun words, hiding component notes (and hiding audio on meaning-only prompts). The final score multiplies the drawing score by the reading retention factor for the typed field (for example, right writing with wrong meaning scores 40%).

Every stroke and OCR reading is logged to `data/strokes.jsonl`, which rotates at 20 MB (keeping one `.jsonl.1` backup).

## Splitting a character into strokes

Because fonts do not store stroke boundaries, `chinese_daily/glyphs.py` aligns Make Me a Hanzi's stroke medians to glyphs of the active hanzi font (`Noto Serif CJK SC` or `Noto Sans CJK SC`). Before splitting, `font_available` verifies via `QFontInfo` that the requested font family is actually installed so Qt cannot silently substitute an unrelated font.

The splitter works in four stages:

1. Scales Make Me a Hanzi's centre lines onto the glyph and snaps them onto matching ink pixels, weighting pixel run length along each stroke's direction.
2. Assigns single-stroke outlines whole.
3. Cuts multi-stroke outlines at sharp inward corners (> 35°), extending each cut slightly (`overshoot = 1.0` unit) across the boundary rays so Qt path subtraction cleanly separates regions without leaving hairline bridges. Assigns resulting pieces to strokes (keeping long single-stroke legs exclusive to that stroke, and reattaching tiny orphaned serifs/corners to adjacent strokes).
4. Refits each centre line to its assigned stroke ink so stroke checking matches the displayed font rather than Kai brush strokes.

Each candidate split is checked for empty strokes, overlapping centre lines, stray ink (> 20% far from its line), lines running across blank paper, large start-to-end angle drift, and step-by-step course drift (`_astray`). Failing splits retry with per-component sizing, whole-outline Hungarian matching, and nearest-pixel outline masking. Characters that the font lacks or that fail all checks fall back to Make Me a Hanzi's Kai outlines (~50 of 2,971 course characters in Noto Serif).

Splits are cached in `data/glyphs.sqlite` and generated on demand (or prebuilt across the entire course with `tools/split_glyphs.py`). Setting **Writing pad** to **Brush** under Display skips splitting altogether and draws every character using Make Me a Hanzi's Arphic Kai outlines directly.
