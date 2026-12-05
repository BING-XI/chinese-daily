# Chinese Daily

A KDE tray app that teaches you to read, write and say Chinese (simplified characters) a few
minutes a day. Each day it makes a lesson from the words that are due, tests them by reading,
writing and speaking, and keeps a memory score for each, so that the words come back at the right
time.

The tray icon is a Hare from 那年那兔那些事儿: a new one each time the app starts, and another at
random every hour. It carries a red dot until the day's lesson is done. The pinned Task Manager icon
shows the same Hare, changed at each start too, and a number. The dot goes when the lesson is done,
and returns whenever a word learned that day is due to be read again. A reminder appears at 19:00, and again at 21:30, if the
lesson is still undone. You may sit down as often as you like in a day: the window gives you
whatever is due at the moment you open it.

## Install and run

```bash
UV_PROJECT_ENVIRONMENT=venv uv sync --all-extras
venv/bin/chinese-daily
```

Python 3.12 is required. The speech models load from the shared Hugging Face cache. The Hare
pictures are not in this repository, so a clone shows a 学 tile in their place. The other commands
are in [Building, testing and tools](docs/development.md).

## Documentation

The detail is in [docs/](docs/README.md), by topic:

| To… | Read |
|---|---|
| understand a lesson | [A day's lesson](docs/lesson.md) |
| know how a try is scored | [Reading](docs/reading.md), [Writing](docs/writing.md), [Speaking](docs/speaking.md) |
| understand the review schedule | [Memory, scores and scheduling](docs/memory.md) |
| find a key, page or setting | [The window, keys and settings](docs/interface.md) |
| find a file or back one up | [Files and data](docs/files.md) |
| see what the speech models are | [Speech models](docs/speech-models.md) |
| build, test or regenerate content | [Building, testing and tools](docs/development.md) |
| make or change an icon | [Icons](docs/icons.md) |
| check a source or licence | [Sources and licences](docs/licences.md) |

## Sources and licences

The data, models and recordings, with their licences, are listed in
[Sources and licences](docs/licences.md).
