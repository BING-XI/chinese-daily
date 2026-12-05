# Memory, scores and scheduling

How a word's score is kept, what the range beside it means, when a word learned today is read again,
and how a round fills its spare places. The tests themselves are in [reading](reading.md),
[writing](writing.md) and [speaking](speaking.md); the day's shape is in [lesson](lesson.md).

## The memory score

A word's memory score (`chinese_daily/memory.py`) is consolidation × recall. Recall is 100% on the
day the word is passed, and halves over its half-life. Consolidation counts the days on which the
word's test was right, less what misses took away, and rises with them on a log-odds curve, so that
each right day closes less of the gap to 100%: one perfect day gives 75%, then 81%, 86%, 90%, 93%
…, and ten perfect days in a row give 99%. Scores are shown rounded down, so that none shows 100%. A
new word starts from the mean score of the day's tries, practice included: a perfect day gives 75%
and a half-life of 1.7 days (50% the next day), and each try below 100% lowers both.

On a later day the day's tries move the memory from where it stood that morning, as one grade in
which each try weighs a tenth of the one before, so that the first try decides at least nine tenths
of it. A grade of 50% leaves the memory as it was; 100% doubles the half-life and adds a day; and 0%
cuts the half-life to a quarter and takes a day off, or half the days if that is more. Between these
the change follows an exponential curve, so that every better grade moves the memory further: 90%
multiplies the half-life by 1.8 and 25% by 0.56. A rise counts in proportion to how far the word had
come towards its next test, so that a test before it is due raises it less. A word you keep getting
right is tested after 1, 1, 1, 3, 7, 14, 31, 64 … days.

Each word has three such scores, kept apart because writing is far harder than reading, and because
saying a tone is another skill than knowing which one it is. Reading is moved only by reading tests.
Writing is moved only by writing tests (of the word itself, or, for a word of one character, also of
longer words with it; see [writing](writing.md#stroke-feedback-and-scoring)), since a writing test
shows the tones that a reading test asks for. Speaking is moved only by speaking tests. Any one
below 80% makes the word due in that direction. Writing counts only while a pen display is connected,
and speaking only while a microphone is, and the speech model is on the machine. Scores made under
earlier rules were worked out again from the tries logged since 2026-11-23, with the reading tries
graded again from what was typed and the writing tries from the strokes logged.

## The score's range

A score is also shown as a range ("40–75%"), for how sure the app can be of it. The half-life is an
estimate: after one day of tests the true one may be up to 4 times shorter or longer, and the range
narrows with each day the word is tested (4 to the power 1/√n after n days). The low end is the score
with the shortest half-life, and the high end with the longest, so that on the day the word passes
its test both are the score itself (a miss leaves the range open until it passes again). With each
day after that the low end falls faster than the score (you may have forgotten the word) and the high
end more slowly (you may still know it). The chips on a word's page give the range (on a result
page as the try just made leaves it; until 4 December 2026 a result showed the range from before the
try, so 点 read right showed "reading 35–66%"), and the word list
draws it as a bar: filled to the low end, lighter to the high end, with a tick at the score. A word
still falls due by the score itself; the range only weighs the draw of the words not due that fill a
round. Checked against the tries logged from 2026-11-23 to 2026-11-29 (gaps of one or two days only),
reading tries were right about as often as the high end said, and writing tries as often as the
middle of the range.

## Reading a word again the day it is learned

A word learned today is read again that day after gaps that widen by the clock: 5 minutes, half an
hour, then three hours, each counted from the word's last reading try (`memory.FOLLOW_UPS`). The window gives these tests whenever it is next opened after a gap has run out, and a round still
going when one runs out ends with them. So they fit however many sittings the day has: one sitting
two hours after the lesson counts for the 5-minute gap, and the next gap is half an hour from then. A
right answer after the gap moves on to the next gap; a miss starts the gaps again once the word has
been got right; and an answer in between leaves the gap as it is. A word with a writing test waiting
is read again only after it.

These are practice tries, so on the day a word is learned they count in its starting score. A right
answer to one of them, or to a test that fills a gap, is enough, even after a miss that day; and a
word answered wrongly comes back after two other pages. While one is due, the tray icon shows its dot
and the number counts it; the reminders do not pop up for them, a finished day stays finished, and
what has not been read again when the study day ends is dropped, since the next day tests the word
anyway. The done page says how many words are still to be read again, and from when, and a passed
word's result gives the time to its next reading test.

## Filling a round

A round after the day's, with fewer words due than its size, fills up with words not due: up to 3
words well learned both ways, written from the pinyin or the meanings as in
[writing](writing.md#stroke-feedback-and-scoring), then words drawn at random. A word's chance of
being drawn, and of being read, written or said, grows with how far its score may fall short of 100%
(one minus the low end of its range), and is divided by one more than the number of times it was
tested that way today. Weak words, and words the app is unsure of, therefore come up more often; a
word tested again and again today makes way for the others; and every word comes up now and then. A
word of one character is written only in a round that writes no longer word with its character,
unless nothing else is left to test. A test of a word not due counts like any other, though a right
answer raises its score less, the further it is from due, and a miss counts in full.
