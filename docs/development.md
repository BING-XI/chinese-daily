# Building, testing and tools

Command reference for running Chinese Daily, installing desktop shortcuts, rebuilding content databases, managing audio and speech models, evaluating sentence graders, and running tests. All paths are relative to the repository root.

## Commands

### Running and desktop setup

```bash
venv/bin/chinese-daily                                 # open the window, or raise the running instance
venv/bin/chinese-daily --tray                          # start in the tray without opening the window
venv/bin/chinese-daily --grab /tmp/window.png          # save a screenshot of the running window (and pad if visible)
venv/bin/python -I tools/install_desktop.py            # install launcher, icon, and login autostart (Linux & Windows)
venv/bin/python -I tools/install_desktop.py --no-autostart  # install launcher without login autostart
```

### Content databases and glyphs

```bash
venv/bin/python -I tools/build_content.py              # rebuild data/content.sqlite from data/sources/ and content/
venv/bin/python -I tools/build_strokes.py              # rebuild stroke data only (also called by build_content.py)
venv/bin/python -I tools/build_twins.py                # rebuild twins and sound_twins tables (also called by build_content.py)
venv/bin/python -I tools/split_glyphs.py [FONT]        # pre-split all course characters into data/glyphs.sqlite
venv/bin/python -I tools/audit_meanings.py             # verify every displayed meaning passes the meaning checker
```

### Audio, speech recognition, and OCR

```bash
venv/bin/python -I -m chinese_daily.tts --prefetch --upcoming 100   # pre-generate upcoming Kokoro TTS clips
venv/bin/python -I tools/check_audio.py [--limit 50]                # spot-check generated clips with faster-whisper
venv/bin/python -I -m chinese_daily.listen clip.wav "nǐ hǎo"        # judge a single spoken recording
venv/bin/python -I tools/fetch_recordings.py --contact you@example.org  # fetch Lingua Libre recordings from Wikimedia Commons
venv/bin/python -I tools/train_tones.py [--check]                   # train (or cross-validate) chinese_daily/tone_model.json
venv/bin/python -I tools/check_speaking.py --wrong                  # evaluate speaking judge against native recordings
venv/bin/python -I tools/make_hearing_clips.py --qwen-python PATH   # generate 2-syllable hearing clips via Qwen3-TTS
venv/bin/python -I tools/make_hearing_clips.py --qwen-python PATH --single  # generate isolated single-syllable clips for the course
venv/bin/python -I tools/make_hearing_clips.py --retone             # backfill judge tone probabilities in hearing index.json
venv/bin/python -I tools/make_hearing_clips.py --repitch            # backfill measured pitch contours in hearing index.json
QWEN_PYTHON -I tools/qwen_say.py JOBS.json                          # voice-cloning worker run in a separate qwen-tts venv
PADDLE_PYTHON -I tools/make_reader.py                               # convert PaddleOCR PP-OCRv5 into data/paddleocr/
```

### Sentence grading CLI and benchmarks

```bash
venv/bin/python -m chinese_daily.translation "我不想去。" "I don't want to go." "I'd love to go"
venv/bin/python -m chinese_daily.translation --server http://127.0.0.1:8080 --model NAME "我不想去。" "I don't want to go." "I'd love to go"
venv/bin/python -I tools/measure_translation.py [--graders words,nli,model] [--runs 3] [--server URL] [--model NAME]
```

### Visual checks, tests, and environment

```bash
CHINESE_DAILY_DATA=/tmp/cd-pages QT_QPA_PLATFORM=offscreen venv/bin/python -I tools/render_pages.py /tmp/pages
venv/bin/python -m pytest -q tests
UV_PROJECT_ENVIRONMENT=venv uv sync --all-extras       # recreate venv/ with all optional extras
```

## Platform notes and CI

On Windows, substitute `venv\Scripts\python` for `venv/bin/python` (for example, `venv\Scripts\python -I tools\install_desktop.py`).

GitHub Actions defines manual-only (`workflow_dispatch`) test workflows for Linux (`.github/workflows/linux.yml`, with Noto CJK fonts installed and `tools/audit_meanings.py` included) and Windows (`.github/workflows/windows.yml`), running `uv sync --locked --extra build --extra dev` without the optional `audio` or `whisper` extras.
