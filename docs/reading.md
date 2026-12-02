# Reading tests and meaning

How a reading try is asked, marked and scored; how a word's meanings and uses are tested; and the
pages and comparisons for words whose meanings overlap. The order of pages in a lesson is in
[lesson](lesson.md), and scores over days in [memory](memory.md).

## The test page

A test shows the characters, and asks for the pinyin with tone numbers (`ni3hao3`) and the meaning in
English. Tests come in groups: a page tests from 1 to √n words at random, where n is the number of
words learned so far. With nine words learned, a page tests one, two or three, each with its own
pinyin and meaning boxes. (A word asked for several meanings gets a box for each; see
[Meanings and uses](#meanings-and-uses).) Enter moves to the next empty box, and checks when there is
none after it.

If a syllable of the pinyin has no tone number, the first press of Enter or Check does not check it.
It outlines that pinyin box in orange, puts the cursor in it and turns the button into Check anyway.
The next press checks the answer as typed, with that syllable in the neutral tone. A writing test
does the same for any character on the pad not written in full, outlining its box. A stroke or an
edit takes the warning back, so that the next press looks again. Typing 5 for a neutral tone saves
the second press.

The result page shows each word with the marks for its answer, its meanings and an example, and its
etymology beside them where both fit. In a group each word has a card of its own, up to four side by
side; a word wholly right shows only its marks. A card gives the try's mark on the line of the pinyin
(99%, 7 of 7 strokes), and under it the pinyin with tone numbers, the rest of the mark (2 given) and
when the word is next to be tested. Similar words and etymology are folded away under their headings
wherever opening them would make the page longer, and left open where they fit beside a longer column
or card, or the page fits the window (`LessonWindow._open_folds`). A click opens or shuts one, and it
stays as clicked.

## How a try is scored

A try scores from 0 to 100% (`chinese_daily/grading.py`). Each syllable of the pinyin loses 30% of
its worth for a wrong initial, 30% for a wrong final, and 50% for a wrong or missing tone (a tone
counts only when the final is right). The try loses 85% times the share of the pinyin that was wrong,
and 60% for a wrong meaning. So with the meaning right, a wrong tone on a word of one syllable
scores 57%, and on one syllable of two, 78%; perfect pinyin with the meaning wrong scores 40%. A
nearly right meaning (shown ≈ on the result page) loses 30%, so with perfect pinyin it scores 70%. A
meaning is nearly right when it has some of the words of one gloss and at most one word besides
("remain" for 还有, "there still remain(s)"), or when it gives a meaning of one of the word's
characters other than a particle, suffix or measure word ("to exist" for 有的, from 有). The result
page shows the pinyin's share, the meaning's mark and the try's score.

The pinyin check accepts the tone changes that speech makes to 一, 不 and third tones. The meaning
check (`chinese_daily/meaning.py`) matches the answer against the dictionary glosses, and **A**
accepts a meaning it rejected, or found only nearly right. In a group, each such word's card has a
button of its own to accept its meaning, and the card's number key (**1** for the first card) presses
it; **A** works there too when only one meaning can be accepted. Pinyin typed in the meaning box, or
a meaning typed in the pinyin box, is read the right way round.

A try under 50% is a miss, and 90% or more is right. A word stays in the round until the tries since
its last miss add up to 2, a right one counting 1 and any other its score, and the last of them is a
right one. A word learned before that is right on its first try is passed at once. A try that is not
right brings the word back after two other pages, and a right one that is not yet enough after
three. When fewer pages are left, the day's sentences and poems come first, so that a word is not
tested again straight after its last try. If that still leaves too few pages before a reading test (a word added with **Learn 1 more word**
has the lesson to itself), reading tests of other words fill the gap. First come the words learned
today that are due to be read again ([memory](memory.md#reading-a-word-again-the-day-it-is-learned)); then words drawn at random, as for the words that fill a round
([memory](memory.md#filling-a-round)). These count as practice tries.

## Meanings and uses

A word with several uses asks for more of them as it is learned: one meaning at first, two once it
has been read right on three days, and three on six (`Store.uses_required`). Its uses are its entries
in `content/plain_meanings.toml` (看: to look at, to read, to visit), each with the synonyms it
takes, and they are what its pages show as its meanings. The test has a meaning box for each meaning
wanted (meaning, another meaning, a third meaning), one under another, and the meanings may go in
any order. Each box is marked on its own (`meaning.grade_boxes`): ✓, ≈ for a nearly right meaning,
or ✗; a box left empty is wrong. Each must name a different use. Of two boxes with words for one use
("look" and "see"), the second is wrong, and the result says "same meaning again"; a right meaning
that is none of the uses counts once. The meaning's mark is the mean of its boxes' marks, so one of
two meanings with perfect pinyin scores 70%. **A** counts every meaning typed that was not marked
right as right; an empty box stays wrong. Several meanings typed in one box, with semicolons or
commas between them, count as that box's one meaning, and each wrong one among them takes away one
use named, so that a list of guesses does not pass.

## Similar words

Words whose English meanings overlap come in groups in `content/similar.toml`, written for this
project: 51 groups from HSK 1 and 2, such as 到, 来 and 去 (to arrive, to come, to go), 会, 能 and
可以 (can), and 不 and 没 (not). Some pair a word with a longer word made from it, whose meaning
tests take the same answers (真 and 真的: really). Once two words of a group have been passed by
reading, the lesson shows a page with a card for each, saying what the word is for as against the
others, and a sentence that uses it. A comparison test follows a step later: three sentences from
the group, each with its English, its pinyin and a gap for one of the words to fill, picked by
clicking the word or typing its number (the number fills the first empty gap). Words that mean the
same (看到 and 看见) both fill their sentences' gaps. The result shows each sentence filled in
rightly, the word picked where it was wrong, and what each word is for. It reads the sentences out as
they are shown (the setting Answers to tests), each with its own Listen button, and **R** reads them
again. The test page does not read them, because the sentences would say the answers. A comparison
scores the share of gaps filled rightly, and has a memory score of its own, kept by the same rules as
a word's: it is tested again until it passes for the day, and comes back as its score falls. When
another word of the group is passed, its page comes again with that word marked new, and the next
comparison includes it. A group whose words fit the same sentences (没 and 没有, 人 and 人们) has no
sentences, so its page explains the difference and it is never tested. At most two groups are taught
for the first time in a day, in the order of the file. A word's page and its test results list its
similar words, with what each is for, once another of them is learned.
