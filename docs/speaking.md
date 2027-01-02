# Speaking, tones and sounds

This document covers speaking tests, speech scoring, sound and tone explainers, the pronunciation course, and the Tones, Sounds, and Tone mistakes tabs. Model details live in [Speech models](speech-models.md), and lesson integration is in [A day's lesson](lesson.md) and [Memory, scores and scheduling](memory.md).

## Speaking tests

When a microphone is connected, the speech model is cached locally, and **Speech** is enabled, words are also tested aloud. Standalone single-syllable neutral particles (的, 地, 了, 着, 吗, 们, 吧, 呢, 过) are skipped from isolated speaking tests because they never occur unstressed alone in speech. While saying a word is still new (speaking consolidation below 80%, fewer than two right days), the page shows both characters and pinyin so you focus on pronunciation; once consolidation reaches 80%, the page shows characters alone, and once you know at least 15 words and the meaning is unambiguous, roughly 35% of speaking tests prompt from English meaning with a **Show characters** peek so you practise producing Mandarin from meaning. Until a word reaches 87% speaking consolidation (`WELL_LEARNED`, three right days), each eligible non-meaning-prompted word also shows a **Listen** button (with `· R` on the active word) and, when the word contains consonants or finals unfamiliar or deceptively spelt for an English speaker (`j`/`q`/`x`, `zh`/`ch`/`sh`/`r`, `z`/`c`, `h`, buzzed `i`, `ü`, `e`, `er`, `ian`, `ui`, `iu`, `un`, `iong`, labial `o`, or erhua `-r`), a compact **Sound guide** card (open on pinyin-prompted speaking tests and Pronunciation course drills, and collapsed by default on character-only pages until opened or **Listen** is pressed). Clicking **Listen** pauses the microphone while the reference audio plays and resumes listening cleanly afterwards so speakers do not trigger the microphone. Backfilled speaking tests on already-learned words pass on a single right try (80% or higher).

A speaking page displays up to four words, said one after another with short pauses between them. The current word appears in ink, upcoming words in grey, and completed words receive a tick. Recording starts automatically when the page opens, with a live sound-level bar under the word. Each utterance ends after 0.6 seconds of silence (or immediately on **Enter**), and completing the final word submits the page. Pressing **Enter** with nothing recorded flags the test unfinished; pressing **Enter** again submits with 0% for unsaid words.

On character-only pages, any other begun homograph (such as 倒 `dǎo` and 倒 `dào`) appears alongside the tested word just as on [reading pages](reading.md#test-page). Each utterance is scored against all remaining homographs on the page and assigned to the best match, so you may say them in any order; only that winning judgement is saved to `data/speech.jsonl` and the audio clip is stored once. On repeat tests, homographs without their own pending test appear in grey with their pinyin and are not asked again.

### Microphone capture and noise filtering

`chinese_daily/microphone.py` opens the chosen input at 16 kHz mono 16-bit PCM. If the hardware does not support that format directly, it falls back to the device's preferred format, decodes Int16, Int32, Float32, or UInt8 samples, mixes multiple channels down to mono, and resamples to 16 kHz automatically.

Background noise is filtered in two layers:

- **Adaptive room-level gating:** A fresh stream measures ambient noise for 0.15 seconds (subsequent pages and post-Listen resumes start listening immediately using the known room floor) after a ~104 Hz high-pass filter that strips DC offset and low-frequency desk thumps from detection without altering the saved recording. Room level tracks the 55th percentile of the last second of non-speaking audio so brief clicks, breaths, or soft retries do not raise the noise floor while steady background dialogue still does. Audio at least 2.6× louder than the room (`FLOOR = 0.0008`, minimum 0.08 s speech) starts an utterance, and continuous sound reaching 4 seconds is discarded and re-measures the room.
- **Speech-model duration check:** An utterance counts as a try only if the speech model detects between 0.06 seconds and `1.0 + 0.6 × syllables` seconds of speech and at most two extra syllables beyond the word's length. Coughs, keystrokes, and background dialogue are dropped while the page keeps listening.

### Repeating a word

Before submission, clicking **Recorded · Again** under any heard word clears that word and listens for it next, while **Backspace** (**Undo last**) clears only the most recently recorded word on multi-word pages instead of resetting earlier words. On the result page, each card has a **Say again** button to re-record that single word (discarding the prior result once a new utterance is heard), and **Backspace** brings back the whole test. On explainer and sound pages, **Say it** lets you practise saying the word freely without affecting any memory score.

## Judging and scoring

The speech model (`chinese_daily/listen.py`, `phones.py`, `speaking.py`) outputs probability distributions every 10 ms over silence, pinyin initials, and tone-marked finals, then aligns the word's expected sounds in order (`phones.align`):

- **Initials, finals, and erhua:** Over each aligned phone segment, the judge requires a minimum non-silence probability mass floor (`SOUND_MASS = 0.1`) across the candidate phone group and at least `SOUND_LEAST = 0.02` raw probability for the expected phone, preventing omitted sounds aligned to silence frames from passing. It then normalises probabilities within that candidate group and marks the sound right if the expected phone ranks first, ranks second with at least 2% normalised probability, or reaches at least 10% normalised probability. For erhua syllables, the aligned `rr` span is checked against the same non-silence mass and `SOUND_LEAST` floor.
- **Tones:** Summed tone probabilities across the final and its three thirds, combined with syllable length and position (standalone, final, or internal), are passed to a linear softmax classifier (`ToneModel` in `chinese_daily/tone_model.json`, trained with position-stratified balancing on Lingua Libre native recordings via `tools/train_tones.py`). The expected tone passes at ≥ 10% probability (≥ 5% for the neutral tone), isolated single-syllable neutral tones are exempted from tone failure, and character-aware spoken tone sandhi (`不 bú`, `一 yí/yì`, third tone before third) is accepted either way (`pinyin.tone_accepted` with `hanzi`).

### Scores and pitch display

A word heard right in every initial, final, and tone scores from **75% to 100%** (`SPEAK_RIGHT = 0.75`), scaled by the weighted mean of model probabilities across its judged parts (tone weighted 0.5, initial and final 0.3 each). A word with any wrong part scores using the same deductions as typed pinyin (initial −30%, final −30%, tone −50%, multiplied by 85%) and is capped at **74%**.

The result page displays the heard syllables in their tone colours (with `≈` for a wrong tone and `✗` for a wrong sound, disambiguating pairs that spell alike such as `sh-ì` vs. `shì` and `j-ù` vs. `jù`), names the part the model was least sure of if below 75%, adds inline **How to say** articulation tips from `sounds.toml` for missed parts, and draws each syllable's pitch contour over the sandhi-adjusted reference tone shape (`spoken_pitch_shapes`, so words like 你好 draw a rising guide on the first syllable). Pitch curves are scaled against your personal voice range (`Voice` in `data/voice.json`), which updates over a rolling 60-utterance window from outlier-cleaned voiced pitches (`pitch.clean`) and persists atomically via temporary-file replacement.

Press **R** to hear the reference audio and **P** (or **My recording** / per-character playback buttons) to hear your own recording. Because the judge occasionally mishears valid speech (especially isolated third tones), pressing **A** (**Accept my pronunciation**, or **1**–**9** on group results) accepts the word and scores it by model confidence. Utterances are kept for 30 days in `data/speech/` and logged in `data/speech.jsonl`.

## Confused sounds

When a speaking test hears one initial or final as another and the pair has an entry in `content/sounds.toml` (covering 5 tones, 21 initials, 37 finals, and 82 commonly confused pairs such as `sh`/`x`, `zh`/`j`, `e`/`ou`, and `an`/`ang`), a comparison page follows the result once per day per pair, showing articulation notes, how the two differ, and your learned words containing each. Words accepted with **A** do not trigger this page.

## Tone changes

When a test gets the tone wrong on a syllable whose tone in the word differs from its standalone character (neutral tone, `不` before tone 4, `一` sandhi, two third tones, or multi-reading characters), an explainer page follows the result once per day per word, stating the rule and listing learned words where it applies.

## Tone course

Pressing **C** (or clicking **Pronunciation** in the sidebar or on Home/Done) opens the **Pronunciation** course (`chinese_daily/course.py`), which also supplies the daily pronunciation step at the end of the first round. Clicking an open unit, pressing **Enter**, or reaching the daily round's course step launches directly into whichever stage comes next (Hearing until Hearing passes, then Saying until Saying passes), with a collapsible **About …** lesson-notes card right on the drill page (expanded automatically on a unit's first try). Each open unit row also offers a **Notes** button to view its full explanation and audio examples directly.

### Tone units and progression

Five tone units open sequentially in perceptual order: **Tone 1, Tone 4, Tone 2, Tone 3, Tone 5 (neutral)**. Each unit has two stages run in sequence:

- **Hearing:** Runs of 10 questions on unbegun words. **Every tone-hearing quiz offers all 5 tones (`1`–`5`)**, and numbered keys `1` to `5` (plus `0` for neutral tone) answer directly (there is no "Another tone" or "Full tone" button).
  - For Tones 1–4, questions play isolated single-syllable clips (half in the lesson's tone and half across the other tones; fourth-tone clips must fall at least 2.5 semitones).
  - For Tone 5 (neutral), questions play two-syllable words whose second syllable is verified neutral (≥ 50% judge probability) or clearly full (< 10% neutral probability with fixed tones, `neutral_second`) and ask which tone (`1`–`5`) the second syllable is in.
  - Each answer reveals the word, pinyin, measured pitch contour, **Another voice**, and (after a wrong answer) a button playing an example of the tone you picked.
  - Passes once **16 of any 20 consecutive answers** are right (`HEAR_RIGHT / HEAR_LAST`).
- **Saying:** Runs of 6 two-syllable course words containing the lesson's tone without tone sandhi (`SAY_PAIRS`; Tone 5 `say_clips()` also filters via `neutral_second()` to ensure the second syllable is genuinely neutral). Each word starts listening automatically with a live microphone bar (pressing **Enter** flushes speech early, **Listen · R** pauses and resumes the microphone automatically, and **Skip word** skips past a stubborn item; after speaking, **Backspace** re-records via **Say again** and **Enter** advances). Each word counts as right if every syllable in the target tone passes `say_tone_eval` (≥ 50% normalised full-tone share with `tone_ok` for Tones 1–4, or ≥ 50% neutral probability for Tone 5), regardless of consonants or vowels. Passes once **5 of any 6 consecutive words** are right (`SAY_RIGHT / SAY_LAST`).

Passing is **monotonic** (`ever_passed`): once any contiguous window meets the threshold, that stage remains passed and revisiting a unit never re-locks later units. When **Speech** is off or no microphone is available (`can_say = False`), passing Hearing alone opens the next tone unit.

### Sound units and untried sounds

Any initial or final with at least 5 misses across at least 2 distinct words in speaking tests or practice (`data/speech.jsonl`, `FAIL_TRIES = 5`) and under 75% accuracy becomes a sound unit in the course (registered automatically during daily rounds as well as when opening the Pronunciation tab, interleaved with tone units, ordered worst first, and retired automatically once mastered). Its hearing quiz plays isolated syllables and offers the target sound alongside up to two commonly substituted sounds (keyed `1`–`3`); its saying drill tests course words containing the sound.

The **Sounds not yet said** row drills course words containing initials and finals you have spoken fewer than twice (prioritising common words covering at least two untried sounds) so every Mandarin sound is tested and any weak sound enters the course.

Course tries save to `course_tries` (and spoken utterances log to `data/speech.jsonl`) without changing word memory scores. Single-syllable clips (`tools/make_hearing_clips.py --single`) are kept only when both the tone classifier (≥ 70%) and the measured pitch contour agree with the syllable's tone.

## Tone drills page

Pressing **T** opens **Tone drills** (`chinese_daily/hearing.py`), a two-syllable tone-pair and contrast drill view using unbegun two-syllable words that share no character with any begun word, spoken by real native Mandarin speakers:

- **Tones summary:** Displays your 14-day hearing accuracy (`Heard right` and `Heard as`) for each of the five tones. Clicking a tone row opens its detail page, where hearing stats (`Heard right` / `Heard as`) and speaking stats (`Spoken right` / `Heard as (speaking)`) are shown separately.
- **Tone contrasts:** All **6 two-tone contrasts** (`1 or 4`, `2 or 4`, `1 or 3`, `3 or 4`, `1 or 2`, `2 or 3`) are always open as optional two-syllable drills, showing a monotonic pass tick once 16 of any 20 consecutive syllables are right. Contrast clips exclude tone sandhi and require fourth tones to fall at least 2.5 semitones (`hearing.falls`). For Tone 3 contrasts where `(3, 3)` is unavailable because of third-tone sandhi, `_contrast_weights` downweights the lone same-tone pair so both tones occur at balanced frequency.
- **Tone pairs:** A 20-cell grid (first syllable tones 1–4 × second syllable tones 1–5) drawing connected pitch contours as spoken in two-syllable words (including the first tone sitting level near mid-voice after a fourth tone) alongside 14-day accuracy. Clicking any pair plays an example word and enables **Practise this pair**.
- **Practice runs (`H`):** **Practise** runs 10 two-syllable questions offering **all 5 tones (`1`–`5`)**, weighted by each pair's 14-day miss rate. Clicking a contrast runs 10 questions on its two tones; **Practise this pair** runs 10 five-tone questions on the selected pair. Every practice run provides a **Stop** button to exit early and return to the Tones tab, **Undo** (**Backspace** / **Ctrl+Z**) and **Ctrl+Shift+Z** to edit tone digits before checking, and **Another voice** on results to replay in another voice with its measured pitch contour. Tone-change rules are also listed below the grid.

## Tone mistakes

Pressing **M** opens **Tone mistakes** (`Store.tone_mistakes`), listing every syllable over the last 7 study days whose sound was right but whose tone was wrong across reading tests, pinyin-prompted writing tests, and unaccepted speaking tests, ordered most-missed first. Each row highlights the syllable's character in its tone colour, shows which wrong tones were entered or heard (**Given / heard**) and how often, lists total misses and right tries since the last mistake, and opens the word's detail page. Unmarked syllables alongside marked ones count as neutral tone; answers with no tone numbers at all are ignored.

## Sounds list

Pressing **V** opens the **Sounds** tab: all 5 tones, tone-change rules, 21 initials, and 37 finals with 7-day speaking accuracy (**Spoken right** and **Heard as**, tallied from `data/speech.jsonl`). Clicking any row opens its detail page with articulation notes, hearing/speaking stats, up to six example words (learned words first, each with **Listen** and unrecorded **Say it** buttons; **Backspace** drills the first word), and links to commonly confused sounds. Tone pages also draw the pitch contour and play the pinyin guide's tone example.

## Speaking in a lesson

For new words, speaking tests alternate with reading and writing once reading is passed; for due words, speaking pages alternate with writing and reading pages and come after a word's writing and reading tests. The recognition worker (`python -m chinese_daily.listen --serve`) launches on demand and exits after 15 minutes idle (using ~1.7 GB VRAM on GPU with ~15 ms inference, or ~0.1 s on CPU). If the worker fails to start, lessons continue smoothly without speaking tests.
