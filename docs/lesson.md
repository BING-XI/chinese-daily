# A day's lesson

What a lesson is made of, in the order of its pages, and how the study day is counted. Each kind
of test has a separate page ([reading](reading.md), [writing](writing.md),
[speaking](speaking.md)), and the rules for when a word comes back are in [memory](memory.md).

## The parts of a lesson

1. **Tests** of the words that are due: those whose reading, writing or speaking score is below
   80%, together with words not yet passed. A day's round tests at most **Words in a round** of
   them (10 to begin with, since 15 December 2026, at their request; 20 until then; see Settings),
   the most forgotten first. Any word tested in a round that day and not yet passed comes before the
   rest, so a round left half done resumes where it stopped. A comparison of similar words that is
   due counts as one of the words, by its own score. A word got wrong comes back in the round until
   it is passed for the day ([How a try is scored](reading.md#how-a-try-is-scored)).
   When the day's round is done, the tray dot goes out, and the day counts towards the streak. Three
   hours after it was finished, the round comes back with the due words for which it had no room,
   and the tray dot with it; a round that comes back counts only the words tested since it did, ends
   without the sentences, poem and course's lesson that end the first, and does not come back once
   no word due that day is left (since 15 December 2026, at their request; until then the day's
   round finished the day, and the words it had no room for waited for the next day). **Keep going**
   (**K**) on the done page starts another round of as many words as you like, the words still due
   first and then words not yet due ([Filling a round](memory.md#filling-a-round)). Every try, in
   every round, counts the same.
2. **New words**, when you ask for them: **Learn 1 more word** on the done page adds the next, as
   often as you like. Settings can add a number of new words to each day's lesson without your
   asking (none by default; the very first lesson has one all the same). Words come in HSK 3.0
   order: level 1 first, the most frequent first, and a single character before the words built from
   it. After a word of one character, the next new word combines only characters you have already
   learned (他们, once you have passed 他 and 们). Where such a word exists, it comes from up to one HSK
   level beyond the course, so that at least every other new word is a combined one. A word of two
   or more characters comes after its characters (since 11 December 2026, at their request, when 喜欢
   came without 欢): before its page come the pages of the words that are its characters as it reads
   them, from any level, unless begun (这些 brings 些, an HSK 4 word, first; 觉得 brings no 觉,
   which alone is jiào, to sleep). For a character the HSK list has as no word at all, the course has
   an entry of its own (1,449 characters, such as 喜 xǐ and 欢 huān of 喜欢): read as the first word in
   course order that has it reads it, or for a syllable said without its tone, with the same sound
   (the huan of 喜欢 is huān), with CC-CEDICT's meanings for that reading, and labelled "Character"
   where a word shows its HSK level. Such an entry comes only before a word built with it. A word
   with a character in no word you have begun also brings others (since 8 December): after its page,
   up to three other course words with that character, whose other characters are in words begun,
   from its HSK level or the next, in course order (这些 brings 一些, 那些 and 有些). All of these come
   on top of the day's new words, stay the next new words until begun (and then the word they came
   with, if its own page has not come), and count for no HSK level reached. A character still owed
   with a word already begun comes in the next round without being asked for (喜 and 欢, owed on 11
   December with 喜欢, which had come the day before without them). Before all
   these come the other words written as a word you have begun, at the HSK levels you have reached
   (地 dì once 地 de is begun, but 看 kān, an HSK 6 word, only when the course reaches it), so that a
   test of the characters alone has every word they may be on its page (since 4 December, at their
   request; see [Reading tests](reading.md#the-test-page)). Such a word does not wait to be asked
   for: it comes as a new word of itself just before the first reading test of the word it is
   written as. An entry the HSK list gives again for an earlier word, whose page already shows its
   meaning (好 the adverb, so; very), never comes (since 6 December). Each new word
   shows its pinyin, its meanings, its audio, and a panel with the etymology of each character
   (meaning part and sound part) and the word's slang and colloquial uses. The panel gives each
   reading of a character with its own meanings, the word's reading first: for a reading the
   course has as a word, the meanings the tests take (地: de, -ly; dì, earth, ground, field). Until 4
   December it showed Make Me a Hanzi's reading beside its definition, which can belong to another
   reading (de beside "earth, ground, soil" for 地). The lesson tests a new
   word straight away, and reads it again the same day after 5 minutes, half an hour and three hours
   ([Reading a word again the day it is learned](memory.md#reading-a-word-again-the-day-it-is-learned)).

   Where a character's reading in the word differs from the reading the panel gives, the panel
   explains why under that character (`chinese_daily/tones.py`). The note covers a syllable in the
   neutral tone (bu in 是不是, where 不 alone is bù) and another reading of the character (cháng in 长城,
   with what each reading means). It also covers a tone change present in speech but absent from
   pinyin. 不 is said bú before a fourth tone. 一 is said yí before a fourth tone and yì before the
   others. A third tone before another third tone is said as a second tone. The readings and their
   meanings come from CC-CEDICT, except that a reading the course teaches as a separate word takes
   the course's meaning.
3. **Similar words**: once you have learned two words whose meanings overlap (到, 来 and 去), a page
   on what each is for, then a comparison test (see [Similar words](reading.md#similar-words)); and
   in the same way, once your words have two characters that look alike (大 and 太), a page with the
   characters side by side, then a test of which one a word has, and the same for two characters
   you mixed up in a writing test, straight after its result
   (see [Look-alike characters](reading.md#look-alike-characters)), and for two characters read
   alike, as 到 and 道 are (see [Characters that sound alike](reading.md#characters-that-sound-alike)).
4. **Family tests**: a page that tests together the words you have begun that belong together
   (`chinese_daily/families.py`, since 3 December 2026): those with a character (什么, 怎么, 这么 and
   那么 have 么), those with a part of a character (怎, 作 and 昨 have 乍; 想, 您 and 忙 have 心, whose
   side form 忄 counts as it), and those of a kind (question words, pronouns, numbers, opposites:
   `content/families.toml`). A family is tested once two of its words are begun, again when a new
   word joins it, and again two weeks after its last test; at most three a day, the families a word
   begun today has joined first. A page tests up to six of its words, the new ones first and then
   the weakest, as reading tests titled with what they share ("Words with 么 me"). They are practice
   tries, and nothing comes back for a word got wrong on one: its result says "Not again in this
   round", unless a test of its own is still waiting in the round. Families with the same words as
   another are left out. Since 4 December 2026:
   - A family's page is never split. A new word's first test, or a test coming back, used to go in
     after one step whatever that step was, so after **Learn 1 more word** a family's first word came
     on a page of its own.
   - The word that is a part belongs to the part's family: 大 with 天 and 太.
   - Five parts make no family (`NO_FAMILY`). 厶, 丷, 冂 and 寸 mean nothing of their own in the
     characters they are in (厶 in 去, 能 and 么). 人, with its side form 亻, was in 20 of the first 122
     words, so it set no words apart.
   - No title of a kind is the meaning of one of its words: "Where: above, below, in front, behind"
     is now "Where things are", and six other titles changed likewise (`tests/test_families.py`
     checks this). Colours and Family keep the name of their kind, which 颜色 and 家人 also mean.

   Since 5 December 2026 the kinds take in the course's words to HSK 3: 40 kinds in place of 19,
   with question words such as 哪些 and 怎么办 added to theirs, and new kinds such as the body,
   weather, linking words and modal verbs. The test of titles now asks the meaning test itself,
   which takes "day" for 后天 (day after tomorrow), so "Numbers", "Days" and "Time words" became
   "Counting", "Past and future" and "Words for when". 哪, 好 and 看 no longer stand for 哪 na,
   好 hào and 看 kān as well.
5. **Two or three sentences** from Tatoeba, in which you already know every word. The home page
   counts only the sentences there are to read, so a first lesson, of one word, promises none.
   With Meaning on, a sentence asks for its English in one box (since 4 December 2026; until then
   it was only shown, and nothing recorded whether it was understood). Since 15 December 2026 a
   language model on a llama.cpp server, the one chosen in Settings, grades it, and the result
   shows its mark and its score as a percentage a few seconds after **Check** ([Sentence
   translations](reading.md#sentence-translations)). Until then a word check graded it, which
   counted the content words of the sentence's own English that the answer has. **A** accepts an
   answer not marked right, which changes its mark but not its percentage. Each word whose meaning
   a right answer has in it (`meaning.shows`),
   ticked in the list of words under the sentence, counts as a practice reading try of that word,
   right, so a word due is passed for the day by being read in a sentence. An answer not right
   counts against no word, since it does not say which word was not known. The answers are kept
   in `sentence_tries`, with their marks, scores and graders, and the credited tries in `attempts`
   with `via` "sentence:<id>".
6. **Poems** unlock when you know 75% of their characters; the rest are explained.
7. **The course's current lesson** ends the day's first round (since 4 December 2026), with Tones on
   and clips to ask about: the page of the first lesson of the [course](speaking.md#the-course-in-tones-and-sounds)
   not yet passed, where one run of its ten questions on hearing, or of its six words to say, is
   the day's practice of the tones. After the run Enter goes on; **Skip** passes the page by; and
   it does not come on a day the course was already practised. Until then a question on the tones
   of a word not begun came after every sixth page of word tests, while the course, which teaches
   one tone at a time, went unopened: 152 syllables were answered that way with 86 right, and the
   first of the six contrasts was never passed.

The done page gives the words due tomorrow with the size of a round under them ("116 words due
tomorrow, rounds of 10"), since a round tests that many and the rest wait. While words due that day
are left, it says **Done for now** in place of **Done for today**, with the number of them and when
the round comes back ("12 words still due today, next round at 15:27"); the tray's tooltip says
when too.

## The study day

The study day runs from 04:00 to 04:00. When you set a number of new words for each day, and a
break leaves more than 50 words (or 10 days' worth of new words) to test, that day is a catch-up
day. It has no new word unless you ask.
