# Files and data

This document lists the project's source files, user data files to back up, files tracked in git, and files installed outside the repository. Icon assets and build scripts are covered separately in [Icons](icons.md).

## Project files

### Application code (`chinese_daily/`)

| Path | Role |
|---|---|
| `chinese_daily/app.py`, `autostart.py`, `badge.py`, `icons.py`, `paths.py`, `settings.py`, `theme.py` | Tray application entry point, OS launcher/autostart setup, Linux taskbar badge, Hare icon renderer, path resolution, settings persistence, and palette/stylesheet. |
| `chinese_daily/window.py` | Main `LessonWindow` shell, page lifecycle, keyboard shortcuts, writing-pad plumbing, and Home/Setup/Done/Settings views. |
| `chinese_daily/markup.py`, `widgets.py` | Shared HTML/text/image formatting helpers, UI constants, page-state dataclasses, and reusable Qt widgets (`AnswerBox`, `ClickRow`, `FittedButton`, `InfoDialog`). |
| `chinese_daily/ui_history.py`, `ui_words.py`, `ui_reading_writing.py`, `ui_speaking.py`, `ui_similar.py`, `ui_reading.py`, `ui_pronunciation.py` | Modular `LessonWindow` mixins for look-back history and snapshots, word details/etymology/word list, reading/writing tests and copying, speaking tests and drills, similar/look-alike comparisons, sentence/poem views, and pronunciation tabs (Course, Tones, Sounds, Tone mistakes). |
| `chinese_daily/settings_page.py`, `guide.py`, `pinyin_help.py`, `pinyin_boxes.py` | Settings form, in-app guide dialog, pinyin explainer dialog, and segmented syllable/tone input widget. |
| `chinese_daily/store.py`, `session.py`, `memory.py`, `families.py`, `tones.py` | SQLite progress/content access, lesson queue scheduler, memory model, family test builder, and tone-change notes. |
| `chinese_daily/pinyin.py`, `meaning.py`, `grading.py`, `translation.py` | Pinyin parsing/alignment/sandhi, English meaning matcher, try scoring, and async sentence translation grader. |
| `chinese_daily/drawing.py`, `strokes.py`, `glyphs.py`, `recognise.py` | Pen-display writing pad, stroke checker and messy-stroke evaluator, font glyph splitter, and PP-OCRv5 ONNX recogniser. |
| `chinese_daily/audio.py`, `tts.py`, `microphone.py`, `listen.py`, `phones.py`, `pitch.py`, `speaking.py`, `hearing.py`, `course.py`, `sounds.py` | Audio playback, Kokoro TTS worker, microphone capture and utterance cutting, Charsiu speech worker, phoneme alignment, pitch tracking/reshaping, speaking judge, tone hearing drills, pronunciation course, and sound notes. |
| `chinese_daily/tone_model.json` | Linear tone classifier for spoken words, trained by `tools/train_tones.py`. |

### Curated content (`content/`)

| Path | Role |
|---|---|
| `content/built_on.toml` | Maps compound words containing same-reading homographs (下, 次, 面) to the correct base course word for word-family listings. |
| `content/course.toml` | Pronunciation course explanations: five-tone overview and listening cues for each tone. |
| `content/families.toml` | 40 semantic and grammatical word families up to HSK 3 for family tests. |
| `content/listed_twice.toml` | Classifies repeated HSK entries with the same characters and reading into 47 merged `twice` entries and 37 distinct `own` entries. |
| `content/lookalikes.toml` | 67 look-alike character groups and 4 usage notes for look-alike pages and tests. |
| `content/parts.toml` | Notes for 129 course characters whose decomposition in Make Me a Hanzi leaves a component unnamed, marks single-picture characters, or supplies corrected origin notes. |
| `content/plain_meanings.toml` | Curated plain English meanings, examples, and accepted synonyms for grammar words, high-frequency senses, measure words, multi-use words, and standalone homographs. |
| `content/poems.toml` | Poems with pinyin, line-by-line translations, and notes. |
| `content/similar.toml` | 51 groups of words with overlapping English meanings, usage notes, and gap-fill sentences. |
| `content/slang.toml` | Slang and colloquial expressions keyed by word ID, loaded at startup. |
| `content/sounds.toml` | Notes for 5 tones, 21 initials, 37 finals, and 68 commonly confused sound pairs. |

### Data, licences, and environment

| Path | Role |
|---|---|
| `data/progress.sqlite` | **User progress database: back this file up.** |
| `data/settings.json` | User settings (also editable from the tray menu and Settings page). |
| `data/strokes.jsonl` | Stroke coordinates and OCR outcomes logged from writing tests and copy pages. |
| `data/speech/`, `data/speech.jsonl` | Spoken test recordings (retained for 30 days) and recognition logs. |
| `data/voice.json` | Personal voice pitch range learned from utterances for drawing pitch contours. |
| `data/chinese-daily.log` | Rotating application log (500 KB max, 1 backup file). |
| `data/content.sqlite` | Course database (~35 MB on disk) built from `data/sources/` and `content/` by `tools/build_content.py`. |
| `data/audio/<voice>/` | Generated Kokoro TTS audio clips (`.ogg`). |
| `data/audio/hearing/` | Pre-generated Qwen3-TTS and Lingua Libre tone-hearing clips plus `index.json` (metadata, tone probabilities, and measured pitch contours). |
| `data/paddleocr/` | PP-OCRv5 server handwriting recogniser (`PP-OCRv5_server_rec.onnx`, ~84 MB) and character table, converted by `tools/make_reader.py`. Without it or `onnxruntime`, whole-drawn characters are judged by strokes alone. |
| `data/glyphs.sqlite` | Cached font stroke splits (`chinese_daily/glyphs.py`); safe to delete and regenerate. |
| `data/translation_grades.sqlite` | Cached LLM sentence judgements; safe to delete and regrade. |
| `data/grading/` | Hand-labelled translation test sets and `tools/measure_translation.py` reports (untracked because some entries come from personal lessons). |
| `data/hare-icons/` | Separate private git repository holding the 36 active icons (`implemented-hare-icons/`), raw candidates (`hare-candidates/`), build workspace (`hare-workspace/`), and app-written launcher files (`chinese-daily.png`, `launcher-hare.txt`); see [Icons](icons.md). |
| `data/sources/` | Downloaded upstream word lists, CC-CEDICT, Make Me a Hanzi, Tatoeba, and 420 Lingua Libre recordings (`lingua-libre/`). |
| `licences/` | Upstream licence texts for the HSK word lists (MIT), Make Me a Hanzi (`makemeahanzi/`: LGPL 3 and Arphic Public License), and PaddleOCR (Apache 2.0). |
| `venv/` | Python 3.12 virtual environment managed by `uv`. |

Setting the `CHINESE_DAILY_DATA` environment variable redirects all per-user files (`progress.sqlite`, `settings.json`, `strokes.jsonl`, `speech/`, `speech.jsonl`, `voice.json`, `glyphs.sqlite`, `translation_grades.sqlite`, and `chinese-daily.log`) to another directory, isolates the single-instance socket, and leaves the Task Manager badge and launcher icon untouched. Shared read-only data (`content.sqlite`, `audio/`, `paddleocr/`) still loads from the repository's `data/` folder.

## Tracked files in data/

Most of `data/` is ignored by `.gitignore`, except three artifacts required for a fresh clone to run out of the box:

- `data/content.sqlite` (~35 MB on disk), because a clone does not include `data/sources/` to rebuild it. Recommit it after running `tools/build_content.py`.
- `data/audio/hearing/`, because regenerating the cloned-voice hearing clips requires Qwen3-TTS.
- `data/paddleocr/`, because converting the OCR model requires PaddlePaddle (~1.2 GB).

## Files outside the project

- **Linux desktop entries:** `~/.local/share/applications/chinese-daily.desktop` (application launcher) and `~/.config/autostart/chinese-daily.desktop` (starts in the tray at login; controlled by **Start at login** in Settings), created by `tools/install_desktop.py`.
- **Windows shortcuts:** Start menu shortcut (`%APPDATA%\Microsoft\Windows\Start Menu\Programs\Chinese Daily.lnk`) and Startup shortcut (`…\Startup\Chinese Daily.lnk`), using `data/hare-icons/chinese-daily.ico`, created by `tools/install_desktop.py`.
- **Hugging Face cache:** Stores Kokoro v1.1-zh, Charsiu, and the fallback DeBERTa-v3-large NLI model. Resolved via `HF_HUB_CACHE`, then `HF_HOME/hub`, then `XDG_CACHE_HOME/huggingface/hub` (default `~/.cache/huggingface/hub`).
- **llama.cpp models:** Managed directly by your `llama-server` configuration; Chinese Daily passes only the model name selected in Settings.
