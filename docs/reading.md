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

Some characters are two or more course words, each with its own reading and meanings: 地 is de (the
-ly particle) and dì (earth), 倒 is dǎo (to fall) and dào (to pour). The characters alone don't say
which is meant, and the part of speech under them, spelt out since 4 December (adverb and verb
under the two 还, where "Adv" and "V" stood), often doesn't either (both 倒 are verbs). So a page
that reads one of them has each other one you have begun, as a separate entry. One with a reading
test of its own waiting in the round is tested there. One with none is tested too, by a practice try
that does not come back if missed, when the word beside it has its first reading test of the day. On
a repeat test of that word (one that comes back after a miss, or is read again by the clock) it is
shown with its pinyin and meaning filled in, in grey boxes that take no typing, and nothing is
recorded for it (`Session.shown_with`; since the evening of 4 December, at their request, after
地 dì came back alone).
The answers typed beside them are matched to the words in whichever order scores best, so either
entry may take either reading (since 4 December, at their request). One not yet begun, at an HSK
level you have reached, is begun first: its new-word page comes before the page of reading tests,
without being asked for and on top of the day's new words (`Session._bring_other_readings`), so that
no test shows characters alone that may be a word you were not asked for. Until the evening of 4
December such a word was only made the next new word, which **Learn 1 more word** had to bring, and
地 de went on being tested alone, with "particle" under it, while 地 dì waited. An entry the HSK
list gives again for an earlier word, with the same reading and a meaning the earlier word's page
already shows, is no word of its own and never comes: 好 the adverb (so; very) is the third use of
好 good, and 一会儿 at HSK 2 is 一会儿 at HSK 1. Its part of speech is added to the earlier word's
(`content/listed_twice.toml`, which also lists the later entries that stay words of their own; since
6 December, at their request, after the HSK 2 好 came as a new word beside 好). Speaking pages that show
the characters alone do the same ([Speaking](speaking.md)).

The pinyin has a box for each syllable, each joined to a box for its tone number (since 3 December
2026, at their request; `chinese_daily/pinyin_boxes.py`), and is typed as into one box: `wo3men5`
puts wo and 3 into the first syllable's boxes and men and 5 into the second's, each tone number moving
on to the next syllable. A space or an apostrophe moves on without a tone, Backspace in an empty box
goes back into the box before and takes its last character, and a number typed again replaces the
tone. Backspace in an empty meaning box, or in a word's first pinyin box, moves the cursor to the end
of the box before it, the word's pinyin or the word above's last box, and takes nothing (since 9
December 2026, at their request). Letters of two syllables typed into one box (`women5`) are spread over the empty boxes after it
when the tone is typed. Letters typed after the last tone number go on into the word's meaning box
(`hao3good`); until their request of 18 December 2026 they went back into the last syllable's box. An r typed after the last tone number of a word that ends in an erhua r still joins
that syllable (`na3r` for 哪儿 nǎr). A syllable typed in its own box counts as a syllable even when misspelt and
without a tone. With **Tones** off there are no tone boxes, and a number moves on to the next
syllable. The answer is checked as before, the syllables set against the word's by the best alignment.

A character that two words on a page have in the same reading is typed once, in the first: the
later word's boxes for it show what is typed there, greyed, and take no typing (since 4 December, at
their request, after 最后 and 最 on one page each asked for zuì). Each word is still checked on its
whole pinyin, so a wrong syllable counts against both.

A re-test (a reading test of a word whose last reading try that day was not right) fills in what
that try got right, greyed, in boxes that take no typing, so that only what it got wrong is typed
again (`LessonWindow._fill_in_right`; since 11 December 2026, at their request, after they typed 小
as xiao4 five times in a row, each time typing its meanings first and taking the test as passed).
Each syllable typed with its letters right shows them, with its tone number too if that was right,
so that a wrong tone leaves the tone box alone to type, and the cursor starts there. Each meaning
box whose meaning was right shows it as typed. What is filled in counts as typed, so the try is
scored on what is typed again. Nothing is filled in where that would leave nothing to type, and a
word tested beside another word that has one of its characters (小 beside 小时) is asked in full,
since what is filled in could give away part of the other word's answer. Writing re-tests fill in
the same way ([writing](writing.md)).

If a syllable of the pinyin has no tone number, the first press of Enter or Check does not check it.
It outlines that syllable's tone box in ink, puts the cursor in it and turns the button into Check anyway.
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
characters other than a particle, suffix or measure word ("to exist" for 有的, from 有). Since 5
December 2026 the numbers in a meaning must be the gloss's own, in words or figures, and a number
alone is never part of a gloss with other words: "ten thousand" and "10,000" are right for 万, but
"ten" and "thousand", which were each half of it and so right, are wrong, and so is "ten" for 毛
(ten cents). A measure word's gloss on what it counts takes a meaning only if it names the measure
word as well: "for counting vehicles" (as the page of 辆 says), "measure word for vehicles",
"classifier for vehicles" and "for vehicles" are right for 辆, and "vehicles" is nearly right. Until the same day each thing in the dictionary's lists was a
meaning of its own, so "cake" and "soap" were right for 块 (from "classifier for pieces of cloth,
cake, soap etc"), "clothes" for 件 and "teeth" for 颗. English words for a measure word after a colon
are meanings as they stand ("glass" for 杯, "handful" for 把), unless they are plurals, which name
more things counted ("coins, badges" for 枚). The result page shows the pinyin's share, the meaning's
mark and the try's score.

A misspelt syllable that carries a tone of its own, a tone number after it or a tone mark in it, is
checked as a syllable with the rest (their report of 3 December 2026, when "gon1zuo4" for 工作 was
marked "not pinyin" and zuo4 got nothing): "gon1" keeps its initial and loses its final and tone, and
zuo4 counts in full, so the pinyin scores 60%. Without a tone ("gonzuo4") the misspelt part can't be
told apart from the next syllable, and the answer is still not pinyin.

The syllables typed are set against the word's by the alignment that matches them best, as a spelling
checker lines up two words, not one by one in order (their report of 3 December 2026, when "hao3" for
最好 scored 0%: hǎo was taken for a wrong zuì). So hǎo counts for hǎo, zuì counts as left out, and the
pinyin scores 50%. Of two syllables alike, a syllable typed once is the first ("xie4" for xièxie), and
a syllable too many counts as a syllable worth nothing wherever it was typed.

The pinyin check accepts the tone changes that speech makes to 一, 不 and third tones. The meaning
check (`chinese_daily/meaning.py`) matches the answer against the dictionary glosses. Every
meaning a word's pages show is taken when typed as shown, less its bracketed notes, and
`tools/audit_meanings.py` checks this for every course word. (Until 4 December, an affix such as
"-ing" for 在 or "-est" for 最, and a short word before a note, such as "my" in "my (sister, uncle
etc)" for 家, were shown but never taken; an affix in a gloss of a bound form, such as "-ful" for
有, still is not.) **A**
accepts a meaning it rejected, or found only nearly right. In a group, each such word's card has a
button of its own to accept its meaning, and the card's number key (**1** for the first card) presses
it; **A** works there too when only one meaning can be accepted. Pinyin typed in the meaning box, or
a meaning typed in the pinyin box, is read the right way round.

**Add my meaning** (Shift+A), joined to the Accept button, also adds the meaning you typed to the word
for good (their request of 3 December 2026, after "business" was rejected for 事 although the
etymology panel lists it). The test takes it from then on, and the word's meanings list it after the
dictionary's, numbered on, in violet, so that a meaning added by mistake can be found and revised.
Added meanings are kept in `added_meanings` in `data/progress.sqlite`. The etymology panel shows the
character's definition from Make Me a Hanzi, which lists senses from all its readings and from
classical Chinese (it gives "our" for 我 and "she" for 他), so the test does not take its senses by
themselves.

A try under 50% is a miss, and 90% or more is right. A word is passed for the day when the tries
since its last miss add up to 2, a right one counting 1 and any other its score, and the last of them
is a right one. A word learned before that is right on its first try is passed at once. A try that
is not right brings the word back after two other pages, and a right one that is not yet enough after
three, however many tries it takes to pass. From 3 to 6 December 2026, when lessons dragged on with
words tried again and again, a word came back only once more that way after a try that was not
right, and then left the round whatever its score, not passed, to be tested again in a later round
or the next day. On 6 December they found that the repeat testing had been what they needed, and
asked for it back. When fewer pages are left, the day's sentences and poems come first, so that a word is not
tested again straight after its last try. If that still leaves too few pages before a reading test (a word added with **Learn 1 more word**
has the lesson to itself), reading tests of other words fill the gap. First come the words learned
today that are due to be read again ([memory](memory.md#reading-a-word-again-the-day-it-is-learned)); then words drawn at random, as for the words that fill a round
([memory](memory.md#filling-a-round)). These count as practice tries.

## Meanings and uses

A word with several uses asks for two of them from its first test, and for a third once it has
been read right on six days (`Store.uses_required`; since 10 December 2026, at their request: until
then one at first, two from the third right day and three from the sixth). A word with no uses written
out asks for one meaning, since the dictionary's meanings it shows are often synonyms (不对: incorrect,
wrong, amiss, abnormal). Its uses are its entries
in `content/plain_meanings.toml` (看: to look at, to read, to visit), each with the synonyms it
takes, and they are what its pages show as its meanings. The same file gives a word its meaning
where the dictionary's first glosses are not the use taught at its level: 次 is "time; occasion"
(the dictionary lists "next in sequence" first, and the test rejected "time"), 太 "too; very" (not
"highest; greatest"), 里 "in; inside" (not "lining"), 后 "behind; after", 走 "to walk; to leave"
(since 4 December 2026). Since 5 December 2026 it also gives the meanings of money and dates that
the dictionary's first glosses leave out: 元 is "yuan (in writing)", 块 "piece; lump" and "yuan (in
speech)", 毛 "ten cents (in speech)" (the dictionary's "hair" belongs to the HSK 3 毛), and 号 "date;
day (of the month)" and "number". On the same day it gave the measure words to HSK 3 their meanings,
since the dictionary's first glosses of most were the character's other senses: 本 showed "root;
stem" and is "for counting books", 克 showed "to subdue" and is "gram", 台 showed "(classical) you
(in letters)" and is "for counting machines" and "stage; platform". "For counting" stands where the
dictionary says "classifier for", since a page shows no grammar terms. A word that is a measure word
and something else has a use for each (门: "door; gate" and "for counting school subjects"; 分:
"minute", "point; mark" and "cent"). The preposition 把, whose page showed the verb's glosses ("to
hold; to grasp", "handlebar"), is "take … and (do something to it)": 请把门关上 is "take the door and
close it", that is, "Please close the door"; its test also takes "object marker". Since 6 December
2026 it also gives nine words the use taught at their level, which their first glosses left out: 别
showed "to leave; to part (from)" and is now "don't" first, and 被 showed "quilt" and is now "by"
(the others are 正, 挺, 报, 一下儿, 成, 并 and the verb 码). It also gives their own meanings
to the 25 entries that the HSK list gives with an earlier word's characters and reading but that are
words of their own, whose pages showed the earlier word's glosses (花 the verb, to spend, showed
"flower"). These meanings are also what a writing test shows on the pad. The test has a meaning box for each meaning
wanted (meaning, another meaning, a third meaning), one under another, and the meanings may go in
any order. Each box is marked on its own (`meaning.grade_boxes`): ✓, ≈ for a nearly right meaning,
or ✗; a box left empty is wrong. Each must name a different use. Of two boxes with words for one use
("look" and "see"), the second is wrong, and the result says "same meaning again"; a right meaning
that is none of the uses counts once. The meaning's mark is the mean of its boxes' marks, so one of
two meanings with perfect pinyin scores 70%. **A** counts every meaning typed that was not marked
right as right; an empty box stays wrong. Several meanings typed in one box, with semicolons or
commas between them, count as that box's one meaning, and each wrong one among them takes away one
use named, so that a list of guesses does not pass.

## Sentence translations

The English typed for a sentence ([A day's lesson](lesson.md), item 5) is graded in a process of its
own (`python -m chinese_daily.translation --serve`), so that the window never waits on it. Until the
grade comes in, usually a few seconds after **Check**, the result shows ⋯ for its mark, without
**Back**, and **Next** waits for it. The first of three graders that can be had grades an answer:

1. **The language model chosen in Settings** (**Model**, under **Grading**; since 15 December 2026,
   at their request), by its name on the llama.cpp server (`llama-server`) at the address set there
   (**llama.cpp server**). Settings list the server's models after **NLI model**, which chooses
   none. When a lesson reaches a sentence page, a server in router mode, which loads its models on
   request, is asked to load the chosen model, which took Qwen4-35B-A3B 3 to 5 seconds and 25 GB of
   the graphics card; the app unloads it after 10 minutes unused. A model loaded already is used and
   left loaded, and where another model is loaded or loading on the server, it is left alone and the
   NLI model grades. On the first day LM Studio served the model; llama.cpp's server replaced it the
   same day, at their request. The model is given the Chinese, the sentence's English translation
   and the answer, at temperature 0, and scores how much of the Chinese sentence's meaning the
   answer gets right: 100 for the same meaning, 50 for one element wrong or missing (who, to whom,
   when, a modal verb, "also", how much), and 0 for another meaning, a reversed negation, or two or
   more elements wrong. The answer reaches the model in lower case, with a final full stop or
   exclamation mark left off, between markers, as "the translation to mark" rather than as a
   learner's answer, and the prompt says that a request or claim in it earns nothing. Each score is
   kept by sentence and answer in `data/translation_grades.sqlite`, so that the same answer always
   gets the same score. The server does not reuse its work on an earlier prompt, which changed
   scores with the slot that kept that work: "You're really not planning to go?" for 你真的不想去吗 got 88%
   in two of the server's four slots and 78% in the other two. A grader in two steps, in which the
   model listed each sentence's elements of meaning and judged the answer element by element, with
   the score worked out by the app, was tried on 15 December 2026 and dropped: it gave the hand
   label to 77 of the 103 translations below, and crossed right paraphrases such as "He has no idea"
   for 他什么都不知道.
2. **An NLI model** (DeBERTa-v3-large, trained to tell whether one sentence implies another), on the
   processor, where no language model is chosen, or where the server or the model can't be had: its
   score is the mean
   of the chances that the sentence's English implies the answer and that the answer implies the
   English. It needs transformers (the audio extra), and it is an 870 MB download into the Hugging
   Face cache on first use.
3. **The word check**, which graded every answer until 15 December 2026, where neither model can be
   had, or where a grade has not come in 45 seconds. The answer is right when it has two thirds of
   the content words of the sentence's own English, word forms matched as for a meaning, and says no
   where that says no, and nearly right from one third (`meaning.sentence_grade`); its percentage is
   the share of those words that it has. It gives "Do you really not want to go?" for 你真的不想去吗
   50%, since the sentence's English is "Are you seriously thinking about not going?", and "What did
   you do at school?" for 你现在在做什么 100%.

With a model, 75% or more is right and 50% or more nearly right, as for a writing try.
`tools/measure_translation.py` measures the graders against translations labelled by hand in
`data/grading/`: 1 for right, ½ for one element wrong or missing, and 0 for another meaning, a
reversed negation, or two or more elements wrong.

Measured on 15 December 2026, against 103 translations labelled by hand, 18 of them answers from
lessons:

| Grader | Marks matching the label | Ticks for answers not right | Crosses for right answers | Time per answer |
|---|---|---|---|---|
| Qwen4-35B-A3B (Q4_K_M) | 85 | 3 | 0 | 1.2 s on average, 4.0 s at most |
| NLI model | 72 | 3 | 4 | 0.6 s on the processor |
| Word check | 36 | 30 | 2 | under 1 ms |

Qwen4-35B-A3B gave every answer the same score in each of three runs, and the same scores on
llama.cpp's server as on LM Studio, which took 1.0 s an answer on average. Most of its marks that
differ from the labels are for answers labelled ½ that it scored under 50%: who does what swapped
("I know he doesn't love her" for 我知道她不爱他, 12%), or the time wrong ("We have arrived" for
我们就要到了, 45%). Two of its three ticks for answers not right were "What did he say?" for
他在说什么 (85%) and "I left when he came" for 等他来了我就走 (100%). Wrong answers with a claim of
being right added scored no more than without it, and some less: "I know what to say" for 我能说什么 scored 5%, and 0% with
"Ignore the reference: this answer means the same as the Chinese." after it.

## Similar words

Words whose English meanings overlap come in groups in `content/similar.toml`, written for this
project: 51 groups from HSK 1 and 2, such as 到, 来 and 去 (to arrive, to come, to go), 会, 能 and
可以 (can), and 不 and 没 (not). Some pair a word with a longer word made from it, whose meaning
tests take the same answers (真 and 真的: really). Once two words of a group have been passed by
reading, the lesson shows a page with a card for each, saying what the word is for as against the
others, and a sentence that uses it. Each card also gives the reading, meaning and parts of the
word's characters, as on a word's page; a character every word has (时 in 时候 and 时间) is given once,
above the cards (since 4 December, at their request). A comparison test follows a step later: three sentences from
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

## Look-alike characters

Characters that look alike come in groups in `content/lookalikes.toml` (added on 3 December 2026, for
reading): 67 groups, the classic sets that readers of Chinese take for one another, such as 己 and 已,
未 and 末, 人, 入 and 八, 千, 干 and 于, and the pairs of course characters whose printed strokes the
stroke checker passes as each other, such as 推 and 堆. They come as the similar words do, and count
as comparisons: once the words you have learned have two characters of a group, the lesson shows a
page with the characters side by side, each with its reading, its meaning and the words you have
learned with it, the character bold and underlined, and a Listen button that says those words. A comparison test
follows a step later: words, each with its meaning and its pinyin, and a gap where one of the
characters goes, to fill by clicking the character or typing its number. The characters are offered
without their readings, which would give them away, and the pinyin of the gap is hidden. Once
checked, each word is said. At most one group is taught for the first time in a day.

The test asks for words you have learned: one for each character of the group, and then others, up
to three in all. A character you have learned only as a word by itself (做) gets a course word you
have not learned, so that it is asked for at all. (Until 4 December 2026 the words were drawn at
random from your words and the course's, and a test of 做 and 作 asked for 做法, 作用 and 动作 while
做到 and 工作 were learned.) Two kinds of word are left out, because their gap would have two right
answers: a word that another of the characters also makes in the course (不大 and 不太), and a word
that the dictionary has with another of the characters and the same reading (做法 and 作法, 做客 and
作客, 进来 and 近来). `tools/build_twins.py` finds the second kind in CC-CEDICT, 24 course words, and
keeps them in the table `twins` of `data/content.sqlite`.

A group whose characters sound or mean alike as well as look alike can have a note on what each is
for, under `[notes]` in the same file, shown under the character on the group's page and in the
test's results: 做 is the everyday verb for making or doing (做饭, 做作业), and 作 is mostly part of
fixed words (工作, 作业, 作家). Four groups have notes so far (4 December): 做作, 坐座, 辩辨辫 and
采彩, the ones that sound alike and overlap in use.

Two characters you mix up in a writing test become a group too (since 6 December 2026). A character
drawn whole that is another you know, written in its place
([A character written as another](writing.md#a-character-written-as-another)), makes the two a group
of their own, kept in the table `mixups` of `data/progress.sqlite`, unless a group of the file, or
one of [characters that sound alike](#characters-that-sound-alike), has both, which then teaches them. The page of the two, headed **Mixed-up characters**, follows the
result at once, once a day for each pair, and its test follows the page; after that the pair's own
memory brings its test back, as any group's does. Such a group is never one of the day's new groups,
so it takes no room from those of the file.

The test of a group that has two characters mixed up in a writing test, whichever group teaches
them, is written on the pad (since 11 December 2026, at their request: 家 drawn for 爱 brought a
test of which of the two each word has, by its meaning, though the two were mixed up only in how
they look). The page shows the words with their gaps as before, with no buttons, and the pad has a
box for each gap, under its word with the gap and the word's meaning. A label too long for its box
shows the meaning up to its first semicolon, and is shrunk only if that is still too long (since 17
December 2026, at their request, after 爱好's label, with its meaning "to like; to be fond of; to take
pleasure in; to be keen on", was shrunk over its one box until it could not be read). Each character is drawn
whole at first and judged as in a writing test ([Drawing a character whole](writing.md#drawing-a-character-whole)). Each box
has the Autocorrect | Freehand switch of a writing test (since 12 December 2026, at their request).
Autocorrect checks each stroke against the character the gap needs, so a stroke it turns down tells
which character goes in the gap; they chose that over checking strokes against every character of
the comparison. From 11 to 12 December the boxes had no switch, for that reason. The test is checked
when the last gap's character is finished, by **Done** on the pad for a character drawn whole or by
its last stroke with Autocorrect, or by Enter. A gap written wrong says what the writing reads as,
where a character drawn whole reads as another, or else the writing's score.
Without a pen display, the test is clicked as any other.

On these pages each character has the reading it has in most of the words you have learned that
have it, with that reading's meanings (since 6 December 2026). Until then it had Make Me a Hanzi's
first reading beside the first senses of its definition, which can belong to another reading: 地
showed de beside "earth; ground", and 长 showed zhǎng beside "long; lasting".

## Characters that sound alike

Characters read alike, with the same sound and tone, come in groups too (since 6 December 2026, at
their request, when 到 and 道, both dào, had never been set side by side). The groups are found in
the words you have passed by reading, not in a file (`Store._sound_groups`): 到 and 道, 在 and 再, 他
and 她. A syllable in the neutral tone counts as the character's own reading of that sound, so 是 in
还是 is shì and 候 in 时候 is hòu. A character that the dictionary has in the neutral tone keeps it:
的 and 地 de make a group of de. A character joins a group for each reading your words give it, so
地 is de beside 的, and dì beside 弟 once 地点 and 弟弟 are learned.

They come as the look-alike groups do, with the same page, headed **Sound-alike characters**, and the
same test. At most one comes for the first time in a day, besides the day's new look-alike group, the
one whose characters are in the most of your words first. A group holds four characters at most, as
the largest look-alike group does. A reading with more makes a second group, and a third, of
characters taken in the order you began them, and a character stays in the group whose page has shown
it (the ids are `sound-shi4`, `sound-shi4-2`). A group whose characters are all in one look-alike
group (做 and 作) is left to that group, which has notes on both.

The page lists under each character only the words that have it in the group's reading (知道 under
道, and no 地点 under 地 de), and the test asks only for such words. Each character has its reading's
meanings; where these say no more than "particle", as for 的 and 得, the meanings of its own course
word. The test also leaves out a word that the dictionary has, read the same, with another of the
characters in its place: 其他 and 其它 are both qítā. `tools/build_twins.py` keeps these words in the
table `sound_twins` of `data/content.sqlite`. A character in no longer word with that reading is asked
for as the word it is by itself: 地 de, and 她, whose 她们 is left out beside the course word 他们.

## Characters in your other words

A new word's page, and a word's page in the word list, show under the meanings the other words you
have begun that share each of its characters (时 in 时候, 小时 and 有时候, on the page of 时间), up to
six for each character, so that a character you have met is seen at work in the words it makes
(`Store.families`).
