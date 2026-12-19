"""User settings, stored as JSON in data/settings.json."""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field, fields
from pathlib import Path

from .paths import SETTINGS_FILE

PAD_STYLES = ("font", "brush")  # Settings.pad_style


@dataclass
class Settings:
    # the words a round tests ("Words in a round"; 20 until their request of 2026-12-15); the day's round
    # comes back store.ROUND_GAP after it was finished, while words due that day are left
    words_per_day: int = 10
    new_per_day: int = 0  # new words the day's round brings by itself; "Learn 1 more word" adds the others
    sentences_per_day: int = 3
    reminder_times: list[str] = field(default_factory=lambda: ["19:00", "21:30"])
    day_starts_hour: int = 4  # a study day runs from 04:00 to 04:00
    voice: str = "zf_001"
    volume: int = 100  # per cent
    audio_output: str = ""  # a sound output by its system name; empty for the system default
    play_new_words: bool = True  # play the word by itself on these pages
    play_answers: bool = True
    play_writing_tests: bool = True
    play_sentences: bool = True  # sentences and poems, once their meaning is shown
    hanzi_font: str = "Noto Serif CJK SC"  # book style; Noto Sans CJK SC is screen style
    # the writing pad's printed characters: "font", the hanzi font's glyphs split into strokes
    # (glyphs.py); "brush", Make Me a Hanzi's own outlines, in a Kai (brush) style, which the pad
    # falls back on where the split fails, as for 号 ("Writing pad" in Settings; their request of
    # 2026-12-11)
    pad_style: str = "font"
    drawing: bool = True  # writing tests on the pen display, when one is connected ("Characters" in Settings)
    # what reading tests ask for: the meaning, the pinyin, and the pinyin's tones (at least one of
    # the first two; tones also decide the tone explainers and questions)
    test_meaning: bool = True
    test_pinyin: bool = True
    test_tones: bool = True
    # speaking tests, when a microphone is connected and the speech model is on this machine
    # ("Speech" in Settings); with tones not tested, a tone said wrong costs nothing
    speech: bool = True
    microphone: str = ""  # a sound input by its system name; empty for the system default
    # the language model that grades the English typed for a sentence (translation.py), by its name
    # on the llama.cpp server at grading_server; empty for none, and the NLI model grades ("Model"
    # and "llama.cpp server" under "Grading" in Settings; their request of 2026-12-15)
    grading_model: str = ""
    grading_server: str = "http://127.0.0.1:8080"  # llama-server's own default address
    # whether the first run's setup page has been answered (LessonWindow.render_setup); false only
    # where there is no settings file yet
    set_up: bool = True

    @classmethod
    def load(cls, path: Path = SETTINGS_FILE) -> "Settings":
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            raw = {}
        known = {f.name for f in fields(cls)}
        s = cls(**{k: v for k, v in raw.items() if k in known})
        if not path.exists():  # a first run: the setup page asks what there is to test with
            s.set_up = False
        if raw.get("autoplay_audio") is False:  # the single setting this replaced
            s.play_new_words = s.play_answers = s.play_writing_tests = s.play_sentences = False
        s.volume = max(0, min(100, int(s.volume)))
        s.new_per_day = max(0, min(50, int(s.new_per_day)))
        s.words_per_day = max(1, min(200, int(s.words_per_day)))
        s.sentences_per_day = max(0, min(20, int(s.sentences_per_day)))
        if s.pad_style not in PAD_STYLES:
            s.pad_style = "font"
        if not s.grading_server.strip():
            s.grading_server = cls.grading_server
        if not (s.test_meaning or s.test_pinyin):  # a reading test has to ask for something
            s.test_meaning = s.test_pinyin = True
        return s

    def save(self, path: Path = SETTINGS_FILE) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(asdict(self), indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        tmp.replace(path)
