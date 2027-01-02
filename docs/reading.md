# Reading tests and meaning

This document covers reading test pages, pinyin and meaning checking, scoring, curated word uses, sentence translation grading, and comparison pages for similar, look-alike, and sound-alike words. Overall lesson order is in [A day's lesson](lesson.md), and multi-day scheduling is in [Memory, scores and scheduling](memory.md).

## Test page

A reading test displays Chinese characters and asks for pinyin with tone numbers (`ni3hao3`) and an English meaning. Once a word is well learned in reading (consolidation at least 87%, with at least 15 learned words and no homophone conflict), roughly 20% of its reading tests switch to an **audio-only** comprehension prompt that plays the word and hides the characters behind a **Show characters** toggle. Tests appear in groups of 1 to $\lfloor\sqrt{n}\rfloor$ words at random, where $n$ is the number of words learned so far. Each word has its own pinyin boxes and one or more meaning boxes (see [Meanings and uses](#meanings-and-uses)). Pressing **Enter** advances to the next empty box and checks the page once every box after the cursor is filled.

### Words sharing the same characters

Some characters represent more than one course word with different readings and meanings, such as 地 (`de`, adverb marker; `dì`, earth) and 倒 (`dǎo`, to fall; `dào`, to pour). Because characters alone do not show which reading is meant, and spelt-out parts of speech (`verb`, `adverb`) often overlap too, a reading test for one of these words includes every other begun homograph as a separate entry on the same page:

- If another homograph already has a reading test waiting in the round, it is pulled onto the page.
- If it has none waiting, it is tested as a one-off practice try (which does not return if missed) on the main word's first reading test of the day.
- On a repeat test of the main word (after a miss or during a same-day follow-up), the other homograph is displayed beside it in read-only grey boxes with its pinyin and meaning already filled in, and nothing is recorded for it (`Session.shown_with`).
- Typed answers across homograph entries are matched to the words in whichever permutation yields the highest combined score, so you can answer them in any order.
- Any unbegun homograph at an HSK level you have reached is introduced automatically before the first reading test (`Session._bring_other_readings`).

Where the HSK list repeats an earlier word with the same characters and reading, `content/listed_twice.toml` folds every later duplicate (**84** entries) into its canonical earlier word (combining parts of speech, such as the verb `花` into `花` and the measure word `下` into `下`), so every active HSK entry has a unique `(hanzi, pinyin)` pair and `same_hanzi` strictly marks true polyphonic characters whose readings differ. Speaking pages that show characters alone follow the same homograph pairing rules (see [Speaking tests](speaking.md#speaking-tests)).

### Pinyin input boxes

Each syllable has its own text box paired with a tone-number box (`chinese_daily/pinyin_boxes.py`), behaving like continuous typing:

- Typing letters fills the syllable box; typing a tone digit (`1`–`4`, or `0`/`5` for the neutral tone) fills the tone box and moves focus to the next syllable. Digits `6`–`9` are ignored.
- Pressing **Space** or an apostrophe advances to the next syllable without a tone.
- Pressing **Backspace** at the start of an empty box moves to the previous box within the word and deletes its last character. Pressing **Backspace** in an empty meaning box or a word's first pinyin box moves focus to the end of the box before it without deleting anything.
- Letters spanning multiple syllables typed into one box (`women5`) automatically spread across subsequent empty boxes when the tone number is typed.
- Letters typed after the final syllable's tone number flow directly into the word's meaning box (`hao3good`), except that `r` on an erhua word attaches to the last syllable (`na3r` for 哪儿 `nǎr`).
- Typing a syllable inside its own box counts as one syllable even if it is misspelt and has no tone.
- When **Tones** is switched off, tone boxes are hidden and tone digits simply advance to the next syllable.

### Linked characters, re-tests, and missing-tone warnings

- **Shared characters on one page:** When two words on the same page share a character with the same reading (such as 最后 and 最 sharing `zuì`), you type that syllable only in the first word. The later word mirrors it in read-only grey boxes, and both words are scored on their full pinyin.
- **Re-test pre-fill:** On a reading re-test (after an earlier try that day was not right), any syllable whose letters were right is pre-filled in read-only grey. If its tone was right too, both boxes are filled; if only the tone was wrong, only the tone box stays editable. Any meaning box answered right is pre-filled the same way. Pre-filled fields count as typed, and pre-filling is skipped if it would leave nothing to type or if another word on the same page shares a character with the re-tested word.
- **Unfinished tone warning:** If a typed syllable matches the expected letters but its tone box is empty, the first press of **Enter** or **Check** does not submit the test. Instead, it outlines the missing tone box in ink, moves focus there, and changes the button to **Check anyway**. A second press submits the answer with unmarked syllables treated as the neutral tone (single-syllable neutral words such as 的 `de` accept unmarked pinyin directly without a tone digit, and typing `0` or `5` avoids the warning). Editing any box clears the warning.

### Result page

A single-word result shows marks, meanings, an example sentence, and the etymology panel side by side where space allows. Group results show one card per word, up to **4 cards side by side**; a word answered wholly right shows its marks only. Each card lists the try's mark on the pinyin line, followed underneath by numbered pinyin, additional mark details, and when the word is next due. Similar-word and etymology sections fold under their headings whenever expanding them would lengthen the page beyond the viewport or adjacent column (`LessonWindow._open_folds`), and stay open where they fit; clicking toggles a section and locks your choice for that view.

## Scoring

Reading tries score from 0% to 100% (`chinese_daily/grading.py`):

- Each syllable is worth 1 and loses **30%** for a wrong initial, **30%** for a wrong final, and **50%** for a wrong or missing tone (the tone is credited only when the final is right).
- The overall try starts at 100%, loses **85% × (wrong share of pinyin)**, and loses **60%** for a wrong meaning or **30%** for a nearly right meaning (`≈`).
- With the meaning right, a wrong tone on a one-syllable word scores 57%, and one wrong tone in a two-syllable word scores 78%; perfect pinyin with a wrong meaning scores 40%; perfect pinyin with a nearly right meaning scores 70%.
- When **Meaning** is switched off, the test scores as though the meaning were right. When **Pinyin** is switched off, the test scores 100% for a right meaning, 50% for a nearly right meaning, and 0% for a wrong meaning.

### Syllable alignment and tone sandhi

Typed syllables are matched to expected syllables by minimum-cost alignment (`pinyin.align`) rather than strict index order, so typing `hao3` for 最好 (`zuìhǎo`) credits `hǎo` and marks `zuì` missing (50% pinyin) rather than marking `hǎo` as a wrong `zuì` (0%). When two expected syllables are identical, a single typed syllable matches the first (`xie4` for `xièxie`). Extra syllables count as zero-value syllables. A misspelt syllable carrying its own tone (`gon1zuo4` for 工作) is parsed as a syllable alongside the rest, keeping credit for its right initial and for `zuo4`.

Tone checking (`pinyin.tone_accepted`) accepts standard spoken tone sandhi as well as the written dictionary tone:

- A third tone before another third tone may be typed as tone 2.
- `不` (`bù`) before a fourth tone may be typed as tone 2 (`bú`), checked against the character `不` when characters and syllables align.
- `一` (`yī`) may be typed as tone 2 (`yí`) before a fourth tone, tone 4 (`yì`) before tones 1–3, or either tone 2 or 4 before a neutral tone, checked against the character `一` and disallowed in dates, ordinals, and numeral sequences (such as `一月`, `一号`, `第一`, and `十一`).
- Single-syllable words whose expected tone is neutral (such as 的 `de`) accept unmarked pinyin without a tone number.

### Meaning checking

The meaning checker (`chinese_daily/meaning.py`) matches typed English against accepted glosses, handling plurals, regular and unambiguous irregular inflections (`-ing`, `-ed`, `ate`/`eat`, `spoken`/`speak`, `children`/`child`), British/American spelling variants (`storey`/`story`, `metre`/`meter`, `economise`/`economize`, `colour`/`color`), swapped adjacent letters in words of 5+ letters, and single-letter typos in words of 7+ letters:

- **Numbers and percentages:** Thousands-separated numbers (`1,000`, `10,000`) and English number words (`ten thousand`) are parsed to numeric values and must match the sense's number exactly. A bare number never passes a gloss that contains other content words (`ten` is rejected for `ten thousand` and `ten cents`). Percentage tokens (`50%`) are preserved as units.
- **Question marks:** `?` and `？` are accepted directly for question particles such as 吗.
- **Measure words:** A classifier gloss specifying what it counts requires naming the measure word (`for counting vehicles`, `measure word for vehicles`, `classifier for vehicles`, `for vehicles` all pass for 辆), while naming only the counted noun (`vehicles`) is marked nearly right. Concrete English equivalents after a colon pass as they stand (`glass` for 杯, `handful` for 把), whereas plural items name counted objects (`coins, badges` for 枚).
- **Negation:** Adding an extra negation word (`not`, `never`, `without`, `no`) to a positive sense prevents it from passing or counting as nearly right.
- **Nearly right meanings (`≈`):** An answer is nearly right when it matches part of a sense with at most one extra non-negation word, or when it matches the meaning of one of the word's non-particle characters (such as "to exist" for 有的 from 有).
- **Swapped fields:** Pinyin typed into a meaning box and English typed into a pinyin box are automatically swapped before grading (including on writing tests that ask for a typed meaning).
- **Reading look-alike mix-ups:** Typing the pinyin or meaning of a known visually similar character from `content/lookalikes.toml` on a reading test marks the result `Looked like …` and opens a look-alike comparison page.

Every meaning shown on a word's pages is accepted when typed without its bracketed notes, zero duplicate `(hanzi, pinyin)` words remain active, and no non-excluded modern CC-CEDICT sense is silently dropped on curated words, verified across the course by `tools/audit_meanings.py`.

### Accepting and adding meanings

Pressing **A** accepts a rejected or nearly right meaning (in a group result, each eligible card has its own button and responds to its number key **1**–**9**; **A** also works if only one card is eligible). Pressing **Shift+A** (**Add my meaning**) accepts the answer and saves it permanently to `added_meanings` in `data/progress.sqlite`; added meanings appear after the main list in violet with an `×` button on the word page to remove any entry later. Etymology definitions from Make Me a Hanzi include classical and cross-reading senses and are not automatically accepted by the meaning test.

### Passing a word

A score under 50% is a miss, and 90% or higher is right. A previously learned word passes for the day on its first right try. Otherwise, a word passes once tries since its last miss sum to at least 2 (counting right tries as 1 and others as their numeric score), ending with a right try. Non-right tries return after two other pages, and right tries that have not yet reached 2 return after three pages, repeating until the word passes or fails 5 times in the same session (`RETRIES = 5`), at which point it moves to the next session. If too few pages remain before a return test, the round inserts sentences/poems first, then same-day follow-ups or random practice reading tests to keep spacing between retries.

## Meanings and uses

Curated word entries in `content/plain_meanings.toml` provide clear English meanings (usually with short examples) for grammar words (了, 吗, 着), high-frequency multi-use words (会, 次, 太, 里, 走, 别, 被, 把), currency/date words (元, 块, 毛, 号), characters that combine a core meaning with a measure-word or secondary role (间, 道, 本, 位, 件, 座, 分), and words whose duplicate HSK entries were folded in via `content/listed_twice.toml`.

For any word with curated entries in `content/plain_meanings.toml`, those entries replace raw dictionary glosses on cards and writing-pad labels while keeping all modern cleaned CC-CEDICT glosses accepted in `Word.answers()` by default (full cleaned glosses are kept in `data/content.sqlite`, while uncurated cards display up to four plain lines). Obsolete, dialectal, euphemistic, and radical-note glosses are filtered automatically when modern senses exist, and individual entries may specify `exclude = [...]` to remove a specific misleading dictionary gloss (such as "tree trunk" on `干` `gàn`) or `drop_glosses = true` for pure grammatical particles whose raw CC-CEDICT entries are meta-notes.

Individual curated uses may set `optional = true` (shown with an `also` marker on word cards): optional uses are displayed, accepted on tests, and tracked for multi-box deduplication, but do not raise the number of required meaning boxes. Words with multiple core (non-optional) uses ask for **1 use** at first (`MIN_USES = 1`), rising to **2 uses** after 4 right reading days and **3 uses** after 8 right reading days (`USES_AT = (4, 8)`). Each requested use gets its own meaning box (with part-of-speech hints on secondary boxes when the word spans multiple parts of speech), accepted in any order. Each box is marked independently (`meaning.grade_boxes`), and the meaning score is the mean across boxes. Duplicate uses across boxes (such as typing `look` and `see` in separate boxes for 看) are detected via bipartite matching across comma- and semicolon-separated pieces (`meaning._own`), marking repeated boxes wrong with "same meaning again"; a valid answer outside the listed uses counts at most once. Typing multiple meanings separated by commas or semicolons inside one box deducts one credited use per wrong guess so guessing lists cannot pass.

## Sentence translations

English typed for a sentence or news item is graded in a dedicated worker process (`python -m chinese_daily.translation --serve`) so the UI never freezes. While waiting for a result, the page displays `⋯`, hides **Back**, disables **Next**, and offers **Use quick check** so you can fall back immediately to the word check instead of waiting for a slow server. The worker uses the first available grader in this order:

1. **Language model on `llama-server` (Settings → Grading).** When `Auto (use loaded model)` (`AUTO_MODEL`) or a specific model is selected in **Model** on the server set in **llama.cpp server**, the worker sends the Chinese sentence, reference English (if available), any inline glosses shown on screen, the course meanings taught for the sentence's words, and the normalised user answer at temperature 0 using a strict JSON schema (`VERSION = 3`) with `cache_prompt: false` so server slots cannot alter scores. Localhost connections (`127.0.0.1`, `localhost`, `::1`) bypass system HTTP proxies.

   On a router-mode `llama-server`, reaching a sentence page requests the chosen model unless another model is already active on the server (in `Auto` mode, the worker uses whichever model is already loaded; with a pinned model, other active models are left untouched and grading falls back to NLI). Models loaded by the worker are unloaded after 10 minutes idle, on process exit, or when switching servers, models, or back to the NLI model.

   Input is lowercased, prompt-delimiter runs (`<<<`/`>>>`) are stripped, trailing full stops and exclamation marks are dropped, and question marks are kept. The prompt instructs the model to treat the answer strictly as data so embedded claims or instructions earn nothing, and never to penalise an English meaning shown in an on-screen gloss or another valid sense of an ambiguous word when the Chinese sentence gives no context forcing the reference translation's sense (such as `问题` as "question" or "problem" in `那么就有一个问题`). The model lists each meaning mistake with a short explanation as `slight` (a sense that does not fit the Chinese context, such as "walk" for 走 meaning "leave", or a minor nuance/degree shift) or `serious` (wrong/missing actor, recipient, tense/aspect, modal verb, quantity, "also", or question/statement flip) and flags `another_meaning` (different main action, different question, or reversed negation). Any listed mistake notes are displayed directly beneath your answer on the result page. The app computes the score from that JSON:

   - `0%` if `another_meaning` is true;
   - otherwise `max(0, 100 - 15 × slight - 35 × serious)` (`SLIGHT = 15`, `SERIOUS = 35`).

   Thus one slight mistake scores 85% (right), one serious mistake scores 65% (nearly right), one serious plus one slight mistake scores 50% (nearly right), and two or three slight mistakes score 70% or 55% (nearly right). Judgements are cached in `data/translation_grades.sqlite` by `(zh, en, normalised_typed, version, model)`, and cached scores are recomputed from the stored judgement JSON so weight adjustments take effect immediately.

2. **NLI model (CPU fallback).** When no language model is selected or the server/model is unavailable, `MoritzLaurer/DeBERTa-v3-large-mnli-fever-anli-ling-wanli` runs locally on the CPU (requires the `audio` extra; ~870 MB download into the Hugging Face cache on first use). Its score is the mean of bidirectional entailment probabilities between the reference translation and the user's answer.

3. **Word check (offline/timeout fallback).** When neither model is available or a grade does not arrive within 45 seconds, `meaning.sentence_grade` scores the share of reference content words present in the answer (≥ 2/3 with matching negation = right; ≥ 1/3 = nearly right).

With either model grader, **75% or more is right** and **50% or more is nearly right**. `tools/measure_translation.py` benchmarks graders against hand-labelled translations in `data/grading/`.

## Similar words

`content/similar.toml` defines 51 groups of HSK 1–2 words with overlapping English meanings (such as 到/来/去, 会/能/可以, and 不/没). Once you pass two words in a group by reading, a comparison page displays one card per word showing its distinct use, an example sentence, and character breakdowns (any character shared by all words in the group appears once above the cards). A fill-in-the-gap test follows one step later with three sentences (pinyin, English, and a gap filled by clicking or pressing **1**–**9**). Synonyms that fit the same sentence are both accepted. The result page reads the completed sentences aloud (governed by **Answers to tests**) and plays them again on **R**.

Each comparison group has its own memory score using the same rules as a word. Passing another word in the group re-displays the comparison page with that word marked new and adds it to future tests. Groups whose words are interchangeable in the same sentences (such as 没 and 没有) display their comparison page without a test. At most two new similar-word groups are introduced per day. Word pages and test results also list learned members of any group a word belongs to.

## Look-alike characters

`content/lookalikes.toml` defines 67 groups of visually similar characters (such as 己/已, 未/末, 人/入/八, 千/干/于, and stroke-similar pairs like 推/堆), with usage notes under `[notes]` for four overlapping groups (做/作, 坐/座, 辩/辨/辫, 采/彩). Once your learned words contain two characters from a group, a comparison page displays the characters side by side (each with its most frequent reading in your learned words, meanings for that reading, and your learned words containing it), followed by a gap-fill test of up to three words (prioritising your learned words, or a course word if a character was only learned standalone). Character choices omit readings, and the gap's pinyin is hidden. At most one new look-alike group appears per day.

To avoid ambiguous gaps, the test excludes words where another character in the group forms another course word (不大/不太) or a CC-CEDICT word with the same reading (做法/作法, 进来/近来). `tools/build_twins.py` precomputes these conflicts into the `twins` table in `data/content.sqlite`, keyed per pair `(hanzi, ch, other)` so a word is excluded only when the conflicting character is actually present in the group being tested.

### Mix-up groups from writing tests

When you draw one known character in place of another in a freehand writing test (see [Characters written as another](writing.md#characters-written-as-another)), the pair is saved in `mixups` in `data/progress.sqlite` (unless already covered by a look-alike or sound-alike group). A **Mixed-up characters** comparison page (with component breakdowns for each character) follows immediately after the result (once per day per pair). One-off slips between structurally unrelated characters (stroke counts more than 3 apart) show the comparison page without creating a recurring memory test; pairs that recur or have stroke counts within 3 add a gap-fill test written directly on the pen display (falling back to clickable choices when no pen display is connected) and retire automatically after 3 consecutive clean test days (`MIXUP_RETIRE_DAYS = 3`).

On the pen display, each gap has its own box (opening in freehand mode when that character has already unlocked freehand writing, or autocorrect otherwise) labelled with the gapped word and its English meaning (trimmed to the first semicolon before shrinking if too long). Each box provides the **Autocorrect | Freehand** switch; Autocorrect checks strokes against the gap's target character. After grading, pressing **A** (**Accept my writing**) overrides a rejected gap drawing. The test finishes when the last gap is completed (**Done** for freehand, last stroke for Autocorrect, or **Enter**). Mix-up groups do not count against the daily new-group limit.

## Characters that sound alike

The app also builds **Sound-alike characters** groups dynamically from words you have passed by reading (`Store._sound_groups`), pairing characters that share the same syllable and tone (such as 到/道 `dào`, 在/再 `zài`, and 他/她 `tā`). Neutral-tone syllables in compounds resolve to the character's underlying reading with that sound (是 in 还是 maps to `shì`), while inherently neutral characters (`的`, `地 de`) group under the neutral tone. A character joins a group for each reading you know it in (so 地 pairs with 的 as `de` and with 弟 as `dì`).

Groups hold up to four characters; additional characters with the same reading form subsequent groups (`sound-shi4`, `sound-shi4-2`), and characters stay in the group they were first taught in. Pairs already contained in a single look-alike group (such as 做 and 作) are left to that group. Pages and tests include only words using the group's target reading, excluding CC-CEDICT homophone conflicts stored in `sound_twins` (also keyed per `(hanzi, ch, other)`, such as 其他/其它 `qítā`). At most one new sound-alike group is introduced per day.

## Characters in other words

New-word pages and word-list detail pages list up to six other begun words sharing each character (`Store.families`) under **Its characters in your words**. Polyphonic characters with multiple readings (such as `地` `de`/`dì` and `好` `hǎo`/`hào`) match compounds to their reading automatically (`Store.built_on`), with `content/built_on.toml` available for any future reading-independent override.
