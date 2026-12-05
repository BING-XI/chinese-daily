# The house style

How prose written for this project should sound, and a prompt that gets a model to write it. The app's
explanations are meant to read like an early-twentieth-century textbook: clear, compressed, faintly
formal, with the occasional dry aside. Not Victorian pastiche, and not modern product copy.

## The prompt

> Write in the register of an early-twentieth-century British schoolmaster's essay — *The King's
> English*, Fowler, Belloc — not Victorian pastiche.
>
> - 12 to 30 words a sentence, and none over 35. One main idea to a sentence.
> - At most one periodic sentence a paragraph; otherwise subject, verb, object.
> - A semicolon for balanced contrast, a colon for apposition. No em dashes. Parentheses only for a
>   fact.
> - At most one archaic turn a paragraph: *lest, albeit, for all that, hitherto, whereby, as though, of
>   a piece*. No *thee*, *thou*, *methinks*.
> - Prefer the short Saxon verb; where a Latin word is shorter or more exact, use it.
> - Dry humour by understatement only. No exclamation, no rhetorical questions.
> - Ban: "not just X but Y", "it's about", triads, "here's the thing", and summary sentences at the
>   end.
> - Preserve every fact. Add none.
>
> Then cut a quarter without losing a fact, and read the result aloud.

## The method

A second pass is not the remedy by itself. If it applies the same checklist, it will miss what the
checklist missed.

1. **Facts first.** Have the model set out what the passage has to say in plain English.
2. **Cut, then formalise.** *"Cut 25%. Turn two loose clauses into one periodic sentence. Replace two
   vague verbs with concrete ones. Add one dry aside. Change no fact."*
3. **Take the archaism back.** A first pass overdoes it. *"Remove half the antiquated words; keep the
   cadence."*
4. **Revise the brief before revising the prose.** Write down what the draft is doing wrong in terms of
   shapes, not words: who acts, what is concrete, which nouns are doing a clause's work. The
   banned-phrase list is a proxy; a sentence can satisfy it and still be bad. Change the questions
   before you change the sentences.
5. **Read it aloud.** A sentence that stumbles when spoken is wrong, whatever it looks like on the
   page.

Models imitate cadence better than they follow adjectives. Give two or three paragraphs of the target
prose and say *"match the syntax and rhythm of these, not their subject"*. Give one sentence of the
kind you hate and say *"never this shape"*.

## Before and after

| The old shape | The house style | What changed |
|---|---|---|
| "A KDE tray app that teaches you to read, write and say Chinese (simplified characters) a few minutes a day: a lesson built from the words that are due, with reading, writing and speaking tests, and memory scores that space each word out." | "A KDE tray app that teaches you to read, write and say Chinese (simplified characters) a few minutes a day. Each day it makes a lesson from the words that are due, tests them by reading, writing and speaking, and keeps a memory score for each, so that the words come back at the right time." | A colon-stacked sentence split in two; the list becomes a sentence of its own. |
| "The sounds of Chinese, which the characters disguise rather than declare, are expressed in pinyin by the letters of the Latin alphabet: a system which the government of the People's Republic adopted in the year 1958." | "Chinese is written in characters, and a character says nothing about how the word is pronounced. Pinyin supplies what the characters leave out." | No personification ("disguise", "declare", "Latin shadow"); ordinary word order; one idea to a sentence. |
| "It means to arrive or to reach: to get to a place, a time or a point. It doesn't say which way someone is moving, only that they get there." | "To arrive, or to reach: you get to a place, a time or a point. It says nothing of the way you came, only that you got there." | The bare infinitive instead of "It means"; "someone is moving" becomes "you came". |
| "Low. The voice goes down to the bottom of its range and stays there, often with a creak." | "Low. Go down to the bottom of your voice and stay there, often with a creak in it." | An instruction to the learner rather than a description of a hypothetical voice. |
| "…so that two falling tones don't come together. Pinyin usually still writes bù, and the tests take either." | "…lest two falling tones collide. Pinyin usually keeps bù, and the tests accept either." | One archaic word doing the work of a whole purpose clause. |
| "the 129 course characters Make Me a Hanzi leaves a part of unnamed" | "the 129 characters in which Make Me a Hanzi leaves a part unnamed" | A garden-path relative clause made plain. |
| "I would make it the amplifier rather than the source." | "I would call it an amplifier rather than the source." | "Make" is causative; the sentence classifies, so use "call". "The amplifier" overspecifies; there's no reason to implicitly rule out the existence of other exacerbating factors, so it should use "an" instead of "the". |
| *"Make" is causative; the sentence classifies, which takes "call". "The amplifier" claims a unique role; "an amplifier" is a category.* | *"Make" is causative; the sentence classifies, so use "call". "The amplifier" overspecifies; there's no reason to implicitly rule out the existence of other exacerbating factors, so it should use "an" instead of "the".* | The guide's own explanation, held to its own rule: an instruction ("use call", "use an") in place of a label ("a category", "a unique role"). |

## A worked example: the first-tone page

The course's first-tone page was rewritten whole, not line by line. Before:

> WHAT A TONE IS
>
> Every syllable of Mandarin is said with a tone: a movement of the pitch of the voice, as a note in a song is high or low. The same sounds in another tone make another word: mā 妈 is ‘mother’, má 麻 ‘hemp’, mǎ 马 ‘horse’ and mà 骂 ‘to scold’. English uses pitch too, to ask a question or to sound surprised, but there it never changes which word was said. In Mandarin it does.
>
> There are four tones and a neutral one. The first is high and level, the second rises, the third is low, and the fourth falls. The neutral tone is short and light, and comes only after another syllable. A tone is pitch, not loudness or length. If you can’t hear it, hum the syllable back: a hum keeps the pitch and leaves out the sounds.
>
> The course takes one tone at a time. Each lesson plays syllables in its tone among syllables in others until you can pick it out, and then has you say words in it.
>
> HOW IT IS SAID
>
> High and level. Start near the top of your voice and stay there to the end, as a singer holds a note.
>
> WHAT TO LISTEN FOR
>
> Listen for a note that stays where it is: no rise and no fall from the start of the vowel to its end. It sits high, so it sounds held, like a singer’s note.

After:

> THE FIVE TONES
>
> Mandarin syllables are said with tones which are just as important as the vowels and consonants themselves. Tones change meaning: mā 妈 is ‘mother’, má 麻 ‘hemp’, mǎ 马 ‘horse’ and mà 骂 ‘to scold’.
>
> Tone 1 is high and level.  
> Tone 2 rises  
> Tone 3 is low with a nadir  
> Tone 4 falls.  
> Tone 5, the neutral tone, is short and light, and comes only after other syllables.
>
> Tones are only pitch, not loudness or length.
>
> THE FIRST TONE
>
> High, level and even. The first of two First Tone syllables is often a little lower and shorter.

The rewrite works by seven changes:

1. **Analogy replaced by statement.** The old page explained pitch through music ("as a note in a song", "as a singer holds a note", "like a singer’s note"). The rewrite states the tones and drops the frame.
2. **Prose replaced by enumeration.** The four tones were a sentence; they are now one line each, numbered, matching the app's tone labels.
3. **Minimal pairs promoted.** mā/má/mǎ/mà sat inside a clause about "another word". They now follow "Tones change meaning:", so the evidence comes first.
4. **Framing cut.** The English-intonation comparison, the humming tip and the paragraph describing the course's method are gone. The page is about the tones, not about how to study them.
5. **Headings renamed from questions to objects.** "What a tone is" became "The five tones"; "How it is said" and "What to listen for" collapsed into "The first tone".
6. **Two sections merged.** The description and the listening cue for the first tone circled the same singer image; they are now one paragraph.
7. **Register tightened.** Fewer hedges, shorter sentences, declarations instead of explanations: "Tone 1 is high and level", not "The first is high and level".

## What to avoid

- **The quantifier habit.** *None, every, all, each, nobody* used for an air of precision: "so none
  shows 100%", "every attempt counts". Say the thing plainly, or give the number.
- **"It means…" at the head of every definition.** One group of words should not read as a template.
  Begin with the infinitive, the noun, or the contrast.
- **"Not just X, but Y"** and its cousin "It isn't X, it's Y".
- **Rhetorical questions**, except where a question is what is being taught.
- **Em-dash asides, and semicolon chains** longer than two clauses.
- **Summary sentences** that restate the paragraph: "That is the whole trick."
- **Marketing words**: *unlock, journey, seamless, powerful, delightful, mastery*.
- **Mock-antique English**: *thee, thou, methinks, 'tis*, "the student is here engaged".
- **Empty hedging**: *may, often, usually, in many cases* where nothing is uncertain.

Do not over-regulate. A list of forbidden words breeds other tics; prefer the positive constraints
above, and judge by ear.

## Where it applies

- **Prose**: module docstrings, the pages under `docs/`, the explanations in `content/*.toml`, and any
  text the app shows to a learner.
- **Not data**: the gloss lists in `plain_meanings.toml` and `slang.toml`, the English of example
  sentences (ordinary speech, not exposition), file paths, commands, and code.
- **Always**: preserve every fact, number, path, rule and licence statement. A rewrite that changes
  what the app does is a bug, not a style.

## Quotation marks

Curly, in the British way: ‘…’ for a quotation, “…” for one inside it, and ’ for an apostrophe
(it’s, o’clock). The explanations in `content/*.toml` had straight ones until 5 December 2026, beside
the curly ones of the app's own pages; `tests/test_pages.py` checks them now. The English of example
sentences, being data, is left as it comes.

## The last check

1. Is any sentence over 35 words?
2. Could any sentence appear in a product announcement?
3. Is an archaic word there for ornament rather than for sense?
4. Do definitions in a list open the same way?
5. Read aloud: does it stumble?
