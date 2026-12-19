# Writing on the pen display

How a writing test works: the pad, how each stroke is judged, what a writing try scores, and how a
character is split into the strokes the font draws. Reading tests are in [reading](reading.md); the
review schedule is in [memory](memory.md).

## The pad

When a pen display is connected (a Wacom, Huion or XP-Pen screen; the **Characters** test button
switches this off), words are also tested by writing. The window shows the pinyin and the meaning,
plays the sound, and hides the characters; you write them on a full-screen writing pad on the pen
display (`chinese_daily/drawing.py`), with a wider gap between words than between the characters of
one word. A writing page has at most three characters, so that the boxes stay big, and a word of
more is written alone. The words go in one row, or in two where that gives bigger boxes.

On the pad, each word is labelled with its pinyin and its first two meanings (for a word written
from one of them, that one alone). The meanings are in 22 pt and in ink, and the pinyin beside them in
32 pt, as on a copy's label (since 6 December 2026, at their request; until then the pinyin was in
22 pt and the meanings in 15 pt, grey beside the pinyin). Pinyin alone is in 22 pt, and the label's
line is as high as its largest text. Once a part of a character has been written in full, the part and
its meaning appear beside it, as they do in the window. The label goes on one line above the
word's boxes, and the parts on one line under them. With two words, where that gives bigger boxes,
each word gets a row of its own, with its label, parts and
Skip button in a column to the left of its boxes. A label too long for its room shows its first
meaning alone, up to its first semicolon, or for a word written from its meanings, as few of their
pieces between semicolons as no other word begun fits ("to love" for 爱, where 喜欢 fits "to like; to
be fond of"). It is shrunk to fit only if that is still too long, so that the boxes keep their
size; it also keeps clear of the Skip button of the word before it. Until 18 December 2026 the first
meaning was shown whole (爱好's "to like; to be fond of; to take pleasure in; to be keen on"), and a
label written from meanings alone had no shorter form; they asked for the change the day after a
gap's label in a comparison was shortened the same way
([Look-alike characters](reading.md#look-alike-characters)). A label on its line is shrunk as
far as it needs to be, and is no longer cut off (since 6 December 2026, at their request, after the
larger labels were cut off on pages of three one-character words: 59 of 249 labels written from
meanings alone, in the course's first 600 words). Until then it was shrunk to 60% at most and cut off
beyond that, as a label in a column beside its boxes, and the parts under the boxes, still are.
Until 5 December a label was
shrunk at once (to 60% at 135%, for three words of long meanings), and began 16 px after the word
before's Skip, so that "Skip yòng" read as one.

All the words and their characters may be written at once, in any order, since each stroke goes to
the box it is written in. With more than one word on the pad, each word has a Skip button at the end
of its label. A skipped word takes no more strokes and scores 0; its answer is shown with the others'
once the test is over, and the button then reads Undo skip.

Strokes may come in any order and either way round (`chinese_daily/strokes.py`): what counts is the
shape on the page. Each one has to be the shape of a printed stroke (as in Hanzi Writer's quiz,
ignoring a flick of the pen at either end), and in the right place relative to the strokes already
written. The width, height and position of your writing are fitted from its strokes, with the box
counting for half a stroke. Once that fit is undone, each new stroke has to lie near its printed
stroke, at about the same angle and of about the same length. The fit goes with the majority, so one
stroke out of line with the others cannot move where the rest are expected, and a later stroke can
change which printed stroke an earlier one is taken to be. A stroke that fails against the fit, even
as nearly right (below), but lies where the pad draws a printed stroke of its shape in the box,
within the same limits, is right too, so that a stroke traced over its hint always counts.

Each character starts with a third of its strokes (rounded down) written for you, drawn like your
own and picked at random each time, so that what is left to write changes: two of the six strokes of
会, one of the five of 他. The rest has to fit with them, and the score counts only the strokes you
write. The test page shows each part of the character that means something of its own once it is on
the pad in full, with its meaning and whether it gives the character's meaning or its sound; the
result shows every part, and how the character came about. Make Me a Hanzi leaves some parts unnamed
(the hand in 有); `content/parts.toml` names them, and they are shown drawn from their strokes in the
hanzi font, since the font lacks most such components. A character that is one picture (刀, 也) has
no parts shown. Once you have written a character in full without a stroke shown, on two separate
days, it starts empty.

A re-test (a writing test of a word whose last writing try that day was not right) fills in what
that try got right, so that only what it got wrong is written or typed again
(`LessonWindow._fill_in_right`; since 11 December 2026, at their request, as reading re-tests do).
Each character written right in that try is filled in on the pad: all its strokes are given, in
grey, it takes no strokes, and the pad starts at the first character left to write. Pinyin or
meanings typed beside the writing are filled in as on a reading re-test (see
[reading](reading.md)). A character filled in counts nothing in the score, as strokes given never
have, so a re-test of 喜欢 with 喜 filled in is right only if 欢 is written right. It is not counted
as written a second time either (`DrawingResult.chars`, `DrawingPad.unaided`), so it gives no more
credit to its own word or to the days on which it was written without a stroke shown. A character
stays filled in on each later re-test until the word is written right, and the result's Writing row
names it (", 喜 filled in"). Nothing is filled in where that would leave nothing to write or type,
or for a word tested beside another word that has one of its characters, since what is filled in
could give away part of the other word's answer.

## Stroke feedback and scoring

A right stroke turns into the printed one, in the same font as the reading pages and drawn at the
printed size and place in the box, however large or small you write (as are hints and the answer). A
wrong one shows red and fades, and the top of the pad says why (Wrong place, Wrong shape, Wrong
angle, Too short, Too long, Already written).

A mark less than 25 units across (the box is 1024), such as the pen touching down by accident,
disappears as the pen lifts and counts nothing, in a character drawn whole too (since 13 December,
at their request, after a dot 13 units across, drawn where 他's 丿 begins, counted as a wrong stroke).
Until then only a mark whose path was shorter than 12 units did, and a pen held still for a moment
jitters further than that. No stroke smaller than 58 units across had been taken as right.

Strokes that meet at a corner may be written in one, without lifting the pen (their rule, 6 December
2026: the test is of memory and recognition, not of calligraphy): 女's 撇 and the short stroke under it
as a ㇇, 口 as one loop. The stroke is cut at its corners, each piece has to be right as a stroke by
itself, and the printed strokes have to meet where the pen went from one to the next: the end of one
within 100 units of the other (the box is 1024), at a point near that one's end (within three tenths of
its length, and 180 units). So an angle drawn in one stroke is 人 and is not 八, whose strokes stay
apart, and a bar and an upright in one are no 王, whose upright meets the middle of the bar. 女's 撇
begins a little above the end of its rising stroke, and 文's a quarter of the bar from its end; both
count as meeting. The pieces also have to fit one placement of the character together, since they were
written in one. Until then two strokes written in one were a wrong stroke.

A turning stroke may be written in parts as well, the pen lifted at its corners (since the afternoon of
6 December 2026, at their request: 又's ㇇ in 对 as a horizontal and then the rest). Each part is right by
itself, at once, and shows as that share of the printed stroke; the stroke is written when every segment
of it is, in any order, with other strokes between. A stroke is taken as a part only if it is no whole
stroke any way, and a part is held to closer limits than a whole stroke (within 80 of its place, 0.6 to
1.6 times its length, 30 degrees), because a short straight line is easily like one; it is never
"nearly right". A stroke begun in parts may still be written whole, and its parts are then dropped,
uncounted, if they lie along it (on average within 100 units of it as drawn). A part that does not was
another stroke: it is judged again, as if drawn last, and is wrong if it is no stroke then, though in
a character drawn whole it may yet be messy; with autocorrect it fades in red as a wrong stroke does
(since 19 December, at their request: in 地 drawn whole that day, a 丿 atop 土, as in 他's 亻, was
taken as 𠃌's bar and vanished when 𠃌 was written whole). Replayed on the 1,005 characters drawn whole
in the stroke log up to 19 December, 13 have a part that is now no stroke. It is wrong in 11: the 丿
of 地, once on 13 December and five times on 19 December; a horizontal under 去's ㄙ on 12 December;
and four of 6 to 10 December drawn far from the character asked. It is messy in two: 过 of 6
December, drawn as 时, and 些 of 14 December, whose tall 丨 of 止 had been taken as part of 匕's 乚,
because 止's short 一, drawn rising at 40°, had been taken as 匕's 丿. 匕's own 丿 is still wrong
there: 止's 一 is no horizontal even as messy, so one stroke is wrong either way. Written
with autocorrect, a horizontal above 欠 in 欢 on 12 December is wrong too. A part that lies along its
stroke, as in 到 on 9 December (41 units), stays uncounted. 阝's 丨 in 那, taken as part of ㇌ because
㇆'s upright had been taken as that 丨, is that 丨 again, and so is the first inner 一 of 自 in 道, taken
as the bar of a ㇆ that was messy, with the other two 一 moved back to their places. A part counts for
its share of the stroke in the score. Until then a part alone was refused with "This
stroke turns a corner, so the pen must stay down as you round it" (since 29 November). From 03:08 to
04:08 on 6 December a part was kept on the pad instead, neither right nor wrong, until a later stroke
made the whole stroke with it, and a wrong stroke that only looked like such a part stayed on the pad as
if it had been taken (two in 道 that night), so that was taken out.

Replaying the stroke log of 24 November to 6 December (16,578 strokes) through the checker before and
after parts: no stroke that was right is judged otherwise; 232 that had been refused are right, 204 of
them refused before for stopping at a corner. About ten of the 232 are wrong strokes that lie along a
part (a hooked vertical in 他 taken as the upright of its 乚).

Replaying the stroke log of 24 November to 6 December (15,089 strokes) through the checker before and
after: 66 strokes that had been refused are right (26 of them 女's corner in 好 and 她, 7 文's 一 and 丿 in
这, 6 the 口 of 就), and every other stroke is judged as it was.

Checking a stroke compares its shape with every printed stroke at five small rotations, which took up
to a second for a stroke that failed. A comparison is now left out when the two curves' first points,
or their last, already lie further apart than any stroke is taken from (the distance used cannot be
less than that), which leaves every verdict as it was and made the same replay six times as fast.

A stroke that fails a check of place, angle or length by less than a quarter of its limit again (or
whose shape is a little further off), and that looks most like the stroke it is taken as, is nearly
right. It turns into the printed one, the pad says in ink what was off (Nearly right: wrong
place), and it counts as written; the result says how many strokes were nearly right. A stroke
written without the hook that flicks back up at the end of 亅, 乚 or 戈 is nearly right too (Nearly
right: no hook). After two misses in a row the pad shows the next stroke.

## Drawing a character whole

A character is drawn whole once it has been written in full, with no stroke shown, on two days
(the same count that ends the strokes drawn for you; a character counts wherever it was written).
The other characters of its word may still be written stroke by stroke: in 家人, 人 is drawn whole
while 家 is checked as the pen lifts. Stroke-by-stroke feedback lets you try strokes until one is
kept, which jogs the memory (their request, 2 December). Until 3 December the word's own writing
had to have four right days, and no word was ever drawn whole: a word written that well is not due,
or is the least urgent of those due, and a single character is kept up by the longer words it is
written in. Until 4 December a word was drawn whole only once each of its characters could be, so
人 in 家人 was written stroke by stroke while 家 was not yet written reliably.

The strokes of a character drawn whole are not checked as the pen
lifts: they stay as you drew them, in ink, nothing is said, no stroke is shown after misses, and
no part is drawn for you. **Undo** on the pad, or Ctrl+Z, takes the last of them back, as Backspace does when no
box for typing has the focus; since 4 December Ctrl+Z does so even when a box has it, and Ctrl+Shift+Z puts
back the stroke last taken back, until a stroke is drawn. **Done**,
at the end of the word's label line, judges the word's characters drawn whole; Enter in the lesson
window judges every one still open and checks the page. Undo stands at the start of the label line,
over the left edge of the word's first box (since 5 December; until then it stood 8 px left of Done,
which cannot be taken back). The strokes are judged in the order drawn, with the same checks
and scoring as above: right ones turn into the printed strokes, wrong ones stay red, a stroke
drawn after the character is complete is wrong, and strokes not drawn count nothing and show in
pale red with the answer. A character drawn whole that scores under 75% (or whose word is skipped) is written
stroke by stroke again, in every word, until it has been written in full with no stroke shown on a
later day (`whole_misses` in `data/progress.sqlite`, `Store.written_reliably`).

Then each character is read as a reader would read it (`chinese_daily/recognise.py`), since the stroke
checker allows each stroke a range of lengths and places, and so passes some characters that read as
others: of the course characters, it passes the printed strokes of 末 as 未, 已 as 己, 干 as 千, 无 as 天
and 儿 as 几, in 39 pairs. The reader is the PP-OCRv5 server text recogniser of PaddleOCR (Apache-2.0),
run offline. A character it finds less than 2% likely reads as another: that character shows in red in
the corner of its box, your strokes stay as you drew them over the printed ones in pale red, so that
you can see why, the result says "Read as 末", and the word scores at most 74%, just under the mark
for right. **A** (Accept my writing) takes the cap off, as for a meaning, since the reader is
sometimes wrong.

In a character that does not read as another, a wrong stroke may be only messy (since 11 December, at
their request: messy can excuse poor proportions, but not a stroke crossing another where it should
not). It has to have the shape of a printed stroke not yet written, or of several written in one. A
turning stroke written only in part counts as not yet written, and its parts are dropped, as for a
stroke written whole (above), if a messy stroke is taken as it (since 19 December, at their request: 地's 𠃌, drawn whole in 地上 and in 地点,
went red with its bar shown as written, since another stroke had been taken as that part). It may lie
three times as far from where it belongs as a right stroke may, be from a third to three times as long
as printed, and point up to 45° away; a dot may point any way and be as short as a fifth of its length.
It has to meet every other stroke as print has it: a stroke that passes through another where print
has it stop at that one or not meet it, or that stops at or misses one it crosses in print, is wrong
(`Writing.messy` in `chinese_daily/strokes.py`). A stroke stops at another if it ends within 40 units
of it, or within 15% of its own length but no more than 60 units (since 13 December, at their
request: 地's 乚 had gone red because 也's 𠃌 began 96 units left of it, where print has 180, and
with no cap on the share, anything under 164 units of the 1,100-unit 𠃌 counted as stopping).
Replayed on the 665 characters drawn whole up to 13 December, the cap turns two wrong strokes messy:
that 乚, and the 一 of 在 in 现在 of 11 December, which crosses its 丿 85 units below the 丿's top
(217 in print). A messy stroke shows in purple, is not counted as
wrong, and counts three quarters of a stroke for each printed stroke it is taken as. The result's
Writing row says how many there were.

A character that reaches 75% with messy strokes is untidy: it counts as written right, and the result
has an Untidy row with the character in purple. So is one under 75% with no stroke wrong but messy
ones that the reader finds at least 90% likely (since 10 December): it scores 75%. An untidy character
is not written stroke by stroke again or copied. A character drawn whole is thus read as another,
drawn wrong (under 75%), right, or untidy, and the stroke log records which (`outcome`, with its messy
strokes as `messy`). From 10 to 11 December every character under 75% that the reader found at least
90% likely was untidy, whatever its wrong strokes, and all its wrong strokes showed in purple. Replayed on the 493 characters
drawn whole up to 11 December, the rule of 11 December makes 7 characters drawn wrong untidy (现 in
出现 among them) and 6 untidy ones drawn wrong, among them 太 with its 一 not across its 丿, 要 with the
inner strokes of 覀 through its bottom line, and 次 twice with the rising stroke of 冫 drawn as a long
hooked upright. In 31 characters already right, it shows the one wrong stroke as messy.

Measured on 2 December 2026: the reader read 99.8% of the course characters' printed strokes as
themselves, and caught 35 of the 39 look-alikes (not 已 and 己 either way round, 叼 for 叨, or 挎 for
垮). Of 986 characters you had drawn by hand stroke by stroke, it read 89.7% as themselves and found
3.7% less than 2% likely (2.1% of those drawn with no stroke rejected). About half of those look
misread to a reader too: 不 with its vertical through the top line reads as 木, 人 with its strokes
apart as 八, 们 with a straight 亻 as 门.

## Autocorrect or freehand

Each box has a switch above it, **Autocorrect | Freehand**, which puts that character into one way
of writing for the test, whichever the lesson chose. The half for the way it is written is in pale
red, and the switch goes once the character is finished or its word skipped. Until 5 December one
switch at the top right of the pad switched every character at once (since 4 December, at their
request), and each box said its way in its corner while some were written one way and some the other. Autocorrect checks each stroke as the pen lifts, as in [Stroke feedback and scoring](#stroke-feedback-and-scoring) above; freehand
draws the character whole, as in [Drawing a character whole](#drawing-a-character-whole). The
switches sit in a band above the boxes rather than in them, so that a stroke begun in a box's corner
is never taken for a tap on its switch; the band makes the boxes 10–14% smaller on a page with two
rows of them, and up to 4% smaller on a page with one. Strokes drawn freehand are checked in the order drawn when you switch to
autocorrect: right ones are kept, and the rest count as wrong strokes. Strokes already checked stay
when you switch to freehand, and a character not yet begun loses the strokes drawn for it, which
come back if you switch it back before drawing a stroke. A
character switched to freehand after a stroke was checked is not read as a reader would, since it
was not drawn whole. The choice holds for that test only; the next test chooses as the lesson does.

A switch, like **Skip**, **Undo** and **Done**, acts when the pen lifts from it without having moved
off it: a stroke begun on one and drawn into a box is a stroke in that box. Until 5 December a switch
acted as the pen touched it, so that a stroke begun a few pixels above a box turned its character to
freehand and was lost, and with it the strokes drawn for you.

## Copying a character not written right

When a writing test leaves a character not written right (its own score under 75%, or its word
skipped), a **Copy** page follows the result (since 4 December 2026). The pad shows the printed
character in one box and an empty box beside it, and you write the character in the empty box while
looking at the printed one. Each character copied has its pair of boxes and a label of its own,
which names it alone: its reading in its word and that reading's meanings, such as xiàn, "to appear;
present", for 现 copied from 现在. The reading is in 32 pt, and the meanings in 22 pt and in ink, since
the meanings are what tells apart two characters read alike (在 and 再 are both zài). Until 6
December 2026 the reading was in 22 pt and the meanings in 15 pt grey, which went unread on the
tablet at its angle, and 在 was drawn for 再 (their request). The window shows the character with the
same reading and meanings.
Until 6 December 2026 the label was the word's pinyin and meanings, so that over the printed 地 and
an empty box, dìdiǎn read as 地点 with 点 still to write, and 点 was drawn. For a few hours that day
the syllable copied was bold and underlined instead, which left zài, and the meanings of 现在, on the
copy of 现 (their request both times). Every copy is
drawn whole (freehand), with **Undo** at the start of its label line and **Done** at its end,
since the evening of 5 December, at their request. That morning only a character drawn whole in the
test was copied whole, and the rest were written stroke by stroke, each stroke checked as the pen
lifted with the printed character beside it (so were 时候 and 从 that evening); before that every
copy was written stroke by stroke. Only the characters not
written right are copied: for 我们 with 们 missed, 们 alone. Two characters copied stand as two pairs
of boxes, as far apart as two words (until 5 December the four boxes stood evenly spaced). Enter or
**Next** leaves the page at any
point, though not in its first second, so that a second press of Enter meant for the result cannot
pass over it. While the copy is not yet judged, the button reads **Done**, and Enter
judges the copy first, as Done on the pad does; the button then reads **Next**, and the next press
leaves (until 5 December it read Next throughout). **Back** shows the test's result again, and Next
there comes back to the copy as it was ([Back](interface.md)).

Before this, a missed character was shown as the answer and next written from memory a few pages
later, with no writing of it in between: on 4 December 爱 scored 54, 18, 43, 6, 48, 49, 72, 92 and 30%
in nine tries. Copying moves no memory and counts as no try, and it is not a day on which the
character was written with no stroke shown, so it brings neither the strokes drawn for you nor whole
drawing any closer. The pad has no Autocorrect | Freehand switch while copying, and the strokes are
logged to `data/strokes.jsonl` with `"copy": true`.

## A character written as another

A character drawn whole that is another character you know, written in its place, is not taken for
the character asked for written wrong (since 6 December 2026, at their request: 点 drawn for 地 in
地点 brought a Copy page of 地 and a writing test of 地点 again, though writing 地 was never what went
wrong). It is taken as the other character when all of these hold:

- the reader reads the drawing as the other character, and finds it at least 50% likely;
- both characters are in words you have learned;
- the strokes don't pass as the character asked for (its own score is under 75%);
- as many strokes were drawn as the other character has, or a number nearer its count than the
  count of the character asked for. Three strokes of 地 that happen to read as 点 are therefore 地
  written badly, and 地 is still copied.

The result then says **Written as 点** where it would say Read as, and **Not counted** where it would
say whether the word comes again. The try is not recorded, the word does not come back for it in the
round, and the character is not copied; a character drawn whole goes on being drawn whole. The page
of the two characters follows the result instead, with their test after it, written on the pad
([Look-alike characters](reading.md#look-alike-characters)). **Accept my writing** (A) takes the
drawing as the character asked for after all, and the try then counts as any other does.

A character written stroke by stroke is never taken for another: each stroke is checked against the
character asked for as the pen lifts, so that another character cannot be written in full that way.

## Scoring

A writing test scores the share of the word's strokes written from memory, as a percentage. Each stroke counts by how close it came to the printed one once the whole character is fitted; or in
the box, if it is closer there, for a stroke taken for where it lies in the box. A usual good stroke
scores 97%, one at the checker's limits 94%, one at the limits of nearly right 92%, and the score
falls ever faster the further off the stroke is. A stroke shown, or not written (the word unfinished or skipped), counts
nothing, and each wrong stroke takes off a quarter of a stroke; a messy stroke of a character drawn
whole (see above) is not wrong, and counts three quarters of a stroke instead. Under 50% is a miss, and 75% or more
is right: the test is to show that you know what the characters look like, not that you write them
neatly. A few wrong strokes, or one stroke shown in a character of eight strokes or more, still pass
it, while the score still shows how well you wrote. The last stroke (or skipping the last word left)
checks it, and the pad then adds the strokes you did not write, in pale red.

Each word on the pad is scored on its own. A word of two or more characters also shows each character's own score on its result (Characters: 现
61%, 在 97%). Every writing try keeps them (`attempts.chars`, read by `Store.character_scores`), so
that the character a word failed on is on record even where it is no word of the course itself.

A new word is read until its reading is passed, and only then written. From then on each try brings
the word back after the usual gap, the other way until you have passed it that way, and then the same
way until you have passed both. (Until 4 December the round queued a writing test after the first
reading test, which the window gave as a reading test, the word being not yet passed by reading: of
that word alone, and again after every miss, where a word missed comes back once.) Otherwise a lesson's pages take turns between writing, reading and speaking tests, writing first. A
word due both ways is read only once you have written it, since a reading test shows the characters,
and said only after both. Its reading test then comes on a page between two pages without reading
tests, a few tests on. A word that comes back after a try waits for
the end of the page it would land in, so that the pages stay as they were put together.

A word of two or more characters that you already write well (each character in another word whose
writing has two right days or more) is first written as a review. Its writing starts from the
writing memory of its least well written character, so that one right try passes it, and its next
test follows from that memory. Each character you write rightly in a longer word (75% of its own strokes or more)
also counts as a practice writing try of the word that is that character alone, if you have passed
that word's writing before: writing 他们 rightly counts for 他. When that passes the character's
writing for the day, its own writing test is dropped, so that a lesson writes a word of one character
after the longer words due with it, and a writing page never has both.

A word well learned both ways (each score's consolidation at 90% or more, about four right days) is
written from its pinyin alone, typing its meaning too, or from its meanings alone, typing its pinyin
too, one or the other at random. Either is used only when no other word begun, written with other
characters, has the same pinyin (他 and 她 are both tā) or fits every one of the meanings (你 and 您
are both "you"); a word fitting neither keeps the usual writing test. These tests explain no parts on
the pad, and the one from the meanings has no sound, since either would give part of the answer away.
The last stroke checks the test only once the box is filled in; Enter in a filled box checks it once
the pad is done. The try scores the drawing's score, times what a reading try keeps for the pinyin or
meaning typed: written rightly from the pinyin with the meaning wrong, it scores 40%. The pad appears
only for writing tests. Every stroke is logged to `data/strokes.jsonl`.

## Splitting a character into strokes

Fonts do not record which part of a glyph is which stroke, so `chinese_daily/glyphs.py` matches each
glyph to Make Me a Hanzi's strokes. It places Make Me a Hanzi's stroke centre lines on the glyph, and
gives each of the font's outlines to the stroke it holds.

An outline holding several strokes (Noto Sans joins strokes that touch; Noto Serif draws 艹 as its
bar with two short strokes across it) is cut where its edge turns sharply inwards, which is where
strokes meet. That also cuts off Noto Serif's serifs and corners (the shoulder at the top of 木's 丨,
the triangle ending a bar), so a piece left apart from the rest of its stroke goes to the stroke
beside it, rather than showing by itself when the wrong stroke is written. A piece stays where the
stroke's line reaches it by crossing a stroke written earlier (艹's verticals below the bar), since
that stroke already fills the gap, and where it is nearly as large as the stroke's largest piece,
since it may then be the stroke's own.

Each centre line is then fitted to the middle of its stroke's ink, from one end of the stroke to the
other, so that your writing is checked against the shapes you see (我's bar is level in Noto Serif
and rises in Make Me a Hanzi). A line carries on round a corner and over a crossing, and stops at a
gap in the paper.

A split is judged as it is before its serifs go back, since a serif far from its line often marks a
poor split. It is made again, with each part of the character first sized to the font, if any of
four faults appears: two strokes' lines running along the same ink (尤's bar took the top of 口 in 就);
a fifth of a stroke's ink lying far from its line (口's bottom bar took 口's right side in 叫, where 口
is three times as tall as in Make Me a Hanzi); a line running over the paper (口's bottom bar in 呢
rose on past 口); or a stroke longer than a dot pointing far from where it points in Make Me a Hanzi. If that fails too,
the lines are placed using whole outlines, since Noto Serif draws nearly every stroke as an outline
of its own: each stroke is given the outline that fits it best (艹's outline goes to all three of its
strokes), and its line is placed on that outline alone before the split is made again.

Every split is also checked step by step along each line. A line that heads away from Make Me a
Hanzi's for a long stretch holds another stroke's ink, even when it points roughly the right way from
end to end: in 喝, 日's 丨 took the slant of 勹, and in 阵, 车's bottom bar took the lower curve of 阝.
This check is made on the split as it would be taken, with its serifs back: made on the split before
its serifs went back, it passed over sound splits of 嚼, 妒 and 霞 for worse ones. The ways above are
tried first with this check as well, but a split that passes it is not taken over one that passes
the other checks more surely, both before and after its serifs go back: in 摊, a split that passed
them only after gave 隹's top bar to its 丨. Failing that, the ways are tried once more with each line
placed on only the part of its outlines nearer to it than to any other line, since Noto Serif draws
each 口 of 喜 with its left side and top bar as one outline; these splits need the check too (the bar
of 号 took the slant of 丂's ㇉, which Noto Serif draws with the bar). Failing both, the first split
that passes the other checks is taken, since Noto Serif draws some dots and hooks
differently from Make Me a Hanzi (火's first dot curls to the left). A character with no split that
passes the other checks keeps Make Me a Hanzi's strokes and is drawn in its brush style on the pad (50
of the course's 2,971 characters in Noto Serif).

A piece at a corner or a crossing goes to both strokes there. The split taken is then made once more
with each long piece that only one stroke's line runs along given to that stroke alone, and kept if
it passes the same checks. Noto Serif draws the right side of 中's 口 as an outline of its own, and the bottom bar, which meets
it at its foot, used to share it with 𠃍. A writing test that gave the bar therefore showed that side
while 𠃍 still had to be written in full.

Splits are kept in `data/glyphs.sqlite`. A lesson makes the ones it needs when it opens, and
`tools/split_glyphs.py` makes them all ahead of time, since a character that falls back can take
several seconds while the window waits.

The **Writing pad** setting, under Display, is **Same as Font** at first. Set to **Brush**, it draws
every character on the pad in Make Me a Hanzi's own outlines, as a character that falls back is
drawn, and the lesson splits nothing (since 11 December 2026, at their request, after 喜 was drawn
so). Make Me a Hanzi's outlines come from two of Arphic's Kai fonts, AR PL KaitiM GB and AR PL UKai,
and its centre lines are drawn on them, so that nothing has to be fitted.
