"""User settings, stored as JSON in data/settings.json."""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field, fields
from pathlib import Path

from .news import DEFAULT_FEED_URLS
from .paths import SETTINGS_FILE

PAD_STYLES = ("font", "brush")  # Settings.pad_style
WORD_ACCENTS = ("human", "northeastern", "")  # Settings.word_accent ("human": real human recordings first)


@dataclass
class Settings:
    # Words tested per round ("Words in a round"); the day's round returns after store.ROUND_GAP
    # while due words remain.
    words_per_day: int = 10
    new_per_day: int = 0  # new words the day's round brings by itself; "Learn 1 more word" adds the others
    sentences_per_day: int = 3
    reminder_times: list[str] = field(default_factory=lambda: ["19:00", "21:30"])
    day_starts_hour: int = 4  # a study day runs from 04:00 to 04:00
    voice: str = "zf_001"
    word_accent: str = "human"  # preferred verified word-clip accent ("human", "northeastern", or "")
    volume: int = 100  # per cent
    audio_output: str = ""  # a sound output by its system name; empty for the system default
    play_new_words: bool = True  # play the word by itself on these pages
    play_answers: bool = True
    play_writing_tests: bool = True
    play_sentences: bool = True  # sentences and poems, once their meaning is shown
    hanzi_font: str = "Noto Serif CJK SC"  # book style; Noto Sans CJK SC is screen style
    # Writing pad stroke style ("Writing pad" in Settings): "font" uses split reading-font glyphs
    # (glyphs.py), falling back to Make Me a Hanzi's brush outlines where a split fails; "brush"
    # always draws Make Me a Hanzi's Kai outlines.
    pad_style: str = "font"
    pen_display: str = ""  # Qt screen name for manual pen-display override; empty = auto-detect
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
    # Language model used to grade sentence translations (translation.py) on `grading_server`;
    # empty falls back to the local NLI model ("Model" and "llama.cpp server" under "Grading").
    grading_model: str = ""
    grading_server: str = "http://127.0.0.1:8080"  # llama-server's own default address
    # News sentence reading: mix fetched news into daily rounds when available, and the RSS feed URLs
    news_in_rounds: bool = True
    news_feeds: list[str] = field(default_factory=lambda: list(DEFAULT_FEED_URLS))
    # whether the first run's setup page has been answered (LessonWindow.render_setup); false only
    # where there is no settings file yet
    set_up: bool = True

    @classmethod
    def load(cls, path: Path = SETTINGS_FILE) -> "Settings":
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            raw = {}
        if not isinstance(raw, dict):
            raw = {}
        known = {f.name for f in fields(cls)}
        s = cls(**{k: v for k, v in raw.items() if k in known})
        if not path.exists():  # a first run: the setup page asks what there is to test with
            s.set_up = False
        if raw.get("autoplay_audio") is False:  # the single setting this replaced
            s.play_new_words = s.play_answers = s.play_writing_tests = s.play_sentences = False

        def clamp(val, lo: int, hi: int, default: int) -> int:
            try:
                return max(lo, min(hi, int(val)))
            except (TypeError, ValueError):
                return default

        s.day_starts_hour = clamp(s.day_starts_hour, 0, 23, cls.day_starts_hour)
        s.volume = clamp(s.volume, 0, 100, cls.volume)
        s.new_per_day = clamp(s.new_per_day, 0, 50, cls.new_per_day)
        s.words_per_day = clamp(s.words_per_day, 1, 200, cls.words_per_day)
        s.sentences_per_day = clamp(s.sentences_per_day, 0, 50, cls.sentences_per_day)
        if not isinstance(s.news_feeds, list):
            s.news_feeds = list(DEFAULT_FEED_URLS)
        else:
            cleaned_feeds = [str(u).strip() for u in s.news_feeds if isinstance(u, str) and str(u).strip()]
            s.news_feeds = cleaned_feeds or list(DEFAULT_FEED_URLS)
        s.news_in_rounds = bool(s.news_in_rounds)
        if s.pad_style not in PAD_STYLES:
            s.pad_style = "font"
        if s.word_accent not in WORD_ACCENTS:
            s.word_accent = cls.word_accent
        if not isinstance(s.pen_display, str):
            s.pen_display = ""
        if not isinstance(s.grading_server, str) or not s.grading_server.strip():
            s.grading_server = cls.grading_server
        if not (s.test_meaning or s.test_pinyin):  # a reading test has to ask for something
            s.test_meaning = s.test_pinyin = True
        return s

    def save(self, path: Path = SETTINGS_FILE) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(asdict(self), indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        tmp.replace(path)
