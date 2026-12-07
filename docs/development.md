# Building, testing and tools

Commands for running the app, rebuilding the generated data, making audio ahead, checking the
models and running the tests. Every path is from the repository root.

## Commands

```bash
venv/bin/chinese-daily                           # open the window, or raise the copy already running
venv/bin/python -I tools/build_content.py        # rebuild data/content.sqlite after editing content/, and commit it
venv/bin/python -I tools/build_strokes.py        # stroke data only; build_content.py does this too
venv/bin/python -I tools/build_twins.py          # words a look-alike, or a character read alike, also makes; after editing content/lookalikes.toml
venv/bin/python -I tools/split_glyphs.py         # split every character into the hanzi font's strokes
venv/bin/python -I -m chinese_daily.tts --prefetch --upcoming 100   # make audio ahead
CHINESE_DAILY_DATA=/tmp/cd-pages QT_QPA_PLATFORM=offscreen venv/bin/python -I tools/render_pages.py /tmp/pages
                                                 # draw every page to PNG files, to check the design
venv/bin/python -I -m chinese_daily.listen clip.wav "nǐ hǎo"       # judge a recording of a word
venv/bin/python -I tools/fetch_recordings.py --contact you@example.org  # native recordings from Wikimedia Commons
venv/bin/python -I tools/train_tones.py          # train the tone classifier on them (--check: test only)
venv/bin/python -I tools/check_speaking.py --wrong  # how the judge does on them
venv/bin/python -I tools/make_hearing_clips.py --qwen-python PATH  # the clips of the questions on hearing tones
venv/bin/python -I tools/make_hearing_clips.py --qwen-python PATH --single  # the course's syllables said alone
venv/bin/python -I tools/make_hearing_clips.py --retone  # add the judge's tones to clips listed without them
venv/bin/python -I tools/make_hearing_clips.py --repitch  # add the pitch as measured to clips listed without it
PADDLE_PYTHON -I tools/make_reader.py             # the model that reads a character drawn whole
venv/bin/python -I tools/audit_meanings.py        # every meaning shown is one the tests take
venv/bin/python -m pytest -q tests
UV_PROJECT_ENVIRONMENT=venv uv sync --all-extras # recreate venv/
```

On Windows, `venv\Scripts\python` stands for `venv/bin/python`. GitHub runs the tests on Windows at
each push (`.github/workflows/windows.yml`), installed as the README says, with the `build` packages
and without the speech packages, so the tests that need a speech model or a Noto CJK font are
skipped there.
