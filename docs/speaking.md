# Speaking, tones and sounds

Speaking tests, how the speech model judges them, and the tone and sound pages they bring up. The
models themselves are in [speech models](speech-models.md); how speaking tests fit a lesson is in
[lesson](lesson.md) and [memory](memory.md).

## Speaking tests

With a microphone connected and the speech model on the machine (the **Speech** test button switches
this off), words are also tested by saying them. The page shows the characters, and their pinyin too
while saying the word is new: until the word's speaking score has two right days behind it
(consolidation 80%) the test is of saying it, and from then on of reading it aloud from the
characters alone. The microphone listens from the moment the page appears, and a bar under the word
shows the sound level.

A page has up to four words, said one after another with a pause between. The word to say is in ink,
the ones still to come are grey, and a word heard gets a tick. An utterance ends after 0.6 seconds of
quiet (**Enter** ends it at once), and the last word heard checks the test. Enter with nothing said
marks the test unfinished, and a second Enter checks it with the unsaid words scoring 0.

A page that shows the characters alone also tests each other word you have begun, and can say, that
is written the same way (倒 is dǎo, to fall, and dào, to pour), as on a [reading page](reading.md#the-test-page),
since the characters don't say which is meant. While one of them is to be said, what you say is judged
as each of those not yet heard, and is taken as the one it fits best, so they may be said in any
order: say dào while the first 倒 is waiting, and the second 倒 gets the tick. Only that judgement is
written to `data/speech.jsonl`, and the recording is saved once (since 4 December, at their request).
On a repeat test of a word, one written the same way that has no speaking test of its own waiting is
not said again: it stands after the words to say, in grey, with its pinyin.

Other sound in the room is kept out in two ways (`chinese_daily/microphone.py`). The page listens to
the room for its first quarter of a second and then keeps track of how loud it is, following music or
a video up within a quarter of a second and down within two. Only sound three times as loud as the
room starts an utterance, so a voice has to stand out from what else is playing, and sound that goes
on for four seconds is taken for the room grown louder. What is cut out counts as a try at the word
only if the speech model finds about as much speech in it as the word has: at most 1 second and 0.6
seconds a syllable, and at most two syllables more than the word. A cough, a key or a sentence from a
video is dropped, and the word goes on waiting.

Any word can be said again wherever it shows. Before a page is checked, the tick under a word heard
(✓ Again) forgets that word, which is then the next one listened for, and **Backspace** (Again)
forgets the whole page. On the result page, each word's card has a Say again button: the test comes
back with that word alone, and what is heard takes the place of its result (if nothing is said, the
result stays). **Backspace** (Say again, or Say all again) brings the whole test back. A result said
again counts for nothing. On a page that explains a word's sounds or tones, **Backspace** (Say it)
listens for the word and shows what was heard there, as often as you like; those tries are not
recorded.

## Judging and scoring

What was said is judged by a speech model that labels every 10 ms of the recording with silence, a
pinyin initial, or a final with its tone (`chinese_daily/listen.py`, `phones.py`, `speaking.py`). The
word's sounds are found in the recording in order, and each syllable's initial, final and tone is
right or wrong. An initial or a final is right when the model finds it the likeliest sound over its
stretch, or the next likeliest with at least 2%, or gives it 10% or more; so x at 98% with sh at 1%
is heard as x. A tone is wrong when a small classifier, trained on recordings of native speakers
saying single words, gives the word's tone less than 10%. A tone that speech changes counts either
way (不 bú, 一 yí and yì, a third tone before a third).

A word heard rightly in every part scores from 75% to 100%, and 75% is the mark for right, as for
writing. Where it falls says how sure the model was: the mean of how likely it found each initial,
final and tone to be the word's own, a tone counting for more than a sound (0.5 against 0.3). Native
speakers' recordings score 98% at the median and 92% or more nine times in ten, so the score says how
much like theirs the word sounded to the model; it is not a teacher's mark, since the model is least
sure of what it hears worst (a third tone said alone), whoever says it. A word with a part wrong
scores as typed pinyin does, and never over 74%: each syllable loses 30% for a wrong initial, 30% for
a wrong final and 50% for a wrong tone (a tone counts only with the final right), and the try loses
85% times the share lost, so that one tone wrong in a word of one syllable scores 57%.

The result page shows what was heard, marked as typed pinyin is: each syllable in the colour of the
tone heard, with ≈ after one whose sound is right and tone wrong, and ✗ after one whose sound is
wrong. It also shows the part the model was least sure of,
if it gave it under 75% (Least sure: the tone of hǎo 21%), and each syllable's pitch as you said it,
in the colour of the tone heard, drawn between the bottom and the top of your voice over the grey
shape of the tone it should have had. **R** plays the word. Each word has its own My recording button, and a word of two
or more characters one for each character's part of the recording besides; **P** plays the recording
of the page's word, or of each word in turn.

The judge makes mistakes. Measured on 420 recordings of course words by twelve native speakers
(`tools/check_speaking.py`, `tools/train_tones.py`): nine recordings in ten pass as the word they
say; a sound is called wrong in 6% of the syllables and a tone in 5%; a tone other than the word's
passes in 7% of cases, and a recording passes as another word in 1 of 420. Tones are least sure in a
word of one syllable, where a third tone said alone either dips and rises like a second or stays low
and falls like a fourth: there a second tone passes for a third in two cases of five. The neutral
tone is judged loosely. So **A** on the result page accepts a word heard wrongly as said rightly
(each such word's card has its own button in a group), and the try then scores as a word heard
rightly does, by how sure the model was. Every utterance is kept for 30 days in `data/speech/`, and
what was heard of each in `data/speech.jsonl`, so that the judging can be checked and tuned against
your own voice.

## When a sound is heard as another

When a sound is heard as another, a page on the two follows the result: the word's sound and the
sound heard side by side, how each is made (where the tongue and lips are, with or without a puff of
air), the words you have learned that have each, and how the two differ. The notes are in
`content/sounds.toml`, written for this project: one for each of the five tones, 21 initials and 37
finals, and 68 for pairs often taken for one another (sh and x, zh and j, e and ou, the i of shi and
ü, an and ang). A page comes only for such a pair, so a word mistaken altogether brings none, and
once a day for each pair. A word accepted with **A** brings none.

## Tones the words change

The lesson also teaches the tones words change. When a try gets the tone wrong on a syllable that the
word says otherwise than its character alone, or in the neutral tone (是 in 还是, 不 in 不要, 们 in
我们), an explainer page follows the result. It says how the word says that syllable, gives the rule
behind it (the neutral tone, 不 before a fourth tone, the tones of 一, two third tones, or a character
with more than one reading) and lists the learned words the rule applies to.

## Hearing tones

The tones page asks questions on hearing tones, in runs of ten (**Practise**, below); until 4
December 2026 one also came after every sixth page of a round's word tests, where the day's round now
ends with the course's current lesson instead ([lesson](lesson.md#the-parts-of-a-lesson)). A number
key gives a tone, **Undo**, Backspace or Ctrl+Z takes the last one back, Ctrl+Shift+Z puts back the tone
last taken back, and Enter checks; the answers move no
memory scores.

A question on hearing tones plays a word you have not begun and that shares no character with a word
you have begun, since you remember a learned word's tones as soon as you recognise it
(`chinese_daily/hearing.py`). The word is said in one of several voices: four voices cloned from
Lingua Libre speakers by Qwen3-TTS (two high, two low), or a Lingua Libre speaker's own recording.
Its tone pair (the tones its two syllables write, 20 pairs) is drawn by that pair's share of wrong
answers over the last 14 days, so that the pairs you get wrong come more often. The result shows the
word, its pinyin and meaning, and **Another voice** plays it in its next voice. Under your tones it
draws the pitch of each syllable as measured in the clip played, and in the other voice once that is
played: a line in the colour of the syllable's tone, on five lines that run from 8 semitones below
the middle of the voice to 8 above it, the two syllables on one scale. A tone in a word is not said
as it is said alone, so the drawing shows what there was to hear. Measured on 3 December 2026 on the
641 clips of words in the first and fourth tones, a first tone after a fourth lay level about four
semitones below where the fourth began; you were then calling the lower of two syllables the fourth
tone, whatever it did within itself, and gave a first tone in second place rightly 9 times in 28.
The clips' pitch is listed in `data/audio/hearing/index.json` (`tools/make_hearing_clips.py`). Training on words of
two syllables from several speakers follows the research on teaching tones to learners
(high-variability training; disyllables helped more than single syllables in Li, Lee and Sereno's
study at Kansas).

The questions begin with a first stage of two tones at a time, since with five choices you could not
yet tell any tone from another (3 of 21 syllables right on 1 December). A question of the first stage
offers two tones, first or fourth say, and plays a word whose syllables are all in those two tones
and none in a tone speech changes (two third tones, 一, 不), so that the tone you hear is the one to
give. The six contrasts open one after another: first or fourth, second or fourth, first or third,
third or fourth, first or second, and last second or third, the pair learners confuse most (the order
is my judgement of difficulty, not a published one). A contrast is passed once 16 of its last 20
syllables were heard rightly, which guessing between two reaches about one time in 170, and passing
it opens the next. Questions come from the contrasts open, each by its share of wrong syllables, so
that the newest comes most. Once all six are passed, questions offer all five tones, as above.
Answers in the first stage count for the contrasts only, not for the pairs and tones, since choosing
between two is easier than choosing between five.

A question of the first stage plays only a clip whose fourth tones clearly fall: 2.5 semitones or
more, from the highest point of the first half of the syllable to the lowest of the second, as
measured in the clip (`hearing.falls`, since 4 December 2026). Some fourth tones barely fall in the
clip itself, and a question between two tones on such a clip asks for a difference that is not in
it. Of the 464 clips that fit first or fourth, 345 are left, of 126 of the 138 words.

## The tones page

**T** on the home or done page opens the tones page, one of the four pronunciation pages
([interface](interface.md#pronunciation)). Under Tone contrasts it shows the first stage:
each contrast with how many of its last 20 syllables were heard rightly, and a tick once passed, grey
until it opens; clicking one asks ten questions on its two tones. For each tone it shows how often a
syllable said in it was given its tone in these questions over the last 14 days, and what was given
instead; a row opens the tone's page. For each tone pair it draws the pitch as the two syllables are said together: a third tone stays low
before another tone and rises before a third, the first of two fourth tones falls halfway, a
neutral tone takes its height from the tone before it, and a first tone after a fourth is level at
the middle of the voice, where the clips say it (0.3 semitones above the middle, the median of 131
clips of the pair in 14 voices, against 2 to 3 above it for a first tone in the first syllable;
drawn at the top until 4 December 2026). Beside the drawing is how many questions on
the pair were answered rightly; clicking a pair plays a word of it and shows the word.
**Practise** (H) asks ten questions in a row chosen as a lesson's are (two tones at a time in the
first stage), and **Practise this pair** ten on the pair clicked, with all five tones; the answers
count as the lesson's do. The tone changes are listed too, each opening its rule's page. The pinyin
guide (F1) has a section on the tones in company.

## Tone mistakes

**M** on the home or done page opens the tone mistakes: each syllable whose sound was typed or said
rightly and whose tone was typed or said wrongly in the last seven study days, in reading tests, in
writing tests that asked for the pinyin and in speaking tests (as heard, unless the word was then
accepted as said rightly), the most often wrong first (`Store.tone_mistakes`). A row gives the word
with that syllable's character in its tone's colour, the syllable, each tone typed instead and how
often, how many of the word's tests got it wrong, and how many have got it right since the last
mistake; it opens the word's page. A syllable without a tone number beside others with one counts as
typed in the neutral tone, as in the tests, and a try with no tone numbers at all counts for nothing.

## The sounds list

**V** on the home or done page opens the sounds list: the five tones, the tones that words change
(the neutral tone, 不, 一, two third tones, characters with more than one reading), the 21 initials and
the 37 finals. Each tone, initial and final shows how often it was heard rightly of how often you
said it in speaking tests and practice over the last seven days, and what it was most often heard as
(sh: 12 of 15, x ×3). A row opens the sound's own page: how it is said, your record with it, six
words that have it (the ones you have learned first, then the first of the course), each with a
Listen button and a Say it button, and the sounds it is often taken for, with how they differ; those
open their own pages. A tone's page also draws its pitch and plays the pinyin guide's example of it.
**Backspace** (Say it) listens for the page's first word, a word's own button for that word. What was
heard shows on the page, with how this sound or tone fared in it (This sound: ✗ heard as x), and is
recorded as no try: these pages are for practising a sound by itself, as often as you like. The notes
are in `content/sounds.toml`, and the records are counted from `data/speech.jsonl` (`sounds.tally`).

## The course in tones and sounds

**C** on the home or done page, or the **Pronunciation** link there, opens the course
(`chinese_daily/course.py`), added on 2 December 2026 for learning to hear and say the tones one at
a time, and the sounds you have failed. Its current lesson also ends the day's first round
([lesson](lesson.md#the-parts-of-a-lesson)). It is a
list of lessons, each with its page, its questions on hearing and its words to say, and each with how
its hearing and its saying stand. Enter opens the first lesson not yet passed.

**Tones.** The tone lessons come one at a time, each opening once the one before is passed: the
first tone, the fourth, the second, the third and the neutral tone. Learners find the first tone
easiest to hear and the third hardest (a study of English speakers, Frontiers in Psychology 2024). A
lesson's page explains the tone (the first lesson also explains what a tone is, and plays mā, má, mǎ
and mà), says how to say it and what to listen for, and plays examples in several voices.

- **Hearing** (H) asks ten questions in a row. Each plays a syllable said alone, of a word you have
  not begun, and offers the tones learned so far and "Another tone" while any tones are left: the
  first lesson asks "first tone or another?", the second "first, fourth or another?", and the third
  tone's lesson offers all four. Half the syllables are in the lesson's own tone. A number key
  answers (**0** for Another tone). The result shows the syllable, with its pitch as measured in the
  clip under it, as in the questions on hearing, and after a wrong answer plays an example of the tone
  you chose. The neutral tone's lesson plays words of two syllables and asks
  whether the second is in the neutral tone or a full one. Hearing is passed at 16 of the last 20
  answers right.
- **Saying** (Backspace) has you say six words of two syllables in the lesson's tone: 冰箱 bīngxiāng
  for the first tone, and for the fourth, words in the fourth tone with the first or the fourth. Each
  word has a Listen button, and Backspace listens. A word counts as right if the judge finds each of
  its syllables in the lesson's tone at least 50% likely in that tone, whatever the sounds. The result
  shows that likelihood, what was heard, and your pitch over the tone's shape. Saying is passed at 5
  of the last 6 words right.

The questions use syllables said alone because the lessons take one tone at a time. The saying uses
words of two syllables because the judge is least sure of a syllable said alone. Measured on Lingua
Libre's native recordings, with each speaker judged by a classifier trained on the others, it found
a third tone at least 10% likely in two of five second tones said alone. In words of two syllables
it found each tone at least 50% likely in 89% to 96% of syllables, and another tone that likely in
at most 5%. For the neutral tone the figures are 77% and 3%.

**Sounds.** An initial or final becomes a lesson once you have said it at least twice in speaking
tests and practice and it was heard right less than three times in four. The lessons come worst
first, and a lesson stays once added. Its page says how the sound is made, which sounds were heard
in its place and how they differ, and plays examples. Its questions play a syllable said alone with
the sound or with one of those sounds (two at most), and offer them, with keys 1 to 3 in order. Its
words are course words with the sound, and one counts as right if the sound is heard right wherever
the word has it. The pass marks are those of the tones.

**Sounds not yet said.** This row has you say words with the initials and finals you have said fewer
than twice, words with at least two of them first, until each has been said twice. Any you then fail
becomes a lesson. Words to say, here and in the lessons, are chosen among the commonest: the words
you have begun, then the first of the course.

What you say in the course is recorded like what you say on the sounds pages (`data/speech.jsonl`),
so it counts in the sounds list's records, and each answer and word is kept in `course_tries` in
`data/progress.sqlite`. None of it changes a word's memory scores.

**The clips.** The syllables said alone are course words of one character with one reading, said by
the same four voices as the questions on hearing, together with Lingua Libre's own recordings of such
words (`tools/make_hearing_clips.py --single`). Because the judge is least sure of a syllable said
alone, a clip is kept only if two checks agree. First, the judge must find the syllable's own tone
at least 70% likely. Second, its pitch over the final must have the shape of its tone, measured
against the middle of that voice: level and high, rising, low, or falling. On Lingua Libre's native
syllables the two together kept 89%, 57%, 42% and 62% of the first to the fourth tones. They kept a
syllable as one of another tone in at most 4% of cases.

## Speaking in a lesson

A new word's speaking tests take turns with its reading and writing tests once it has been passed by
reading; otherwise pages of speaking tests take turns with the others in a lesson. The speech model
runs in a process of its own, started when a lesson with speaking tests opens and stopped after 15
minutes without use (1.7 GB on the graphics card while it runs, and 15 ms to judge a word; a tenth of
a second on a machine without one). If it fails, the lesson goes on without speaking tests.
