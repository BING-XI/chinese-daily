# Files and data

Where the app's files are, what to back up, and what is installed outside the project. The icon
files have a page of their own: [Icons](icons.md).

## In the project

| Path | What |
|---|---|
| `chinese_daily/` | the app (PySide6); `theme.py` holds the colours and the stylesheet |
| `content/slang.toml` | slang and colloquial uses, keyed by word id; read when the app starts |
| `content/parts.toml` | the 129 course characters in which Make Me a Hanzi leaves a part unnamed: what that part is, which characters are one picture (and so have no parts), what a named part means there, and how the character came about where its note is missing or wrong; written for this project |
| `content/families.toml` | words of a kind (question words, pronouns, opposites), for family tests; written for this project |
| `content/lookalikes.toml` | groups of characters that look alike, for the look-alike pages and comparison tests; written for this project |
| `content/similar.toml` | groups of words whose meanings overlap: what each word is for, and sentences that only one of them fits; `tests/test_similar.py` checks them against the course |
| `content/plain_meanings.toml` | plain meanings, most with an example, for grammar words (了, 吗, 着 …), for words whose common meaning the dictionary misses (会: to be able to), and for words with several uses (看). They are shown in place of the dictionary's, and each is one use that the meaning test can ask for; other words have grammar notes stripped by `meaning.plain()` |
| `content/sounds.toml` | how each tone, initial and final is said, and how sounds often taken for one another differ, for the sounds list and for the page that follows a speaking test in which a sound was heard as another; written for this project |
| `content/course.toml` | the course's explainers: what a tone is, and what to listen for in each tone; how each is said comes from `sounds.toml`; written for this project |
| `content/poems.toml` | the poems |
| `chinese_daily/tone_model.json` | the tone classifier for spoken words, made by `tools/train_tones.py` |
| `data/progress.sqlite` | your progress: back this up |
| `data/speech/`, `data/speech.jsonl` | your utterances in speaking tests (kept 30 days) and what was heard of each |
| `data/voice.json` | the pitch range of your voice, learned from what you say, for drawing a syllable's pitch |
| `data/settings.json` | settings (also editable from the tray menu) |
| `data/content.sqlite` | built from the sources below by `tools/build_content.py` |
| `data/audio/<voice>/` | generated speech |
| `data/audio/hearing/` | the words of the questions on hearing tones, and the syllables said alone of the course, in several voices, with `index.json` listing them, each voice's speaker and licence, how likely the judge found each tone in each clip, and each clip's pitch as measured; made by `tools/make_hearing_clips.py` |
| `data/paddleocr/` | the model that reads a character drawn whole (PP-OCRv5, as ONNX, 84 MB) and its list of characters, made by `tools/make_reader.py` from the PaddleX download in `$AI_MODELS_DIR/paddlex/`; without it, or without onnxruntime, characters drawn whole are judged by their strokes alone. Until 7 December 2026 it was in `$AI_MODELS_DIR/paddleocr/` |
| `data/glyphs.sqlite` | characters split into the hanzi font's strokes; deleting it only means splitting them again |
| `data/translation_grades.sqlite` | the language model's score for each answer to a sentence, kept so that an answer always gets the same grade ([Sentence translations](reading.md#sentence-translations)); deleting it only means grading them again |
| `data/grading/` | translations labelled by hand, and what `tools/measure_translation.py` made of them with each grader; some of the answers come from lessons, so the repository leaves it out like the rest of `data/` |
| `data/hare-icons/` | everything icon-related, in a private git repository of its own since 6 December 2026: `implemented-hare-icons/` (the 36 icons in use), `chinese-daily.png` and `launcher-hare.txt` (written by the app at each start), `hare-candidates/` (the raw pictures, only ever read) and `hare-workspace/` (the cut-outs, plate, `compose.sh`, `psd/`, `psd-build/`, `brick-fur/` and `retired/`). How they are made, and how to get them, is in [Icons](icons.md) |
| `data/sources/` | downloaded word lists, dictionary and sentences; `lingua-libre/` holds the 420 recordings of native speakers the tone classifier was trained on, with their authors and licences in `index.json` |
| `licences/` | the licences of the two HSK word lists (MIT) and of Make Me a Hanzi (`makemeahanzi/`: LGPL 3 and the Arphic Public License), which `data/content.sqlite` holds, and of PaddleOCR (Apache 2.0), whose model is in `data/paddleocr/` ([Sources and licences](licences.md)) |
| `venv/` | Python 3.12 environment (`uv sync`) |

The project's git repository, public since 6 December 2026, keeps two things from `data/`, both
since 5 December 2026: the hearing clips in `data/audio/hearing/`, which can be made again only with
Qwen3-TTS, and `data/content.sqlite`, without which a clone does not start and which it cannot
build, having no sources. Commit `content.sqlite` again after rebuilding it: each version adds about
10 MB to the repository. Since 7 December 2026 it also keeps the model that reads characters drawn
whole, in `data/paddleocr/`, so that a clone has it: making it takes PaddlePaddle, about 1.2 GB.
Until 6 December 2026 it kept the icon build scripts too, which are now in the icons' own
repository. The rest of `data/` is yours, downloaded, or built from what is
downloaded, and `.gitignore` leaves it out.

## Installed outside the project

`~/.local/share/applications/chinese-daily.desktop` (the launcher you can pin) and
`~/.config/autostart/chinese-daily.desktop` (starts it in the tray at login; switch off in Settings).
On Windows they are shortcuts named Chinese Daily in the Start menu's Programs folder and in its
Startup folder (`%APPDATA%\Microsoft\Windows\Start Menu\Programs`), with the icon in
`data/hare-icons/chinese-daily.ico` (since 7 December 2026; `tools/install_desktop.py` makes all three).
The speech models, and the NLI model that grades a sentence's English where the language model
can't, are in the Hugging Face cache: `HF_HUB_CACHE`, else `HF_HOME`'s `hub` folder, else
`~/.cache/huggingface/hub`. The language models are the llama.cpp server's: the app names the one
chosen in Settings, and the server loads it from where its own settings say.
