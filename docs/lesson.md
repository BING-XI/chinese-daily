# A day's lesson

What a lesson is made of, in the order its pages come, and how the study day is counted. Each kind
of test is described on a page of its own ([reading](reading.md), [writing](writing.md),
[speaking](speaking.md)), and the rules that decide when a word comes back are in
[memory](memory.md).

## The parts of a lesson

1. **Tests** of the words that are due: those whose reading, writing or speaking score is below
   80%, together with words not yet passed. A day's round tests at most **Words a day** of them (20
   to begin with; see Settings), the most forgotten first. Any word tested in a round that day and
   not yet passed comes before the rest, so a round left half done is taken up where it stopped. A
   comparison of similar words that is due counts as one of the words, by its own score. Due words
   for which there is no room wait for a later round. When the day's round is done, the day is done:
   the tray dot goes out, and the streak counts the day. **Keep going** (**K**) on the done page
   starts another round of as many words as you like, the words still due first and then words not
   yet due ([Filling a round](memory.md#filling-a-round)). Every try, in every round, counts the
   same.
2. **New words**, when you ask for them: **Learn 1 more word** on the done page adds the next, as
   often as you like. Settings can give each day's lesson a number of new words by itself (none by
   default; the very first lesson has one all the same). Words come in HSK 3.0 order: level 1 first,
   the most frequent first, and a single character before the words built from it. After a word of
   one character, the next new word combines characters you have all learned already (他们 once you
   have passed 他 and 们), drawn from up to one HSK level beyond the course where such a word exists,
   so that at least every other new word is a combined one. Each new word shows its pinyin, its
   meanings, its audio, and a panel with the etymology of each character (meaning part and sound
   part) and the word's slang and colloquial uses. A new word is tested straight away, and read
   again the same day after 5 minutes, half an hour and three hours
   ([Reading a word again the day it is learned](memory.md#reading-a-word-again-the-day-it-is-learned)).

   Where the word says a character otherwise than the reading the panel gives it, the panel
   explains why under that character (`chinese_daily/tones.py`). The note covers a syllable in the
   neutral tone (bu in 是不是, where 不 alone is bù), another reading of the character (cháng in
   长城, with what each reading means), and a tone change that speech makes and pinyin does not
   write: 不 is said bú before a fourth tone, 一 is said yí before a fourth tone and yì before the
   others, and a third tone before another third tone is said as a second. The readings and their
   meanings come from CC-CEDICT, except that a reading the course teaches as a word of its own takes
   the course's meaning.
3. **Similar words**: once two words whose meanings overlap have been learned (到, 来 and 去), a page
   on what each is for, then a comparison test (see [Similar words](reading.md#similar-words)).
4. **Two or three sentences** from Tatoeba, in which you already know every word. A course word
   in one has the course's pinyin. Any other word is split into course words and read as a whole
   word: as CC-CEDICT reads it, or else as pypinyin does, so that 还给 is huán gěi and not hái gěi
   (`build_sentences` in `tools/build_content.py`, which lists the words read otherwise).
5. **Poems** unlock when you know 75% of their characters; the rest are explained.

## The study day

The study day runs from 04:00 to 04:00. When a number of new words is set for each day, and more
than 50 words (or 10 days' worth of new words) need testing after a break, that day has no new word
of its own: a catch-up day.
