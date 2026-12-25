# Learner copy style guide

This guide sets the writing rules for learner-facing prose in Chinese Daily: explanations shown inside the app (`content/*.toml` notes and learner guides such as `chinese_daily/guide.py` and `chinese_daily/pinyin_help.py`). Engineering documentation (`docs/*.md`), `README.md`, and code docstrings use standard plain technical English instead.

## Core principles

Use British/Australian English spelling (`colour`, `favour`, `practise` as a verb, `practice` as a noun, `realise`, `recognise`). Write from the learner's mental model in direct, ordinary English rather than textbook stiffness, literary archaisms, or marketing copy.

1. **Complete sentences in normal order.** Keep subject, verb, and object in their natural order. Do not drop subjects or verbs into telegraphic fragments, and do not use colons or semicolons where a plain connective (`because`, `so`, `but`) belongs. Keep sentences short and clear, with one main idea per sentence.
2. **Concrete, specific wording.** Choose the literal verb for what happens rather than vague stand-ins (`work`, `handle`, `drive`). Use the present simple when explaining how Mandarin or the app behaves. Address the learner directly (`you`) where giving instructions.
3. **Explicit links between facts.** Connect causes, reasons, and contrasts with `because`, `so`, `but`, or `which means` instead of placing unrelated sentences side by side.
4. **No redundant qualifiers or padding.** Drop qualifiers that only rule out absurd readings. Skip throat-clearing lead-ins (`Here is a breakdown of…`), closing wrap-ups (`In summary`), contrastive clichés (`It isn't X; it's Y`), rhetorical questions, and marketing words (`unlock`, `journey`, `seamless`, `mastery`).
5. **Clear headings and action labels.** Use noun phrases for section headings, tabs, and reference labels (`The five tones`, `Pronunciation`, `Memory scores`) instead of questions or gerunds (`What a tone is`, `Running out`). Use short imperative verbs for action buttons (`Start`, `Save`, `Listen`).
6. **Natural variation in definitions.** Do not open every word note in a comparison group with `"It means…"`. Start with an infinitive, a concrete use, or the direct contrast with the other words in the group.

## Before and after

| Before | After | Why |
|---|---|---|
| "The sounds of Chinese, which the characters disguise rather than declare, are expressed in pinyin by the letters of the Latin alphabet." | "Chinese is written in characters, which do not spell out their pronunciation directly. Pinyin writes those sounds in Latin letters." | Removes personification and tangled clauses in favour of plain subject-verb-object sentences. |
| "It means to arrive or to reach: to get to a place, a time or a point. It doesn't say which way someone is moving, only that they get there." | "To arrive or reach a place, time, or point. It says nothing about which direction you came from, only that you got there." | Drops the repetitive "It means" lead-in and speaks directly to the learner. |
| "Low. The voice goes down to the bottom of its range and stays there, often with a creak." | "Low. Drop to the bottom of your voice and stay there, often with a creak." | Gives a direct physical instruction rather than describing an abstract voice. |
| "…lest two falling tones collide. Pinyin usually keeps bù, and the tests accept either." | "…so two falling tones do not run together. Pinyin usually keeps bù, and the tests accept either." | Replaces archaic phrasing ("lest") with ordinary English. |
| "the 129 course characters Make Me a Hanzi leaves a part of unnamed" | "the 129 characters in which Make Me a Hanzi leaves a part unnamed" | Untangles a garden-path clause. |

## Worked example: first-tone explainer

Before:

> WHAT A TONE IS
>
> Every syllable of Mandarin is said with a tone: a movement of the pitch of the voice, as a note in a song is high or low. The same sounds in another tone make another word: mā 妈 is ‘mother’, má 麻 ‘hemp’, mǎ 马 ‘horse’ and mà 骂 ‘to scold’. English uses pitch too, to ask a question or to sound surprised, but there it never changes which word was said. In Mandarin it does.
>
> There are four tones and a neutral one. The first is high and level, the second rises, the third is low, and the fourth falls. The neutral tone is short and light, and comes only after another syllable. A tone is pitch, not loudness or length. If you can’t hear it, hum the syllable back: a hum keeps the pitch and leaves out the sounds.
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
> Mandarin syllables are said with tones, which are just as important as the vowels and consonants themselves. Tones change meaning: mā 妈 is ‘mother’, má 麻 ‘hemp’, mǎ 马 ‘horse’, and mà 骂 ‘to scold’.
>
> Tone 1 is high and level.  
> Tone 2 rises.  
> Tone 3 is low with a dip.  
> Tone 4 falls.  
> Tone 5, the neutral tone, is short and light, and comes only after other syllables.
>
> Tones are pitch, not loudness or length.
>
> THE FIRST TONE
>
> High, level, and even. The first of two first-tone syllables is often a little lower and shorter.

What improved:

- **Direct statements instead of extended analogies.** The singing metaphor added words without clarifying pitch.
- **Scannable lines for parallel facts.** Giving each tone its own line matches the numbered tone labels in the app.
- **Concrete minimal pairs up front.** Putting `mā`/`má`/`mǎ`/`mà` immediately after "Tones change meaning" demonstrates the point directly.
- **Object headings instead of question headings.** "What a tone is", "How it is said", and "What to listen for" became "The five tones" and "The first tone", merging duplicate advice into one tight paragraph.

## Scope and quotation marks

- **Learner prose in `content/*.toml`:** Explanations in `course.toml`, `similar.toml` (`shared` and word usage notes), `sounds.toml` (`made` and `differ`), and `parts.toml` (`origin`) follow this guide and use British curly quotation marks: `‘…’` for quotations, `“…”` for nested quotations, and `’` for apostrophes (`it’s`, `o’clock`). `tests/test_pages.py` enforces curly quotes in these files.
- **In-app learner guides:** `chinese_daily/guide.py` and `chinese_daily/pinyin_help.py` follow the same plain-English principles (standard straight quotes are fine in Python source).
- **Not subject to this guide:** Dictionary glosses in `plain_meanings.toml` and `slang.toml`, Tatoeba example sentences (which reflect ordinary speech), engineering docs in `docs/*.md`, `README.md`, code, and module docstrings.
- **Accuracy first:** Always preserve every rule, figure, reading, and distinction. Editing style must never alter what a note teaches.

## Final check

Read the finished passage aloud. If a sentence stumbles, carries extra framing, or repeats the same opening as the line before it, tighten it until it sounds like clear spoken explanation.
