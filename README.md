# Chinese Daily

An in-progress English-to-Chinese language learning app. Pull requests and improvements are welcome.

Chinese Daily runs in the system tray on Linux and Windows, scheduling daily rounds of simplified Chinese reading, writing, and speaking tests tracked by separate memory scores.

## Install and run

Python 3.12 and [uv](https://docs.astral.sh/uv/) are required. Speech and NLI models load from the shared Hugging Face cache (`HF_HUB_CACHE`, `HF_HOME/hub`, or `~/.cache/huggingface/hub`). The optional Hare tray icons live in a separate private repository, so a fresh clone shows a 学 tile in their place.

### Linux

Install the core app and optional speech packages, or install every optional extra (`build`, `audio`, and `dev`):

```bash
UV_PROJECT_ENVIRONMENT=venv uv sync --extra audio
# Or install all extras (including content-building tools and tests):
UV_PROJECT_ENVIRONMENT=venv uv sync --all-extras
```

Install the desktop launcher and login autostart entry, then launch the app:

```bash
venv/bin/python -I tools/install_desktop.py
venv/bin/chinese-daily
```

Pass `--no-autostart` to `tools/install_desktop.py` to skip login autostart (you can also toggle it later in Settings). To install the core app without local speech synthesis or recognition, run `UV_PROJECT_ENVIRONMENT=venv uv sync`.

### Windows

1. Install [uv](https://docs.astral.sh/uv/), which also fetches Python 3.12, in PowerShell:

   ```powershell
   powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"
   ```

2. Clone this repository or download and unpack the ZIP archive.
3. Open a new PowerShell window in the repository folder and run:

   ```powershell
   $env:UV_PROJECT_ENVIRONMENT = "venv"
   uv sync
   venv\Scripts\python -I tools\install_desktop.py
   ```

   `tools\install_desktop.py` creates Start menu and Startup shortcuts so the app starts in the tray at login (`--no-autostart` skips Startup; Settings can change it later).
4. Start Chinese Daily from the Start menu.

### Speech packages and models

Spoken audio, speaking tests, and fallback NLI sentence grading require the `audio` extra, which downloads several gigabytes (mostly PyTorch). Install it with `uv sync --extra audio` instead of `uv sync` (or `uv sync --all-extras` for development tools as well).

Speaking tests also require the Charsiu Mandarin recognition model in the Hugging Face cache:

```bash
venv/bin/python -c "from huggingface_hub import snapshot_download; snapshot_download('charsiu/zh_xlsr_fc_10ms')"
```

On Windows, substitute `venv\Scripts\python` for `venv/bin/python`.

### Fonts and desktop notes

The app uses Noto Serif CJK SC and Noto Sans CJK SC. Where those are not installed, Qt substitutes Noto Serif SC / Source Han Serif SC / SimSun and Noto Sans SC / Source Han Sans SC / Microsoft YaHei (SimSun and Microsoft YaHei ship with Windows, and Noto Serif SC and Noto Sans SC are available from [Google Fonts](https://fonts.google.com/noto)). The taskbar count badge uses the Unity LauncherEntry D-Bus signal and is shown on Linux desktops that support it (such as KDE Plasma).

More commands for running, building content, and testing are in [Building, testing and tools](docs/development.md).

## Documentation

The [docs/](docs/README.md) folder holds topic-by-topic documentation:

| Topic | Document |
|---|---|
| Lesson structure and study day | [A day's lesson](docs/lesson.md) |
| Test scoring and grading | [Reading tests and meaning](docs/reading.md), [Writing on the pen display](docs/writing.md), [Speaking, tones and sounds](docs/speaking.md) |
| Review schedule and memory model | [Memory, scores and scheduling](docs/memory.md) |
| Pages, shortcuts and settings | [Window, shortcuts and settings](docs/interface.md) |
| Project layout and backups | [Files and data](docs/files.md) |
| Local TTS and speech recognition | [Speech models](docs/speech-models.md) |
| Development commands and tools | [Building, testing and tools](docs/development.md) |
| Learner-facing copy style | [Learner copy style guide](docs/style.md) |
| Tray and launcher icon pipeline | [Icons: from raw pictures to the tray icon](docs/icons.md) |
| Third-party data and licences | [Sources and licences](docs/licences.md) |

## Sources and licences

All datasets, models, recordings, and licences are listed in [Sources and licences](docs/licences.md).
