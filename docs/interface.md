# The window, keys and settings

How the window is laid out, a first run's setup, the guide, the buttons that switch kinds of test
on and off, the keyboard shortcuts, the pinyin guide, and Settings. The lesson itself is in [lesson](lesson.md); the pages
each key opens are described with their skill, in [reading](reading.md), [writing](writing.md) and
[speaking](speaking.md).

## The window

The window opens maximised the first time it is opened after the app starts. A page with a great
deal on it falls into as many columns as will fit: the results of a group test (one card for each
word, three to a row), a word's meanings beside its etymology, the words of a writing test, and the
word list (two columns). A page with little on it stays a narrow card in the middle, and so does a
page of reading (a course lesson, a sound's page, a tone change, a tone explainer), whose lines ran
across the whole of a maximised window until 5 December 2026. A page of cards (a group's results,
similar words, look-alike characters) draws them on the paper; until 5 December 2026 they stood
inside a card of the page's own. The bar under the header shows how far the round has gone on the
pages of a round, and the course's lessons passed on the Course tab; elsewhere it is empty, where
until 5 December 2026 the word list, the sounds pages and the tone mistakes showed it full and red
after a round.

Right, nearly right and wrong are told by a mark in ink (✓ ≈ ✗), with the percentage where there is
one, and not by a colour: red, orange, green and blue are the colours of the four tones, and mean
nothing else on a page (since 4 December 2026). Until then they also meant wrong, nearly right and
right, so that an orange dāo in a result read either way. A syllable typed or heard is shown in the
colour of its own tone. One not right is struck through, with ≈ after it for a wrong tone and ✗ for
a wrong sound, and then the right syllable in the colour of its tone: yǒu shí ~~hòu~~ ≈ hou for 有时候
typed you3shi2hou4 (since 5 December 2026, at their request: until then "yǒu shí hòu ≈" said neither
which syllable was wrong nor what it should be). A score's bar is in
ink, with a notch at the 80% under which a word is due; and a box left unfinished is outlined in ink.
The main button, the links and the cursor's outline keep the app's own red, and so does the gap
of a comparison that the number keys fill; a word picked for a gap, or marked in an example or a
look-alike's words, is bold and underlined in ink (until 5 December it was red too, and 到 dào in red
read as a first tone).

Bold words are drawn at 600, the weight of the headings and buttons, in labels, the guides and on
the pad (`theme.rich`): Qt draws Noto Sans at 700 with about a third more ink than its own Bold
face, and until 5 December 2026 bold words stood out as blotches. A row of words (the characters,
their pinyin and meaning) stands on one baseline (`theme.on_baseline`); until then the larger
characters sat 8 to 15 px below the rest.

The unit of study is called a round everywhere (**Today's round**, **Again in this round**, **Words
in a round**, **Open today's round** in the tray menu); "lesson" is kept for a lesson of the course.

## A first run

With no settings file and no word begun, the window opens on a setup page: **You have**, with a
button each for a pen display and a microphone, switched on if one is found. **Start** keeps the
answers as the Characters and Speech settings, opens the guide once, and goes on to the home page.
"No pen display found" stands beside Characters only while Characters is on and no pen display is
found, so not for someone who has none.

## The guide

**G** on the home or done page, or the **Guide** link there, opens the guide
(`chinese_daily/guide.py`): a day and its rounds, what each test asks and what counts as right, how
scores, ranges and "due" work, and the keys. Its figures come from the modules that use them and
from Settings.

## Pronunciation

The course, the tones page, the sounds list and the tone mistakes are four tabs of one page, with a
row of tabs at the top of each (**Course · C**, **Tones · T**, **Sounds · V**, **Tone mistakes ·
M**). The **Pronunciation** link on the home and done pages opens the course; each key opens its tab
from the home page, the done page or another tab; and Back returns to the page the first was opened
from. Until 4 December 2026 each had its own link, five of the home page's seven.

## Switching tests on and off

The Tests buttons on the home and done pages switch each kind of test on (the button filled red) and
off, and the lesson is built again at once. **Characters** switches on the writing tests on the pen
display, and **Speech** the speaking tests on the microphone
([speaking](speaking.md#speaking-tests)). **Meaning** makes reading tests ask for the meaning of the
characters shown, and **Pinyin** for their pinyin. At least one of the two stays on; when only one
is left, its button is pale and will not switch off. A test that asks for the meaning alone gives
100% for a right meaning, 50% for a nearly right one and 0 for a wrong one. One that asks for the
pinyin alone scores as though the meaning were right, as for a word with no English gloss to check.
With **Tones** off, a tone typed or said wrongly, or left out, costs nothing; no tone number is
asked for; and neither tone explainers nor tone questions appear
([speaking](speaking.md#tones-the-words-change)). A writing test from the pinyin alone asks for the
meaning as well, so it comes only with Meaning on; one from the meaning alone comes only with Pinyin
on.

## The word list

**W** on the home or done page opens the word list: every word begun so far, with its reading and
writing ranges, and its speaking range where speaking tests can be given, along each row and then
down; a row opens the word's page, and the play button after its pinyin says the word (since 15
December 2026, at their request). **Order** puts the most recently begun first (**Newest**) or the
lowest score first (**Lowest score**, by the lowest of a word's scores that count). The search box
(Ctrl+F) keeps the words whose characters, pinyin (with tone marks, tone numbers or neither) or
meanings have what is typed, and Enter in it opens the first word found.

The list also opens from a round, by **W** or the **Word list** link at the top of the page, between
tests: on a result, a new word's page, a page of similar words, an explainer, or a sentence once
answered. Back returns to that page as it was. It does not open on a test not yet answered, which it
would answer.

**Back** at the foot of a page shows the page before it as it was left (since 5 December 2026, at
their request): a result, a new word's page, a page of similar words, an explainer, a sentence once
answered, or the course's lesson that ends a round, up to ten pages back; on the copy page, the
test's result. **Next** there shows the page after it, and in the end the page Back was pressed on,
as it stood, with what was typed or drawn on it. Since 7 December 2026, at their request, Back is on
every page of a round that has a page before it, a test waiting for its answer too, though the page
before may show the answer, and on the course's lesson in a round and the home and done pages; the
pages kept carry on from one round to the next. On a speaking test the microphone stops listening
while the page before is shown, and on a typing test the cursor goes back to its box. Until then
Back was not on a test waiting for its answer, the course's lesson or the home and done pages, which
forgot the pages kept. A page looked back at only shows: its buttons other than Listen do nothing,
and keys other than Enter, **R** and **Esc** wait until the page Back was pressed on is shown again,
except on a result. There **Accept my meaning** (**A**) and **Add my meaning** (**Shift+A**) still
work (since 8 December 2026, at their request): the try already on record is counted again, the
word's memory is worked out again from the day's tries, a test of the word that the miss brought back
leaves the round once the word passes, and the result is drawn again. A character written as another
you know, which left no try on record, cannot be accepted there.
A page drawn again for the same step (a result once **A** accepts its meaning) is not kept as the
page before it.

## Keys

**Enter** moves from the pinyin boxes to the meaning box, checks, and moves on; in the pinyin boxes a tone
number moves on to the next syllable, and **Space** moves on without one. Neither Enter nor the
Check button (greyed out in the meantime) will check a test in the first second after it appears, so
pressing Enter twice on a result cannot fail the next test unanswered; and holding Enter down counts
as one press. **R** plays the sound again; **A** accepts a rejected meaning (**Shift+A** adds it to the word's meanings), or a word heard
wrongly; **P** plays your recording after a speaking test; **Backspace** has a speaking test, or the
word of an explainer page, said again; **W** opens the word list; **M** the tone mistakes; **V** the
sounds list; **T** the tones page (**H** practises there); **C** the course in tones and sounds (on a
lesson's page **H** asks its questions and **Backspace** has you say its words; **0** answers Another
tone); **K** starts another round (from the done
page); **S** opens the settings page (from the home, done and word-list pages, where Enter saves);
**G** opens the guide; **F1** opens the pinyin guide; **Esc** hides the window; and **1** to **9** fill the first empty gap
of a comparison with that word, unless the comparison is written on the pad. Keys typed while the writing pad has the focus go to the lesson
window.

## The pinyin guide

The pinyin guide (F1, or the links on the home page and the test cards) explains pinyin, the four
tones with drawn pitch shapes and audio, and how to type tones as numbers.

## Settings

Settings are a page of the lesson window, opened from the home, done and word-list pages or the tray
menu. Characters are shown in a book-style (serif) font, and Settings can switch to the screen-style
(sans) one. **Writing pad** draws the characters on the pen display in that font, or in a brush
style (see [Splitting a character into strokes](writing.md#splitting-a-character-into-strokes)). Settings also choose the voice, the sound output and the microphone, each by its
PipeWire name, so that Speakers or Headphones stay chosen; the volume; and which pages play their
sound of their own accord: new words, writing tests, answers, and sentences and poems. Under
**Grading**, **Model** chooses what grades the English typed for a sentence: the NLI model, or one of
the language models on the llama.cpp server at the address in **llama.cpp server** (see [Sentence
translations](reading.md#sentence-translations)).
