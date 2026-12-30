"""Progress database (data/progress.sqlite) with the content database attached as `c`."""

from __future__ import annotations

import dataclasses
import hashlib
import json
import random
import re
import sqlite3
import tomllib
import unicodedata
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path
from typing import Callable

from . import meaning as mn
from . import phones
from . import pinyin as py
from . import tones
from .memory import FIRST_HALF_LIFE, Memory, Start, follow_up, inherit, lower_mark, right, update
from .paths import CONTENT_DB, CONTENT_DIR, PROGRESS_DB

MEMORY_RULES = 3  # database user_version matching the current memory.py scoring and decay rules
START_COLS = ("start_day TEXT", "start_half_life REAL", "start_days REAL", "start_last_day TEXT")

SCHEMA = """
CREATE TABLE IF NOT EXISTS days(
    day TEXT PRIMARY KEY, completed_at TEXT, sentences_done INTEGER NOT NULL DEFAULT 0,
    extra_new INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS seen_sentences(sentence_id INTEGER PRIMARY KEY, day TEXT NOT NULL);
-- words brought as new words with a compound whose character was new (Store.companions_of)
CREATE TABLE IF NOT EXISTS companions(word_id TEXT PRIMARY KEY, lead TEXT NOT NULL, day TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS poems_unlocked(
    poem_id TEXT PRIMARY KEY, day TEXT NOT NULL, shown INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS notified(day TEXT NOT NULL, slot TEXT NOT NULL, PRIMARY KEY(day, slot));
CREATE TABLE IF NOT EXISTS memory(
    word_id TEXT PRIMARY KEY, introduced_on TEXT NOT NULL, half_life REAL NOT NULL DEFAULT 0, last_day TEXT,
    days REAL NOT NULL DEFAULT 0, start_day TEXT, start_half_life REAL, start_days REAL, start_last_day TEXT);
CREATE TABLE IF NOT EXISTS attempts(
    id INTEGER PRIMARY KEY, word_id TEXT NOT NULL, at TEXT NOT NULL, day TEXT NOT NULL,
    pinyin TEXT, pinyin_ok INTEGER NOT NULL, meaning TEXT, meaning_ok INTEGER NOT NULL,
    accepted INTEGER NOT NULL DEFAULT 0, right INTEGER NOT NULL, duration_ms INTEGER, score REAL,
    practice INTEGER NOT NULL DEFAULT 0, direction TEXT NOT NULL DEFAULT 'read', via TEXT, chars TEXT);
CREATE INDEX IF NOT EXISTS attempts_day ON attempts(day, word_id);
CREATE TABLE IF NOT EXISTS writing(
    word_id TEXT PRIMARY KEY, introduced_on TEXT NOT NULL, half_life REAL NOT NULL DEFAULT 0, last_day TEXT,
    days REAL NOT NULL DEFAULT 0, start_day TEXT, start_half_life REAL, start_days REAL, start_last_day TEXT);
CREATE TABLE IF NOT EXISTS speaking(
    word_id TEXT PRIMARY KEY, introduced_on TEXT NOT NULL, half_life REAL NOT NULL DEFAULT 0, last_day TEXT,
    days REAL NOT NULL DEFAULT 0, start_day TEXT, start_half_life REAL, start_days REAL, start_last_day TEXT);
CREATE TABLE IF NOT EXISTS written(ch TEXT NOT NULL, day TEXT NOT NULL, PRIMARY KEY(ch, day));
CREATE TABLE IF NOT EXISTS similar(
    word_id TEXT PRIMARY KEY, introduced_on TEXT NOT NULL, half_life REAL NOT NULL DEFAULT 0, last_day TEXT,
    days REAL NOT NULL DEFAULT 0, start_day TEXT, start_half_life REAL, start_days REAL, start_last_day TEXT,
    words TEXT NOT NULL DEFAULT '');
CREATE TABLE IF NOT EXISTS tone_tries(
    id INTEGER PRIMARY KEY, word_id TEXT NOT NULL, at TEXT NOT NULL, day TEXT NOT NULL, kind TEXT NOT NULL,
    syllable INTEGER, typed TEXT NOT NULL, right INTEGER NOT NULL, voice TEXT, choices TEXT);
CREATE TABLE IF NOT EXISTS course_tries(
    id INTEGER PRIMARY KEY, at TEXT NOT NULL, day TEXT NOT NULL, unit TEXT NOT NULL, part TEXT NOT NULL,
    item TEXT NOT NULL, answer TEXT NOT NULL, right INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS course_units(unit TEXT PRIMARY KEY, ord INTEGER NOT NULL, added_on TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS family_tests(family TEXT PRIMARY KEY, day TEXT NOT NULL, words TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS whole_misses(ch TEXT PRIMARY KEY, day TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS mixups(
    chars TEXT PRIMARY KEY, first_day TEXT NOT NULL, last_day TEXT NOT NULL, times INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS added_meanings(
    word_id TEXT NOT NULL, text TEXT NOT NULL, added_on TEXT NOT NULL, PRIMARY KEY(word_id, text));
CREATE TABLE IF NOT EXISTS sentence_tries(
    id INTEGER PRIMARY KEY, at TEXT NOT NULL, day TEXT NOT NULL, sentence_id INTEGER NOT NULL, typed TEXT NOT NULL,
    mark REAL NOT NULL, accepted INTEGER NOT NULL DEFAULT 0, score REAL, grader TEXT);
CREATE TABLE IF NOT EXISTS news_sentences(
    id INTEGER PRIMARY KEY, zh TEXT NOT NULL UNIQUE, en TEXT NOT NULL DEFAULT '',
    source TEXT NOT NULL DEFAULT '', title TEXT NOT NULL DEFAULT '', url TEXT NOT NULL DEFAULT '',
    glosses TEXT NOT NULL DEFAULT '{}', fetched_at TEXT NOT NULL, seen_day TEXT);
CREATE TABLE IF NOT EXISTS news_tries(
    id INTEGER PRIMARY KEY, at TEXT NOT NULL, day TEXT NOT NULL, news_id INTEGER NOT NULL, typed TEXT NOT NULL,
    mark REAL NOT NULL, accepted INTEGER NOT NULL DEFAULT 0, score REAL, grader TEXT);
CREATE TABLE IF NOT EXISTS queued_words(
    word_id TEXT PRIMARY KEY, added_at TEXT NOT NULL);
"""
# sentence_tries holds the English typed for each sentence read (LessonWindow.render_sentence): its
# mark (1 right, ½ nearly right, 0 wrong), its score from 0 to 1, the grader that gave them
# (translation.Grade: a model, or "words" for the word check) and whether it was accepted as right.
# Older tries may lack `score` or `grader`; their mark comes from the word check
# (meaning.sentence_grade). An attempt with `via` "sentence:<id>" is a word whose meaning that English showed, counted
# as a practice reading try of the word (Session.finish_sentence).
# A writing attempt's `chars` holds each character written and its own stroke score, as JSON
# ([["现", 0.61], ["在", 0.97]]), so that the character a word failed on is on record
# (Store.character_scores). Older writing tries may leave `chars` null.
# whole_misses holds, for a character drawn whole and not written right, the day that last happened
# (Store.written_reliably).
# An attempt with `via` set is a character written right in that longer word, counted as a
# practice writing try of the word of that character alone (Session._credit).
# speaking holds each word's speaking memory, as writing holds its writing memory. A speaking try's
# `pinyin` is what was heard, with tone numbers (speaking.Heard.numbered).
# course_tries holds each answer and word said in the course (course.py): its unit ("tone:1",
# "initial:zh", "check"), the part ("hear" or "say"), the clip played or the word said, what was
# answered (a choice's key, or the pinyin heard with tone numbers) and whether it counted as right.
# family_tests holds when each family (families.py) was last tested, and the words begun in it then,
# so that a word joining it brings it back.
# added_meanings holds the meanings you added to a word from a test's result (Add my meaning): the
# test takes them from then on, and the word's meanings list them in their own colour, to be revised.
# course_units lists the sound units in the course's order, each added once its sound was failed.
# similar holds a memory for each group of similar words (content/similar.toml), keyed by the
# group's id; `words` lists the group's words its page last taught. Of a group of characters read
# alike, these keep each character in its group (Store._sound_groups).
# tone_tries holds the answers to tone questions (Session.answer_tone): `kind` is "hear" (a word's
# tones from its sound) and `typed` the tones given, as digits. They move no memory. A "hear" answer
# with a `voice` was to a word not begun, said in that voice (hearing.py); legacy rows without `voice`
# or with `kind` of "change" come from older versions. `choices` holds the two
# tones a question of the first stage offered ("14"), and is empty where all five were offered.

POEM_UNLOCK_SHARE = 0.50  # a poem unlocks when you know this share of its characters
WESTERN_NAMES = ("汤姆", "玛丽", "约翰", "苏珊", "杰克", "彼特")  # Tatoeba translationese names to downrank
COMBINED_REACH = 1  # a combined word may come from this many HSK levels beyond the next word in order
COMPANIONS = 3  # other words with a compound's new character that come with it (Store.companions_of)
TABLES = {"read": "memory", "write": "writing", "speak": "speaking", "similar": "similar"}  # each direction's memories
NEW_SIMILAR = 2  # groups of similar words taught for the first time on one day, at most
NEW_SHAPES = 1  # and groups of look-alike characters
NEW_SOUNDS = 1  # and groups of characters read alike (Store._sound_groups)
NEW_GROUPS = {"meaning": NEW_SIMILAR, "shape": NEW_SHAPES, "sound": NEW_SOUNDS}
SOUND_MOST = 4  # the characters of a group read alike, at most: as many as a look-alike group's
SHAPE_EXAMPLES = 3  # the words with each look-alike character that its test draws from
TONE_MISTAKE_DAYS = 7  # the tone mistakes listed are those of this many study days, today included
# Delay after finishing the day's round before it returns while due words remain.
ROUND_GAP = timedelta(hours=3)
GAP = re.compile(r"\[([^\]]+)\]")  # the gap in a similar-words example: 我们几点[到]北京？
FAMILY_MOST = 6  # the words begun listed for each character of a word (Store.families)
MIN_USES = 1  # uses a word's meaning test asks for initially, if it has that many
USES_AT = (4, 8)  # right days of reading a word at which its test asks for one more use (2nd at 4, 3rd at 8)
BACKFILL_PER_DAY = 3  # max newly-enabled writing/speaking backfill words introduced per direction per day
MAX_SIMILAR_PER_ROUND = 2  # max similar/look-alike groups placed into one round alongside words
MIXUP_RETIRE_DAYS = 3  # right days at which an ad-hoc mixup-* group retires from due_similar()


@dataclass
class Word:
    id: str
    hanzi: str
    pinyin: str
    meanings: list[str]
    pos: str | None
    level: int
    same_hanzi: bool
    glosses: list[str] = field(default_factory=list)  # the dictionary's own, before plain()
    examples: list[tuple[str, str] | None] = field(default_factory=list)  # one per meaning
    accept: list[str] = field(default_factory=list)  # further answers the test takes
    # the word's uses, from content/plain_meanings.toml: the answers each takes (its text and accept)
    uses: list[list[str]] = field(default_factory=list)
    added: list[str] = field(default_factory=list)  # meanings you added (Add my meaning), the oldest first
    optional: list[bool] = field(default_factory=list)  # parallel to meanings: True for secondary/optional uses
    drop_glosses: bool = False  # True only when raw CC-CEDICT glosses are explicitly excluded
    exclude: list[str] = field(default_factory=list)  # raw CC-CEDICT senses excluded from grading

    @property
    def required_uses(self) -> int:
        """Number of core (non-optional) curated uses, or 0 when uncurated."""
        if not self.uses:
            return 0
        if not self.optional:
            return len(self.uses)
        return max(1, sum(not opt for opt in self.optional[:len(self.uses)]))

    def answers(self) -> list[str]:
        """Everything the meaning test accepts."""
        raw = [] if self.drop_glosses else mn.grading_glosses(
            self.glosses, self.exclude, keep_all_if_empty=not self.meanings
        )
        return self.meanings + self.accept + raw + self.added


@dataclass
class CharInfo:
    ch: str
    pinyin: str
    definition: str
    decomposition: str
    etym_type: str | None
    etym_hint: str | None
    semantic: str | None
    phonetic: str | None
    readings: str = "[]"  # JSON: each reading in the dictionary with its short meanings

    def components(self) -> list[str]:
        return [c for c in self.decomposition if not (0x2FF0 <= ord(c) <= 0x2FFB) and c != "？"]


@dataclass
class Sentence:
    id: int
    zh: str
    en: str
    pinyin: str
    tokens: list[list]  # [text, word_id | None, pinyin, gloss | None]


@dataclass
class Slang:
    expr: str
    pinyin: str
    meaning: str
    register: str  # spoken | online | rude


def load_slang(path: Path = CONTENT_DIR / "slang.toml") -> dict[str, list[Slang]]:
    try:
        entries = tomllib.loads(path.read_text(encoding="utf-8")).get("slang", [])
    except OSError:
        return {}
    out: dict[str, list[Slang]] = {}
    for e in entries:
        out.setdefault(e["id"], []).append(Slang(e["expr"], e["pinyin"], e["meaning"], e.get("register", "spoken")))
    return out


@dataclass
class PartNote:
    """A note on a character Make Me a Hanzi leaves a part of unnamed (content/parts.toml)."""

    part: str = ""  # what the unnamed part is
    origin: str = ""  # how the character came about, in place of Make Me a Hanzi's note
    meanings: dict[str, str] = field(default_factory=dict)  # what named parts mean here
    sound: str | None = None  # the named part giving the sound, in place of Make Me a Hanzi's
    whole: bool = False  # one picture or simplified shape, not built from parts


def load_part_notes(path: Path = CONTENT_DIR / "parts.toml") -> dict[str, PartNote]:
    try:
        data = tomllib.loads(path.read_text(encoding="utf-8"))
    except OSError:
        return {}
    return {ch: PartNote(e.get("part", ""), e.get("origin", ""), e.get("meanings", {}), e.get("sound"),
                         e.get("whole", False)) for ch, e in data.items()}


@dataclass
class Example:
    """A sentence for a group of similar words, with the gap and the words that fill it in
    brackets: 你[看见|看到]我的手机了吗？"""

    zh: str
    pinyin: str
    en: str
    word: str | None = None  # the course word a look-alike character's example is (Store.shape_examples)

    @staticmethod
    def _split(text: str) -> tuple[str, list[str], str]:
        m = GAP.search(text)
        return text[:m.start()], m.group(1).split("|"), text[m.end():]

    def parts(self) -> tuple[str, list[str], str]:
        """The sentence before the gap, the characters that fill it, and the sentence after."""
        return self._split(self.zh)

    def pinyin_parts(self) -> tuple[str, list[str], str]:
        return self._split(self.pinyin)

    def filled(self, hanzi: str) -> tuple[str, str]:
        """The sentence and its pinyin with `hanzi`, one of the words that fill the gap, in the gap."""
        before, fits, after = self.parts()
        p_before, p_fits, p_after = self.pinyin_parts()
        reading = p_fits[fits.index(hanzi)] if len(p_fits) == len(fits) else p_fits[0]
        return before + hanzi + after, join_pinyin(join_pinyin(p_before, reading), p_after)

    def clip(self, hanzi: str) -> str:
        """The name of the audio clip of the sentence with `hanzi` in the gap."""
        return hashlib.sha1(self.filled(hanzi)[0].encode()).hexdigest()[:12]


def join_pinyin(before: str, word: str) -> str:
    """Pinyin followed by a word's pinyin, with the apostrophe that keeps a syllable starting with
    a, o or e apart from the one before it inside a word (shí'èr)."""
    starts_with_vowel = unicodedata.normalize("NFD", word[:1])[:1].lower() in ("a", "o", "e")
    return before + "'" + word if before[-1:].isalpha() and starts_with_vowel else before + word


@dataclass
class ToneMistake:
    """A syllable of a word whose tone was typed wrong in recent tests (Store.tone_mistakes)."""

    word_id: str
    index: int  # the syllable's place in the word
    expected: py.Syllable
    typed: dict[int, int]  # each wrong tone typed (5 for the neutral tone), and how many times
    tries: int  # tests of the word in that time with its pinyin typed with tones
    right_since: int  # of them, the tests after the last mistake with this syllable's tone right
    last: datetime  # when the tone was last typed wrong

    @property
    def wrong(self) -> int:
        return sum(self.typed.values())


@dataclass
class SimilarGroup:
    """Words whose English meanings overlap (content/similar.toml): what each is used for, and
    sentences that only one of them fits."""

    id: str
    shared: str  # what the words share, as the group's name: "to come, to go, to arrive"
    words: list[str]  # word ids
    uses: dict[str, str]  # word id: what the word is used for, as against the others
    examples: list[Example]
    # "shape" for characters that look alike (content/lookalikes.toml): its words are the characters,
    # as "char:己" (Store.word), and its examples words with a character's place as the gap
    kind: str = "meaning"
    chars: str = ""
    _examples_loaded: bool = False

    @property
    def testable(self) -> bool:
        """Whether the group has a test besides its page."""
        return bool(self.examples) or (self.kind == "shape" and not self._examples_loaded)


def load_similar(path: Path = CONTENT_DIR / "similar.toml") -> list[SimilarGroup]:
    try:
        data = tomllib.loads(path.read_text(encoding="utf-8"))
    except OSError:
        return []
    return [SimilarGroup(g["id"], g["shared"], [w[0] for w in g["words"]], {w[0]: w[2] for w in g["words"]},
                         [Example(*e) for e in g.get("examples", [])])
            for g in data.get("group", [])]


SHAPE_PREFIX = "char:"  # a look-alike character as a group's word: "char:己"
# a group of two characters mixed up in a writing test (Store.mixup_group), the one asked for first: "mixup-地点"
MIXUP_PREFIX = "mixup-"
# a group of characters read alike (Store._sound_groups), by its sound and tone: "sound-dao4", "sound-shi4-2"
SOUND_PREFIX = "sound-"


def char_of(word_id: str) -> tuple[str, str]:
    """The character of a group's word (SHAPE_PREFIX), and the reading it has in a group of characters
    read alike, else "": ("道", "dào") for "char:道:dào", ("己", "") for "char:己"."""
    ch, _, reading = word_id[len(SHAPE_PREFIX):].partition(":")
    return ch, reading


def load_built_on(path: Path = CONTENT_DIR / "built_on.toml") -> list[tuple[str, tuple[str, ...]]]:
    """(a course word that is a character alone, the words built on it) of each entry of
    content/built_on.toml."""
    try:
        data = tomllib.loads(path.read_text(encoding="utf-8"))
    except OSError:
        return []
    return [(b["on"], tuple(b["words"])) for b in data.get("built", [])]


def load_lookalikes(path: Path = CONTENT_DIR / "lookalikes.toml") -> list[SimilarGroup]:
    try:
        data = tomllib.loads(path.read_text(encoding="utf-8"))
    except OSError:
        return []
    notes = data.get("notes", {})  # a group's notes on each character's use
    return [SimilarGroup(f"shape-{chars}", " ".join(chars), [SHAPE_PREFIX + c for c in chars],
                         {SHAPE_PREFIX + c: text for c, text in notes.get(chars, {}).items()}, [], "shape", chars)
            for chars in data.get("groups", [])]


@dataclass
class Poem:
    id: str
    title: str
    title_pinyin: str
    title_en: str
    author: str
    dynasty: str
    lines: list[str]
    pinyin: list[str]
    translation: list[str]
    note: str
    glossed: list[list[str]]


@dataclass
class Status:
    day: date
    done: bool
    due: int  # words still to test in the day's round, in any direction
    new_left: int
    streak: int
    similar: int = 0  # groups of similar words to compare today
    follow: int = 0  # words learned today that are due to be read again now
    waiting: bool = False  # whether the day's round is waiting: not yet finished, or come back (ROUND_GAP)

    @property
    def left(self) -> int:
        return self.due + self.new_left + self.similar + self.follow


@dataclass
class TypedTry:
    """What a try typed (Store.last_typed), and for a writing try not right, how its word's characters
    were last written."""

    pinyin: str  # as typed, "" if none
    meaning: str  # what the meaning boxes held, with semicolons between them, "" if none
    meaning_ok: float  # 1 right, ½ nearly right, 0 wrong; with several boxes, the mean of their marks
    right: bool
    chars: dict[str, float] = field(default_factory=dict)  # each character's own score (Store.last_typed)


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class Store:
    def __init__(
        self,
        progress_path: Path = PROGRESS_DB,
        content_path: Path = CONTENT_DB,
        day_start_hour: int = 4,
        clock: Callable[[], datetime] = utcnow,
    ):
        progress_path.parent.mkdir(parents=True, exist_ok=True)
        # Autocommit: every write is committed at once, so no connection holds a lock open.
        self.db = sqlite3.connect(progress_path, isolation_level=None, timeout=10)
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.executescript(SCHEMA)
        if not content_path.exists():
            raise FileNotFoundError(f"{content_path} is missing: run tools/build_content.py")
        self.db.execute("ATTACH DATABASE ? AS c", (str(content_path),))
        self.day_start_hour = day_start_hour
        self.clock = clock
        self._slang: dict[str, list[Slang]] | None = None
        self._part_notes: dict[str, PartNote] | None = None
        self._plain: dict[str, list[dict]] | None = None
        self._twin_words: set[tuple[str, str, str]] | None = None
        self._writable: dict[str, bool] = {}
        self._speakable: dict[str, bool] = {}
        self._hanzi: dict[str, str] | None = None
        self._words: dict[str, Word] = {}
        self._chars: dict[str, CharInfo | None] = {}
        self._char_readings: dict[str, dict[str, list[str]]] = {}
        self._hsk_rows: list[tuple[str, str, str]] | None = None
        self._hsk_by_char: dict[str, list[tuple[str, str, str]]] | None = None
        self._course_hanzi: set[str] | None = None
        self._gaps_cache: dict[tuple[str, int], bool] = {}
        self._gaps_learned_key: int = 0
        self._alone: dict[str, list[list[str]]] = {}  # written_alone, by character
        self._built: dict[tuple[str, str], str] | None = None  # content/built_on.toml, by (word, character)
        self._similar: list[SimilarGroup] | None = None
        self._fixed: list[SimilarGroup] | None = None  # the groups of content/similar.toml and lookalikes.toml
        self._similar_learned: set[str] = set()  # the words learned when _similar was made
        self._sound_twin_words: set[tuple[str, str, str]] | None = None
        self._migrate()

    @contextmanager
    def transaction(self):
        """Run multi-statement writes atomically on this autocommit connection."""
        if self.db.in_transaction:
            yield
            return
        self.db.execute("BEGIN IMMEDIATE")
        try:
            yield
        except BaseException:
            self.db.execute("ROLLBACK")
            raise
        else:
            self.db.execute("COMMIT")

    def _migrate(self) -> None:
        """Add columns that older databases may lack, and rebuild memories from attempts when
        MEMORY_RULES is newer than the database's user_version."""
        cols = {r[1] for r in self.db.execute("PRAGMA table_info(attempts)")}
        if "via" not in cols:
            self.db.execute("ALTER TABLE attempts ADD COLUMN via TEXT")
        if "chars" not in cols:
            self.db.execute("ALTER TABLE attempts ADD COLUMN chars TEXT")
        self.db.execute("CREATE INDEX IF NOT EXISTS attempts_word ON attempts(word_id, direction, day)")
        sentence_cols = {r[1] for r in self.db.execute("PRAGMA table_info(sentence_tries)")}
        for col in ("score REAL", "grader TEXT"):
            if col.split()[0] not in sentence_cols:
                self.db.execute(f"ALTER TABLE sentence_tries ADD COLUMN {col}")
        self.db.execute(
            "CREATE TABLE IF NOT EXISTS news_sentences("
            "id INTEGER PRIMARY KEY, zh TEXT NOT NULL UNIQUE, en TEXT NOT NULL DEFAULT '',"
            " source TEXT NOT NULL DEFAULT '', title TEXT NOT NULL DEFAULT '', url TEXT NOT NULL DEFAULT '',"
            " glosses TEXT NOT NULL DEFAULT '{}', fetched_at TEXT NOT NULL, seen_day TEXT)"
        )
        self.db.execute(
            "CREATE TABLE IF NOT EXISTS news_tries("
            "id INTEGER PRIMARY KEY, at TEXT NOT NULL, day TEXT NOT NULL, news_id INTEGER NOT NULL, typed TEXT NOT NULL,"
            " mark REAL NOT NULL, accepted INTEGER NOT NULL DEFAULT 0, score REAL, grader TEXT)"
        )
        self.db.execute(
            "CREATE TABLE IF NOT EXISTS queued_words(word_id TEXT PRIMARY KEY, added_at TEXT NOT NULL)"
        )
        tone_cols = {r[1] for r in self.db.execute("PRAGMA table_info(tone_tries)")}
        if "voice" not in tone_cols:
            self.db.execute("ALTER TABLE tone_tries ADD COLUMN voice TEXT")
        if "choices" not in tone_cols:
            self.db.execute("ALTER TABLE tone_tries ADD COLUMN choices TEXT")
        for table in ("memory", "writing", "speaking", "similar"):  # where each memory stood before the day's first try
            have = {r[1] for r in self.db.execute(f"PRAGMA table_info({table})")}
            for col in START_COLS:
                if col.split()[0] not in have:
                    self.db.execute(f"ALTER TABLE {table} ADD COLUMN {col}")
        version = self.db.execute("PRAGMA user_version").fetchone()[0]
        if version < MEMORY_RULES:
            with self.transaction():
                self._rebuild_memories()
                self.db.execute(f"PRAGMA user_version = {MEMORY_RULES}")
        self._let_go_of_folded()

    def _let_go_of_folded(self) -> None:
        """Drop memories for any begun word now folded into an earlier entry (source="twice" from
        content/listed_twice.toml). Migrates any user-added meanings to the canonical entry first.
        If one was begun today as an extra new word alongside a homograph
        (Session._bring_other_readings), decrement today's extra_new quota to match."""
        folded = "SELECT id FROM c.words WHERE source='twice'"
        today = self.study_day().isoformat()
        with self.transaction():
            # Migrate any user-added meanings on a folded entry to its canonical (hanzi, pinyin) word.
            for old_id, hanzi, pinyin in self.db.execute(
                "SELECT id, hanzi, pinyin FROM c.words WHERE source='twice'"
                " AND id IN (SELECT word_id FROM added_meanings)"
            ).fetchall():
                key = py.to_numbered(pinyin).lower().replace(" ", "")
                canon = next(
                    (wid for (wid, p) in self.db.execute(
                        "SELECT id, pinyin FROM c.words WHERE hanzi=? AND source='hsk' ORDER BY ord", (hanzi,)
                    ) if py.to_numbered(p).lower().replace(" ", "") == key),
                    None,
                )
                if canon:
                    self.db.execute(
                        "INSERT OR IGNORE INTO added_meanings(word_id, text, added_on)"
                        " SELECT ?, text, added_on FROM added_meanings WHERE word_id=?",
                        (canon, old_id),
                    )
                    self.db.execute("DELETE FROM added_meanings WHERE word_id=?", (old_id,))
            begun_today = self.db.execute(
                f"SELECT count(*) FROM memory WHERE word_id IN ({folded}) AND introduced_on=?", (today,)).fetchone()[0]
            for table in ("memory", "writing", "speaking", "companions"):
                self.db.execute(f"DELETE FROM {table} WHERE word_id IN ({folded})")
            self.db.execute(f"DELETE FROM companions WHERE lead IN ({folded})")
            if begun_today:
                self.db.execute("UPDATE days SET extra_new = max(0, extra_new - ?) WHERE day=?", (begun_today, today))

    # ------------------------------------------------------------ days
    def now(self) -> datetime:
        return self.clock()

    def study_day(self, now: datetime | None = None) -> date:
        local = (now or self.now()).astimezone()
        return (local - timedelta(hours=self.day_start_hour)).date()

    def day_end(self, day: date) -> datetime:
        """When the study day ends, in UTC (local day_start_hour the next morning)."""
        naive = datetime.combine(day + timedelta(days=1), time(self.day_start_hour))
        return naive.astimezone().astimezone(timezone.utc)

    def _peek_day_row(self, day: date) -> tuple:
        row = self.db.execute(
            "SELECT completed_at, sentences_done, extra_new FROM days WHERE day=?", (day.isoformat(),)
        ).fetchone()
        return row if row is not None else (None, 0, 0)

    def _day_row(self, day: date) -> tuple:
        self.db.execute("INSERT OR IGNORE INTO days(day) VALUES (?)", (day.isoformat(),))
        return self._peek_day_row(day)

    def is_done(self, day: date) -> bool:
        """Whether the day's round was finished less than ROUND_GAP ago, before it returns (round_back)."""
        back = self.round_back(day)
        return back is not None and self.now() < back

    def round_back(self, day: date) -> datetime | None:
        """When the day's round comes back, ROUND_GAP after it was last finished, with the words due
        that day and not yet passed (Session.build); None while it hasn't been finished that day."""
        finished = self._peek_day_row(day)[0]
        return datetime.fromisoformat(finished) + ROUND_GAP if finished else None

    def complete_day(self, day: date) -> None:
        with self.transaction():
            self._day_row(day)
            self.db.execute(
                "UPDATE days SET completed_at=? WHERE day=?", (self.now().isoformat(), day.isoformat())
            )

    def reopen_day(self, day: date) -> None:
        self.db.execute("UPDATE days SET completed_at=NULL WHERE day=?", (day.isoformat(),))

    def add_extra_new(self, day: date, n: int) -> None:
        with self.transaction():
            self._day_row(day)
            self.db.execute("UPDATE days SET extra_new = extra_new + ? WHERE day=?", (n, day.isoformat()))

    def sentences_done(self, day: date) -> int:
        return self._peek_day_row(day)[1]

    def streak(self, day: date) -> int:
        done = {
            r[0] for r in self.db.execute("SELECT day FROM days WHERE completed_at IS NOT NULL")
        }
        d = day if day.isoformat() in done else day - timedelta(days=1)
        n = 0
        while d.isoformat() in done:
            n += 1
            d -= timedelta(days=1)
        return n

    # ------------------------------------------------------------ words and memory
    def word(self, word_id: str) -> Word:
        if word_id.startswith(SHAPE_PREFIX):
            return self._char_word(word_id)
        cached = self._words.get(word_id)
        if cached is not None:
            return cached
        r = self.db.execute(
            "SELECT id, hanzi, pinyin, meanings, pos, level, same_hanzi"
            " FROM c.words WHERE id=?",
            (word_id,),
        ).fetchone()
        if r is None:
            raise KeyError(word_id)
        glosses = json.loads(r[3])
        if self._plain is None:
            self._plain = {}
            try:
                data = tomllib.loads((CONTENT_DIR / "plain_meanings.toml").read_text(encoding="utf-8"))
            except OSError:
                data = {}
            for entry in data.get("meaning", []):
                self._plain.setdefault(entry["id"], []).append(entry)
        curated = self._plain.get(r[0], [])
        accept = [a for e in curated for a in e.get("accept", [])]
        drop_glosses = any(bool(e.get("drop_glosses")) for e in curated)
        exclude = [x for e in curated for x in e.get("exclude", [])]
        shown = [e for e in curated if "text" in e]  # an entry without text only adds answers/exclusions
        # Keep core (non-optional) meanings ahead of optional ones so primary labels and pre-fills stay core.
        shown = [e for e in shown if not e.get("optional")] + [e for e in shown if e.get("optional")]
        if shown:
            meanings = [e["text"] for e in shown]
            examples = [(e["example"], e.get("english", "")) if e.get("example") else None for e in shown]
            optional = [bool(e.get("optional", False)) for e in shown]
        else:
            meanings = (mn.plain(glosses) or self._referenced_meanings(glosses) or glosses)[:4]
            examples = [None] * len(meanings)
            optional = []
        uses = [[e["text"], *e.get("accept", [])] for e in shown]
        added = [t for (t,) in self.db.execute("SELECT text FROM added_meanings WHERE word_id=? ORDER BY rowid",
                                               (r[0],))]
        w = Word(r[0], r[1], r[2], meanings, r[4], r[5], bool(r[6]), glosses, examples, accept, uses, added,
                 optional=optional, drop_glosses=drop_glosses, exclude=exclude)
        self._words[word_id] = w
        return w

    def reading_in(self, ch: str, hanzi: str, pinyin: str) -> tuple[str, list[str]]:
        """A character's reading as a word (`hanzi`, `pinyin`) says it, with that reading's meanings
        (char_readings): 现 in 现在 is xiàn, "to appear; present; now". Where the dictionary has no
        reading of the character with that syllable's tone (候 in 时候 is hou), its reading with the
        same sound; with none of that sound, or where the word's syllables don't line up with its
        characters, the character's own reading and meanings (_char_word)."""
        sylls = tones.syllables(hanzi, pinyin)
        if sylls is not None and ch in hanzi:
            said = sylls[hanzi.index(ch)]
            same = []
            for r, meanings in self.char_readings(ch).items():
                try:
                    s = py.split_marked(r)[0]
                except (ValueError, IndexError):
                    continue
                if meanings and s.plain == said.plain:
                    same.append((s.tone != said.tone, r, meanings))
            if same:
                _, r, meanings = min(same, key=lambda x: x[0])
                return r, meanings
        own = self._char_word(SHAPE_PREFIX + ch)
        return own.pinyin, own.meanings

    def word_of(self, ch: str, reading: str) -> str | None:
        """The course word that is the character alone, read so, if there is one."""
        for (wid,) in self.db.execute("SELECT id FROM c.words WHERE hanzi=? AND source='hsk' ORDER BY ord", (ch,)):
            if self.word(wid).pinyin == reading:
                return wid
        return None

    def sounds(self, hanzi: str, pinyin: str) -> list[str | None]:
        """Each character's reading in the word, as the dictionary has it (char_readings): the one of
        the same sound and tone, or for a syllable said otherwise (in the neutral tone, or changed as
        一 is in 一下), the character's own reading of that sound, the dictionary's first: 是 in 还是 is
        shì and 候 in 时候 hòu, but 的 is de, which the dictionary has in the neutral tone. None for 儿
        said as an r, for a sound the character has no reading of, and for each character of a word
        whose syllables don't line up with its characters."""
        sylls = tones.syllables(hanzi, pinyin)
        if sylls is None:
            return [None] * len(hanzi)
        return [self._sound(ch, s) for ch, s in zip(hanzi, sylls)]

    def _sound(self, ch: str, said: py.Syllable) -> str | None:
        """The reading of the dictionary's that a character said as `said` has (sounds)."""
        if said.tone is None:  # 儿 said as an r
            return None
        base = said.base.lower()  # Zhōngguó
        base = base[:-1] if base.endswith("r") and base != "er" else base  # 点 in 一点儿
        same = []
        for r, meanings in self.char_readings(ch).items():
            try:
                s = py.split_marked(r)[0]
            except (ValueError, IndexError):
                continue
            if meanings and s.base == base:
                same.append((s.tone != said.tone, r))
        return min(same, key=lambda x: x[0])[1] if same else None

    def has_char(self, w: Word, member: str) -> bool:
        """Whether the word has a group's character (`member`, SHAPE_PREFIX), and for a group of
        characters read alike, has it in the group's reading: 知道 has 道 dào, and 地方 has no 地 de."""
        ch, reading = char_of(member)
        if ch not in w.hanzi:
            return False
        return not reading or any(c == ch and r == reading for c, r in zip(w.hanzi, self.sounds(w.hanzi, w.pinyin)))

    def _char_word(self, word_id: str) -> Word:
        """A look-alike character as a group's word (SHAPE_PREFIX): uses the reading most common
        across passed words containing it (breaking ties by dictionary order) with that reading's
        meanings (char_readings), falling back to Make Me a Hanzi's first reading and definition
        when no reading has meanings. A character of a homophone group ("char:地:de", char_of) uses
        the group's reading with non-part-of-speech meanings ("-ly" for 地 de), or the course word's
        meanings (char_meanings) when the dictionary only names a part of speech."""
        ch, said = char_of(word_id)
        readings = {r: m for r, m in self.char_readings(ch).items() if m}
        if said:
            meanings = readings.get(said, [])
            meanings = ([m for m in meanings if m not in tones.KINDS] or self.char_meanings(ch).get(said)
                        or meanings)
            return Word(word_id, ch, said, meanings[:3], None, 0, False)
        if not readings:
            info = self.char(ch)
            senses = [x.strip() for x in re.split(r"[;,]", info.definition or "") if x.strip()] if info else []
            reading = (info.pinyin or "").split(",")[0].strip() if info else ""
            return Word(word_id, ch, reading, senses[:2], None, 0, False)
        said: dict[tuple[str, int | None], int] = {}  # (syllable, tone): the words learned saying it so
        for wid in self._learned():
            hz = self.hanzi(wid)
            if ch in hz and (sylls := tones.syllables(hz, self.word(wid).pinyin)):
                for c, s in zip(hz, sylls):
                    if c == ch:  # 点 in 一点儿 is diǎnr
                        base = s.base[:-1] if s.base.endswith("r") and s.base != "er" else s.base
                        said[(base, s.tone)] = said.get((base, s.tone), 0) + 1

        def times(reading: str) -> int:
            try:
                s = py.split_marked(reading)[0]
            except (ValueError, IndexError):
                return 0
            return said.get((s.base, s.tone), 0)

        reading = max(readings, key=times)
        return Word(word_id, ch, reading, readings[reading][:3], None, 0, False)

    def family_tested(self, family: str, words: list[str], day: date) -> None:
        """A family's page was tested: its words begun then (families.py)."""
        self.db.execute("INSERT INTO family_tests(family, day, words) VALUES (?,?,?) ON CONFLICT(family)"
                        " DO UPDATE SET day=excluded.day, words=excluded.words", (family, day.isoformat(), " ".join(words)))

    def add_meaning(self, word_id: str, text: str) -> None:
        """A meaning you added to the word (added_meanings in SCHEMA)."""
        self.db.execute("INSERT OR IGNORE INTO added_meanings(word_id, text, added_on) VALUES (?,?,?)",
                        (word_id, text, self.study_day().isoformat()))
        self._words.pop(word_id, None)

    def remove_meaning(self, word_id: str, text: str) -> None:
        """Remove a user-added meaning from `added_meanings`."""
        self.db.execute("DELETE FROM added_meanings WHERE word_id=? AND text=?", (word_id, text))
        self._words.pop(word_id, None)

    def leech_ids(self, day: date, window_days: int = 30) -> set[str]:
        """Begun words with >= 3 failed lesson attempts in the last `window_days` and < 50%
        pass rate in that window."""
        since = (day - timedelta(days=window_days)).isoformat()
        rows = self.db.execute(
            "SELECT word_id, sum(CASE WHEN right=0 THEN 1 ELSE 0 END) AS fails, count(*) AS total"
            " FROM attempts WHERE day >= ? AND practice=0 AND via IS NULL AND direction <> 'similar'"
            " GROUP BY word_id HAVING fails >= 3 AND fails * 2 > total",
            (since,),
        ).fetchall()
        return {wid for wid, _fails, _total in rows}

    def uses_required(self, w: Word) -> int:
        """How many of the word's core (non-optional) uses its meaning test asks for: MIN_USES,
        then one more at each threshold in USES_AT right days of reading it, capped at the core
        uses defined in content/plain_meanings.toml (or 1 when none are written out)."""
        mem = self.memory(w.id)
        days = mem.days if mem is not None and mem.learned else 0
        return max(1, min(w.required_uses, MIN_USES + sum(days >= d for d in USES_AT)))

    def _referenced_meanings(self, glosses: list[str]) -> list[str]:
        """The plain meanings of the word a gloss like "erhua variant of 一點|一点[yi1 dian3]" points to."""
        for g in glosses:
            m = re.search(r"(?:variant of|see|abbr\.? for)\s+(?:[^\s|\[]*\|)?([\u4e00-\u9fff]+)", g)
            if not m:
                continue
            r = self.db.execute(
                "SELECT meanings FROM c.words WHERE hanzi=? ORDER BY source='hsk' DESC, ord LIMIT 1", (m.group(1),)
            ).fetchone()
            if r:
                return mn.plain(json.loads(r[0]))
        return []

    def part_answers(self, w: Word) -> list[list[str]]:
        """The answers the meaning test takes for each character of a word of two or more, as a
        word of its own, for nearly right meanings (meaning.py). Particles, suffixes and measure
        words (的, 们, 个) are left out: their meanings don't carry into the words they make."""
        if len(w.hanzi) < 2:
            return []
        out = []
        for c in dict.fromkeys(w.hanzi):
            for wid, pos in self.db.execute("SELECT id, pos FROM c.words WHERE hanzi=? AND source<>'char'", (c,)).fetchall():
                if not (pos and set(pos.split("/")) <= {"Aux", "Suffix", "M"}):
                    out.append(self.word(wid).answers())
        return out

    def char(self, ch: str) -> CharInfo | None:
        if ch not in self._chars:
            r = self.db.execute(
                "SELECT ch, pinyin, definition, decomposition, etym_type, etym_hint, semantic, phonetic, readings"
                " FROM c.chars WHERE ch=?",
                (ch,),
            ).fetchone()
            self._chars[ch] = CharInfo(*r) if r else None
        return self._chars[ch]

    def char_readings(self, ch: str) -> dict[str, list[str]]:
        """Each reading of a character with its short meanings: the course's own meanings for a
        reading the course has as a word, and the dictionary's for the rest."""
        cached = self._char_readings.get(ch)
        if cached is not None:
            return cached
        info = self.char(ch)
        out = {marked: tones.glosses(gl) for marked, gl in json.loads(info.readings or "[]")} if info else {}
        for (wid,) in self.db.execute("SELECT id FROM c.words WHERE hanzi=? AND source='hsk' ORDER BY ord", (ch,)):
            w = self.word(wid)
            try:
                sylls = py.split_marked(w.pinyin)
            except ValueError:
                continue
            kind = tones.short_gloss(w.glosses[0]) if w.glosses else ""
            own = [kind] if kind in tones.KINDS else tones.glosses(w.meanings)
            if own and len(sylls) == 1:
                marked = sylls[0].marked()
                out[marked] = tones.glosses(own + out.get(marked, []))
        self._char_readings[ch] = out
        return out

    def char_meanings(self, ch: str, most: int = 3, first: str | None = None) -> dict[str, list[str]]:
        """Each reading of a character with the meanings the etymology panel shows for it: for a
        reading the course has as a word of that one character, the word's first `most` meanings,
        which its test takes (地 de: -ly), and for the word `first` its own alone, where two words
        share the reading (喂 wèi: to feed, and hey); for the rest, the dictionary's short meanings.
        (char_readings gives a kind, "particle", for such a word instead, for the tone notes.)"""
        info = self.char(ch)
        out = {marked: tones.glosses(gl) for marked, gl in json.loads(info.readings or "[]")} if info else {}
        course: dict[str, list[str]] = {}
        ids = [wid for (wid,) in self.db.execute(
            "SELECT id FROM c.words WHERE hanzi=? AND (source='hsk' OR id=?) ORDER BY source='hsk' DESC, ord",
            (ch, first or ""))]
        own: set[str] = set()  # the reading of the word `first`, which shows its meanings alone
        for wid in sorted(ids, key=lambda wid: wid != first):
            w = self.word(wid)
            try:
                sylls = py.split_marked(w.pinyin)
            except ValueError:
                continue
            if len(sylls) == 1 and sylls[0].marked() not in own:
                if wid == first:
                    own.add(sylls[0].marked())
                course.setdefault(sylls[0].marked(), []).extend(
                    piece.strip() for m in w.meanings for piece in m.split(";") if piece.strip())
        for marked, pieces in course.items():
            out[marked] = list(dict.fromkeys(pieces))[:most]
        return out

    def char_pinyin(self, ch: str) -> str:
        """A character's own readings as the etymology panel shows them: Make Me a Hanzi's, or the
        dictionary's first if the dictionary has none of those (绩 is jì, not jī)."""
        info = self.char(ch)
        if info is None:
            return ""
        known = {self._marked(m) for m, _gl in json.loads(info.readings or "[]")}
        if known and not any(self._marked(r) in known for r in info.pinyin.split(",")):
            return json.loads(info.readings)[0][0]
        return info.pinyin

    @staticmethod
    def _marked(reading: str) -> str:
        try:
            return "".join(s.marked() for s in py.split_marked(reading))
        except ValueError:
            return reading.strip()

    def tone_notes(self, w: Word) -> list[tuple[str, str]]:
        """(character, note) for each character the word says differently from its own reading."""
        chars = set(w.hanzi)
        listed = {c: pinyin for c in chars if (pinyin := self.char_pinyin(c))}
        return tones.notes(w.hanzi, w.pinyin, listed, {c: self.char_readings(c) for c in chars})

    def tone_changes(self, w: Word) -> list[tones.Change]:
        """Each syllable the word says differently from its character's own reading, and each
        syllable of a word of two or more in the neutral tone (tones.changes)."""
        chars = set(w.hanzi)
        listed = {c: pinyin for c in chars if (pinyin := self.char_pinyin(c))}
        return tones.changes(w.hanzi, w.pinyin, listed, {c: self.char_readings(c) for c in chars})

    def record_tone(self, word_id: str, day: date, kind: str, syllable: int | None, typed: str,
                    right: bool, voice: str | None = None, choices: str | None = None) -> None:
        """An answer to a tone question (see tone_tries in SCHEMA)."""
        self.db.execute("INSERT INTO tone_tries(word_id, at, day, kind, syllable, typed, right, voice, choices)"
                        " VALUES (?,?,?,?,?,?,?,?,?)",
                        (word_id, self.now().isoformat(), day.isoformat(), kind, syllable, typed, int(right), voice,
                         choices))

    def record_course(self, unit: str, part: str, item: str, answer: str, right: bool) -> None:
        """An answer to a question of the course, or a word said in it (course_tries in SCHEMA)."""
        self.db.execute("INSERT INTO course_tries(at, day, unit, part, item, answer, right) VALUES (?,?,?,?,?,?,?)",
                        (self.now().isoformat(), self.study_day().isoformat(), unit, part, item, answer, int(right)))

    def course_marks(self, unit: str, part: str) -> list[bool]:
        """Whether each answer or word said of a course unit's part was right, the oldest first."""
        return [bool(r) for (r,) in self.db.execute(
            "SELECT right FROM course_tries WHERE unit=? AND part=? ORDER BY id", (unit, part))]

    def course_counts(self, unit: str, part: str) -> dict[str, int]:
        """How often each clip or word has come up in a course unit's part."""
        return dict(self.db.execute("SELECT item, count(*) FROM course_tries WHERE unit=? AND part=? GROUP BY item",
                                    (unit, part)))

    def last_course_unit(self) -> str | None:
        """The unit id of the most recent course try, or None if the course has never been tried."""
        row = self.db.execute("SELECT unit FROM course_tries ORDER BY id DESC LIMIT 1").fetchone()
        return row[0] if row else None

    def course_tried(self, day: date) -> bool:
        """Whether a question of the course was answered, or a word said in it, on `day`."""
        return self.db.execute("SELECT 1 FROM course_tries WHERE day=? LIMIT 1", (day.isoformat(),)).fetchone() is not None

    def course_units(self) -> list[str]:
        """The course's sound units, in its order (course.sound_units)."""
        return [u for (u,) in self.db.execute("SELECT unit FROM course_units ORDER BY ord")]

    def add_course_units(self, units: list[str]) -> None:
        with self.transaction():
            start = self.db.execute("SELECT coalesce(max(ord), -1) + 1 FROM course_units").fetchone()[0]
            self.db.executemany("INSERT OR IGNORE INTO course_units(unit, ord, added_on) VALUES (?,?,?)",
                                [(u, start + i, self.study_day().isoformat()) for i, u in enumerate(units)])

    def hearing_tries(self, first: date, last: date) -> list[tuple[str, str, bool]]:
        """The answers to tone questions on words not begun that offered all five tones (hearing.py)
        from `first` to `last`: the word, the tones given as digits, and whether they were right."""
        return [(wid, typed, bool(right)) for wid, typed, right in self.db.execute(
            "SELECT word_id, typed, right FROM tone_tries WHERE kind='hear' AND voice IS NOT NULL"
            " AND choices IS NULL AND day BETWEEN ? AND ? ORDER BY id", (first.isoformat(), last.isoformat()))]

    def contrast_tries(self) -> list[tuple[str, str, str]]:
        """Every answer to a question that offered two tones (hearing.py): the word, the tones given
        and the two offered, as digits, the oldest first."""
        return self.db.execute("SELECT word_id, typed, choices FROM tone_tries WHERE choices IS NOT NULL"
                               " ORDER BY id").fetchall()

    def tone_counts(self, day: date) -> dict[str, int]:
        """How many tone questions each word has had on `day`."""
        return dict(self.db.execute("SELECT word_id, count(*) FROM tone_tries WHERE day=? GROUP BY word_id",
                                    (day.isoformat(),)))

    def tone_mistakes(self, day: date, days: int = TONE_MISTAKE_DAYS) -> list[ToneMistake]:
        """Each syllable whose sound was typed or said right but whose tone was typed or said wrong
        in tests over the `days` study days up to `day`, in reading tests, in writing tests that
        asked for the pinyin and in speaking tests (as heard, unless the word was then accepted as
        said right), the most often wrong first and then the most recently wrong. A syllable left
        without a tone number beside others with one counts as typed in the neutral tone, as in
        the tests; a try with no tone numbers at all counts for nothing."""
        since = (day - timedelta(days=days - 1)).isoformat()
        rows = self.db.execute(
            "SELECT word_id, at, pinyin FROM attempts WHERE day BETWEEN ? AND ? AND pinyin IS NOT NULL"
            " AND pinyin != '' AND via IS NULL AND NOT (direction = 'speak' AND accepted) ORDER BY at, id",
            (since, day.isoformat()))
        found: dict[tuple[str, int], ToneMistake] = {}
        tries: dict[str, int] = {}
        for wid, at, typed in rows:
            w = self.word(wid)
            res = py.check(w.pinyin, typed, hanzi=w.hanzi)
            if not res.readable or not res.tones_given:
                continue
            tries[wid] = tries.get(wid, 0) + 1
            for i, sc in enumerate(res.syllables):
                if sc.sound_ok and sc.typed is not None and not sc.tone_ok:
                    m = found.setdefault((wid, i), ToneMistake(wid, i, sc.expected, {}, 0, 0, datetime.min))
                    tone = sc.typed.tone or py.NEUTRAL
                    m.typed[tone] = m.typed.get(tone, 0) + 1
                    m.last, m.right_since = datetime.fromisoformat(at), 0
                elif (wid, i) in found and sc.sound_ok and sc.tone_ok:
                    found[(wid, i)].right_since += 1
        for m in found.values():
            m.tries = tries[m.word_id]
        return sorted(found.values(), key=lambda m: (-m.wrong, -m.last.timestamp()))

    def strokes(self, ch: str) -> "Character | None":
        """How to write a character: its strokes in order (None if there is no stroke data)."""
        from .strokes import Character

        try:
            r = self.db.execute("SELECT outlines, medians, parts FROM c.strokes WHERE ch=?", (ch,)).fetchone()
        except sqlite3.OperationalError:  # content.sqlite built before stroke data (or its parts) existed
            try:
                r = self.db.execute("SELECT outlines, medians, NULL FROM c.strokes WHERE ch=?", (ch,)).fetchone()
            except sqlite3.OperationalError:
                return None
        if not r:
            return None
        return Character.from_data(ch, json.loads(r[0]), json.loads(r[1]), json.loads(r[2]) if r[2] else None)

    def part_note(self, ch: str) -> PartNote | None:
        """The note on a character with an unnamed part, if there is one."""
        if self._part_notes is None:
            self._part_notes = load_part_notes()
        return self._part_notes.get(ch)

    def slang(self, word_id: str) -> list[Slang]:
        if self._slang is None:
            self._slang = load_slang()
        return self._slang.get(word_id, [])

    def _rebuild_memories(self) -> None:
        """Replay every logged try through memory.py's rules, building each word's reading and
        writing memory again. A writing memory starts on the day of its first writing try, from
        its characters' if they are written well (memory.inherit). A
        reading memory the log can't account for (passed before tries were logged) is kept."""
        stored = {r[0]: self._memory(r) for r in self.db.execute(f"SELECT {self._MEMORY_COLS} FROM memory")}
        mems: dict[tuple[str, str], Memory] = {}
        earlier: dict[tuple[str, str, str], list[tuple[float, bool]]] = {}
        for wid, day, score, practice, direction in self.db.execute(
            "SELECT word_id, day, score, practice, direction FROM attempts WHERE score IS NOT NULL ORDER BY id"
        ).fetchall():
            if score is None or direction not in TABLES:
                continue
            on = date.fromisoformat(day)
            start = stored[wid].introduced_on if direction == "read" and wid in stored else on
            mem = mems.setdefault((wid, direction), Memory(wid, start, 0.0, None, 0.0))
            if direction == "write":
                others = [(self.hanzi(w), m) for (w, d), m in mems.items() if d == "write"]
                mem = mems[(wid, direction)] = inherit(mem, self.hanzi(wid), others, on)
            tries = earlier.setdefault((wid, day, direction), [])
            read_mem = mems.get((wid, "read"))
            one_try = (direction == "speak" and not mem.learned and read_mem is not None
                       and read_mem.learned and not read_mem.learned_on(on))
            update(mem, list(tries), score, on, bool(practice), lower_mark(direction), one_try=one_try)
            tries.append((score, bool(practice)))
        for (wid, direction), mem in mems.items():
            if direction == "read" and (wid not in stored or (stored[wid].learned and not mem.learned)):
                continue
            self.save_memory(mem, direction)

    _MEMORY_COLS = ("word_id, introduced_on, half_life, last_day, days,"
                    " start_day, start_half_life, start_days, start_last_day")

    def memory(self, word_id: str, direction: str = "read") -> Memory | None:
        """The word's reading, writing ("write") or speaking ("speak") memory; None for a word not
        begun. Writing and speaking start unlearned, the day of the first test that way. With
        "similar", the memory of a group of similar words (`word_id` being the group's id),
        unlearned until its first test passes."""
        if direction == "similar":
            r = self.db.execute(f"SELECT {self._MEMORY_COLS} FROM similar WHERE word_id=?", (word_id,)).fetchone()
            return self._memory(r) if r else Memory(word_id, self.study_day(), 0.0, None, 0.0)
        r = self.db.execute(f"SELECT {self._MEMORY_COLS} FROM memory WHERE word_id=?", (word_id,)).fetchone()
        if r is None or direction == "read":
            return self._memory(r) if r else None
        w = self.db.execute(f"SELECT {self._MEMORY_COLS} FROM {TABLES[direction]} WHERE word_id=?",
                            (word_id,)).fetchone()
        return self._memory(w) if w else Memory(word_id, self.study_day(), 0.0, None, 0.0)

    @staticmethod
    def _memory(r) -> Memory:
        def day(text):
            return date.fromisoformat(text) if text else None

        start = Start(day(r[5]), r[6], r[7], day(r[8])) if r[5] else None
        return Memory(r[0], date.fromisoformat(r[1]), r[2], day(r[3]), r[4], start)

    def all_memory(self, direction: str = "read") -> list[Memory]:
        """Every word begun, with its reading, writing or speaking memory, in the order they were begun."""
        if direction == "read":
            return [self._memory(r) for r in self.db.execute(f"SELECT {self._MEMORY_COLS} FROM memory ORDER BY rowid")]
        written = {r[0]: self._memory(r)
                   for r in self.db.execute(f"SELECT {self._MEMORY_COLS} FROM {TABLES[direction]}")}
        today = self.study_day()
        return [written.get(wid) or Memory(wid, today, 0.0, None, 0.0)
                for (wid,) in self.db.execute("SELECT word_id FROM memory ORDER BY rowid")]

    def save_memory(self, m: Memory, direction: str = "read") -> None:
        def text(d):
            return d.isoformat() if d else None

        st = m.start
        start = (text(st.day), st.half_life, st.days, text(st.last_day)) if st else (None, None, None, None)
        values = (m.half_life, text(m.last_day), m.days) + start
        if direction == "read":
            self.db.execute("UPDATE memory SET half_life=?, last_day=?, days=?, start_day=?, start_half_life=?,"
                            " start_days=?, start_last_day=? WHERE word_id=?", values + (m.word_id,))
        else:
            self.db.execute(
                f"INSERT INTO {TABLES[direction]}(half_life, last_day, days, start_day, start_half_life, start_days,"
                " start_last_day, word_id, introduced_on) VALUES (?,?,?,?,?,?,?,?,?)"
                " ON CONFLICT(word_id) DO UPDATE SET half_life=excluded.half_life, last_day=excluded.last_day,"
                " days=excluded.days, start_day=excluded.start_day, start_half_life=excluded.start_half_life,"
                " start_days=excluded.start_days, start_last_day=excluded.start_last_day",
                values + (m.word_id, m.introduced_on.isoformat()))

    def writable(self, word_id: str) -> bool:
        """Whether every character of the word has stroke data, so it can be written on the pad."""
        if word_id not in self._writable:
            hanzi = self.word(word_id).hanzi
            try:
                have = {r[0] for r in self.db.execute(
                    f"SELECT ch FROM c.strokes WHERE ch IN ({','.join('?' * len(hanzi))})", tuple(hanzi))}
            except sqlite3.OperationalError:  # content.sqlite built before stroke data existed
                have = set()
            self._writable[word_id] = all(c in have for c in hanzi)
        return self._writable[word_id]

    def hanzi(self, word_id: str) -> str:
        """The word's characters ("" for an id that isn't a word, such as a group of similar words')."""
        if self._hanzi is None:
            self._hanzi = dict(self.db.execute("SELECT id, hanzi FROM c.words"))
        return self._hanzi.get(word_id, "")

    def same_written(self, word_id: str) -> list[str]:
        """The other words begun that are written as this one (地 de and 地 dì, 倒 dǎo and 倒 dào), in
        course order. Entries listed twice (content/listed_twice.toml) have source='twice', so
        filtering source='hsk' already leaves them out."""
        w = self.word(word_id)
        if w is None or not w.same_hanzi:
            return []
        return [other for (other,) in self.db.execute(
            "SELECT w.id FROM memory m JOIN c.words w ON w.id = m.word_id WHERE w.hanzi=? AND w.id<>? "
            "AND w.source='hsk' ORDER BY w.ord", (w.hanzi, word_id))]

    def written_alone(self, ch: str) -> list[list[str]]:
        """The course words that are the character `ch` alone, in course order: for 下, the noun
        and verb, and the measure word."""
        if ch not in self._alone:
            self._alone[ch] = [[wid] for (wid,) in self.db.execute(
                "SELECT id FROM c.words WHERE hanzi=? AND source='hsk' ORDER BY ord", (ch,)).fetchall()]
        return self._alone[ch]

    def built_on(self, w: Word, ch: str) -> str | None:
        """Which of the course words that are `ch` alone the word `w` is built on (the first id of
        one listed twice), where the course has two or more of them: 下次 is built on the 下 of
        below and next, not on the measure word 下 (a stroke). None where it has one or none, or
        `w` has no `ch`. For a word that is `ch` alone, itself. Else, in turn: the one
        content/built_on.toml names (一下儿, the measure word); the one read as `w` reads the
        character (地点 dìdiǎn is 地 dì, not 地 de), a character `w` says without its tone
        counting as any tone; and of several read so, or none, the one taught first."""
        words = self.written_alone(ch)
        if len(words) < 2 or ch not in w.hanzi:
            return None
        own = next((g[0] for g in words if w.id in g), None)
        if own:
            return own
        if self._built is None:
            self._built = {(hanzi, self.hanzi(on)): on for on, listed in load_built_on() for hanzi in listed}
        named = self._built.get((w.hanzi, ch))
        if named:
            return next((g[0] for g in words if named in g), words[0][0])
        sylls = tones.syllables(w.hanzi, w.pinyin)
        if sylls:
            said = sylls[w.hanzi.index(ch)]
            alone = [(g[0], py.split_marked(self.word(g[0]).pinyin)[0]) for g in words]
            for wid, s in alone:
                if (s.plain, s.tone) == (said.plain, said.tone):
                    return wid
            if said.tone in (None, py.NEUTRAL):
                for wid, s in alone:
                    if s.plain == said.plain:
                        return wid
        return words[0][0]

    def other_readings(self) -> list[str]:
        """Unbegun words written the same as a begun word (such as 地 dì once 地 de is begun),
        within the HSK levels reached, in course order, so character-only tests include every
        homograph on the same page (Session._with_same_written)."""
        reached = self._level_reached()
        if reached is None:
            return []
        begun = [hanzi for (hanzi,) in self.db.execute(
            "SELECT DISTINCT w.hanzi FROM memory m JOIN c.words w ON w.id = m.word_id"
            " WHERE w.same_hanzi=1 AND w.source='hsk'")]
        out = {}
        for hanzi in begun:
            for wid, ord_ in self.db.execute(
                    "SELECT id, ord FROM c.words WHERE hanzi=? AND source='hsk' AND level<=? "
                    "AND id NOT IN (SELECT word_id FROM memory)", (hanzi, reached)):
                out.setdefault(wid, ord_)
        return sorted(out, key=out.get)

    def _level_reached(self) -> int | None:
        """The highest HSK level of a word begun, leaving out the words brought with a compound
        (companions_of), which may be from any level: 告, an HSK 7 word, with 告诉."""
        return self.db.execute("SELECT max(w.level) FROM memory m JOIN c.words w ON w.id = m.word_id"
                               " WHERE m.word_id NOT IN (SELECT word_id FROM companions)").fetchone()[0]

    def other_readings_of(self, word_id: str) -> list[str]:
        """The words not begun that are written as this one, at the HSK levels reached
        (other_readings, for one word): 地 dì for 地 de, in course order."""
        w = self.word(word_id)
        if not w.same_hanzi:
            return []
        reached = self._level_reached()
        if reached is None:
            return []
        rows = self.db.execute(
            "SELECT id FROM c.words WHERE hanzi=? AND source='hsk' AND level<=? AND id<>? "
            "AND id NOT IN (SELECT word_id FROM memory) ORDER BY ord", (w.hanzi, reached, word_id)).fetchall()
        return [wid for (wid,) in rows]

    def alone(self, ch: str) -> list[str]:
        """The words begun that are the character `ch` alone (了 le and 了 liǎo are two)."""
        return [r[0] for r in self.db.execute(
            "SELECT m.word_id FROM memory m JOIN c.words w ON w.id = m.word_id WHERE w.hanzi=?", (ch,))]

    def writing_start(self, word_id: str, day: date | None = None) -> Memory:
        """The writing memory the word's next writing try moves: its own, or for a word of two or
        more characters not yet passed in writing, that of its least well written character, if
        each is written well in other words (memory.inherit)."""
        day = day or self.study_day()
        mem = self.memory(word_id, "write")
        hanzi = self.hanzi(word_id)
        if len(hanzi) < 2 or mem.learned:
            return mem
        others = [(self.hanzi(m.word_id), m) for m in (
            self._memory(r) for r in self.db.execute(
                f"SELECT {self._MEMORY_COLS} FROM writing WHERE half_life > 0 AND last_day IS NOT NULL"))]
        return inherit(mem, hanzi, others, day)

    def introduce(self, word_id: str, day: date) -> Memory:
        self.db.execute(
            "INSERT OR IGNORE INTO memory(word_id, introduced_on) VALUES (?,?)", (word_id, day.isoformat())
        )
        self.db.execute("DELETE FROM queued_words WHERE word_id=?", (word_id,))
        return self.memory(word_id)

    def queue_word(self, word_id: str) -> bool:
        """Queue an unbegun course word to be introduced next in `next_new()`."""
        if self.memory(word_id) is not None or self.word(word_id) is None:
            return False
        self.db.execute(
            "INSERT OR IGNORE INTO queued_words(word_id, added_at) VALUES (?,?)",
            (word_id, self.now().isoformat()),
        )
        return True

    def unqueue_word(self, word_id: str) -> None:
        self.db.execute("DELETE FROM queued_words WHERE word_id=?", (word_id,))

    def is_queued(self, word_id: str) -> bool:
        return self.db.execute("SELECT 1 FROM queued_words WHERE word_id=?", (word_id,)).fetchone() is not None

    def pending_words(self) -> list[str]:
        return [
            wid for (wid,) in self.db.execute(
                "SELECT p.word_id FROM queued_words p JOIN c.words w ON w.id = p.word_id"
                " WHERE p.word_id NOT IN (SELECT word_id FROM memory)"
                " ORDER BY p.added_at, p.rowid"
            )
        ]

    def learn(self, word_id: str, day: date, half_life: float = FIRST_HALF_LIFE, days: float = 1.0,
              direction: str = "read") -> None:
        """Mark a word as passed on `day`, reading or writing (for tests and tools)."""
        with self.transaction():
            self.introduce(word_id, day)
            self.save_memory(Memory(word_id, day, half_life, day, days), direction)

    def introduced_on(self, day: date) -> list[str]:
        return [r[0] for r in self.db.execute(
            "SELECT word_id FROM memory WHERE introduced_on=?", (day.isoformat(),))]

    def record_attempt(
        self,
        word_id: str,
        day: date,
        score: float,
        pinyin: str | None = None,
        pinyin_ok: bool = False,
        meaning: str | None = None,
        meaning_ok: float = 0.0,  # 1 right, ½ nearly right (stored as 0.5), 0 wrong
        accepted: bool = False,
        duration_ms: int | None = None,
        practice: bool = False,
        direction: str = "read",
        via: str | None = None,  # the longer word whose test wrote this word's character (Session._credit)
        chars: tuple[tuple[str, float], ...] = (),  # a writing try's characters, each with its own stroke score
    ) -> None:
        self.db.execute(
            "INSERT INTO attempts(word_id, at, day, pinyin, pinyin_ok, meaning, meaning_ok, accepted, right,"
            " duration_ms, score, practice, direction, via, chars) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (word_id, self.now().isoformat(), day.isoformat(), pinyin, int(pinyin_ok), meaning,
             float(meaning_ok), int(accepted), int(right(score, lower_mark(direction))), duration_ms, score,
             int(practice), direction,
             via,
             json.dumps([[ch, round(float(s), 4)] for ch, s in chars], ensure_ascii=False) if chars else None),
        )

    def last_attempt(self, word_id: str, day: date, direction: str = "read") -> int | None:
        """The id of the word's latest try of its own on `day` in one direction (not one counted for it
        from a sentence or a longer word)."""
        r = self.db.execute("SELECT max(id) FROM attempts WHERE word_id=? AND day=? AND direction=? AND via IS NULL",
                            (word_id, day.isoformat(), direction)).fetchone()
        return r[0] if r else None

    def last_typed(self, word_id: str, day: date, direction: str = "read") -> TypedTry | None:
        """What the word's latest try of its own on `day` in one direction (last_attempt) typed, its
        meaning's mark, and whether it was right. For a writing try not right, each character's own
        score in the latest try since the word's last right one that wrote it, by the worse where the
        word has it twice (谢谢): a character filled in on a re-test is not written in it, and keeps
        the score it had (LessonWindow._fill_in_right)."""
        rows = self.db.execute(
            "SELECT pinyin, meaning, meaning_ok, right, chars FROM attempts"
            " WHERE word_id=? AND day=? AND direction=? AND via IS NULL ORDER BY id DESC",
            (word_id, day.isoformat(), direction)).fetchall()
        if not rows:
            return None
        pinyin, meaning, meaning_ok, was_right, _ = rows[0]
        chars: dict[str, float] = {}
        for _, _, _, right_then, written in rows:
            if right_then:
                break
            worst: dict[str, float] = {}
            for ch, score in json.loads(written) if written else []:
                worst[ch] = min(float(score), worst.get(ch, 1.0))
            for ch, score in worst.items():
                chars.setdefault(ch, score)
        return TypedTry(pinyin or "", meaning or "", float(meaning_ok), bool(was_right), chars)

    def regrade_attempt(self, attempt_id: int, score: float, meaning_ok: float, accepted: bool) -> None:
        """A try on record counted again, its meaning accepted on a page looked back at
        (Session.regrade)."""
        with self.transaction():
            (direction,) = self.db.execute("SELECT direction FROM attempts WHERE id=?", (attempt_id,)).fetchone()
            self.db.execute("UPDATE attempts SET score=?, meaning_ok=?, accepted=?, right=? WHERE id=?",
                            (score, float(meaning_ok), int(accepted), int(right(score, lower_mark(direction))),
                             attempt_id))

    def character_scores(self, ch: str) -> list[tuple[date, str, float]]:
        """Each time the character was written in a writing test, in a word of its own or a longer
        one, the latest first: (day, the word tested, the character's own stroke score). A
        character a word has twice (谢谢) is there once for each."""
        out = []
        for day, wid, chars in self.db.execute(
                "SELECT day, word_id, chars FROM attempts WHERE direction='write' AND via IS NULL"
                " AND chars LIKE ? ORDER BY id DESC", (f'%"{ch}"%',)):
            out += [(date.fromisoformat(day), wid, float(score)) for c, score in json.loads(chars) if c == ch]
        return out

    def record_written(self, ch: str, day: date) -> None:
        """A character written in full on the pad without a stroke shown."""
        self.db.execute("INSERT OR IGNORE INTO written(ch, day) VALUES (?,?)", (ch, day.isoformat()))

    def tested_days(self, word_id: str, direction: str = "read") -> int:
        """On how many days the word was tested in one direction, in lessons or practice."""
        return self.db.execute("SELECT COUNT(DISTINCT day) FROM attempts WHERE word_id=? AND direction=?",
                               (word_id, direction)).fetchone()[0]

    def score_range(self, mem: Memory, direction: str = "read", day: date | None = None) -> tuple[float, float]:
        """The lowest and highest the memory's score may be (Memory.bounds), today or on `day`."""
        return mem.bounds(day or self.study_day(), self.tested_days(mem.word_id, direction))

    def written_days(self, ch: str) -> int:
        """On how many days the character was written in full without a stroke shown."""
        return self.db.execute("SELECT COUNT(*) FROM written WHERE ch=?", (ch,)).fetchone()[0]

    def record_whole_miss(self, ch: str, day: date) -> None:
        """A character drawn whole on the pad (drawing.py) and not written right."""
        self.db.execute("INSERT OR REPLACE INTO whole_misses(ch, day) VALUES (?,?)", (ch, day.isoformat()))

    def written_reliably(self, ch: str, days: int) -> bool:
        """Whether the character has been written in full without a stroke shown on `days` days, and,
        if it was since drawn whole and not written right, on a day after the last such day."""
        n, last = self.db.execute("SELECT COUNT(*), MAX(day) FROM written WHERE ch=?", (ch,)).fetchone()
        miss = self.db.execute("SELECT day FROM whole_misses WHERE ch=?", (ch,)).fetchone()
        return n >= days and (miss is None or last > miss[0])

    def attempts(self, word_id: str, day: date, practice: bool = False, direction: str = "read") -> list[float]:
        """The score (0 to 1) of each try at the word on `day` in one direction, in order:
        the lesson's tries, or with `practice` the practice rounds'."""
        return [r[0] for r in self.db.execute(
            "SELECT score FROM attempts WHERE word_id=? AND day=? AND practice=? AND direction=? ORDER BY id",
            (word_id, day.isoformat(), int(practice), direction))]

    def tries(self, word_id: str, day: date, direction: str = "read") -> list[tuple[float, bool]]:
        """(score, practice) of each try at the word on `day` in one direction, lesson and
        practice, in order."""
        return [(r[0], bool(r[1])) for r in self.db.execute(
            "SELECT score, practice FROM attempts WHERE word_id=? AND day=? AND direction=? ORDER BY id",
            (word_id, day.isoformat(), direction))]

    def tried(self, word_id: str, day: date, direction: str = "read") -> bool:
        """Whether the word has had a test of its own in this direction on `day`, lesson or
        practice: not a try counted for it from a sentence or from a longer word (`via`)."""
        return self.db.execute(
            "SELECT 1 FROM attempts WHERE word_id=? AND day=? AND direction=? AND via IS NULL LIMIT 1",
            (word_id, day.isoformat(), direction)).fetchone() is not None

    def reading_times(self, word_id: str, day: date) -> list[tuple[datetime, float]]:
        """(when, score) of each reading try at the word on `day`, lesson and practice, in order."""
        return [(datetime.fromisoformat(at), score) for at, score in self.db.execute(
            "SELECT at, score FROM attempts WHERE word_id=? AND day=? AND direction='read' ORDER BY id",
            (word_id, day.isoformat()))]

    def try_counts(self, day: date, direction: str = "read") -> dict[str, int]:
        """How many tries each word has had on `day` in one direction, lesson and practice."""
        return dict(self.db.execute(
            "SELECT word_id, count(*) FROM attempts WHERE day=? AND direction=? GROUP BY word_id",
            (day.isoformat(), direction)))

    def follow_ups(self, day: date) -> list[tuple[str, datetime]]:
        """(word, when) for each word first passed on `day` that is to be read again before the
        day ends (memory.follow_up), soonest first."""
        end = self.day_end(day)
        out = []
        for m in self.all_memory():
            if m.learned_on(day):
                at = follow_up(self.reading_times(m.word_id, day))
                if at is not None and at < end:
                    out.append((m.word_id, at))
        return sorted(out, key=lambda f: f[1])

    def follow_ups_due(self, day: date) -> list[str]:
        """The words learned on `day` that are due to be read again now, the longest due first."""
        now = self.now()
        return [wid for wid, at in self.follow_ups(day) if at <= now]

    def writing_counts(self, reading: Memory) -> bool:
        """Whether the word's writing memory counts yet: once it has been passed by reading, if
        it can be written."""
        return reading.learned and self.writable(reading.word_id)

    def speakable(self, word_id: str) -> bool:
        """Whether the speech model has labels for every sound of the word (excluding hm/ng/m/n
        and standalone single-syllable neutral particles such as 的/了/吗, which have no pitch
        anchor in isolation and are tested inside multi-syllable words instead)."""
        if word_id not in self._speakable:
            sounds = phones.word_sounds(self.word(word_id).pinyin)
            self._speakable[word_id] = sounds is not None and not (len(sounds) == 1 and sounds[0].tone == py.NEUTRAL)
        return self._speakable[word_id]

    def speaking_counts(self, reading: Memory) -> bool:
        """Whether the word's speaking memory counts yet: once it has been passed by reading, if
        it can be judged when said."""
        return reading.learned and self.speakable(reading.word_id)

    def due(self, day: date, writing: bool = False, speaking: bool = False,
            backfill: int | None = None, backlog_goal: int | None = None) -> list[tuple[str, str]]:
        """(word, direction) of each test due on `day`: reading for a word not yet passed or with a
        reading score under the threshold, and, when `writing` or `speaking` is possible, writing
        or speaking likewise. When `backfill` is set, unlearned writing/speaking words whose
        reading was learned on an earlier day are drip-introduced at most `backfill` per direction
        per day (highest reading consolidation first); if `backlog_goal` is also given and existing
        learned due words exceed `2 * backlog_goal`, new backfill pauses until the backlog shrinks."""
        reading = self.all_memory()
        out = [(m.word_id, "read") for m in reading if m.due(day)]
        eff_backfill = backfill
        if backfill is not None and backlog_goal is not None:
            learned_due = {m.word_id for m in reading if m.learned and m.due(day)}
            for enabled, direction, counts in (
                (writing, "write", self.writing_counts),
                (speaking, "speak", self.speaking_counts),
            ):
                if enabled:
                    mems_check = {m.word_id: m for m in self.all_memory(direction)}
                    learned_due |= {
                        m.word_id for m in reading
                        if counts(m) and mems_check[m.word_id].learned and mems_check[m.word_id].due(day)
                    }
            if len(learned_due) > 2 * backlog_goal:
                eff_backfill = 0
            elif len(learned_due) > backlog_goal:
                eff_backfill = min(1, backfill)
        for enabled, direction, counts in (
            (writing, "write", self.writing_counts),
            (speaking, "speak", self.speaking_counts),
        ):
            if not enabled:
                continue
            mems = {m.word_id: m for m in self.all_memory(direction)}
            if eff_backfill is None:
                out += [(m.word_id, direction) for m in reading
                        if counts(m) and mems[m.word_id].due(day)]
                continue
            tried_today = {
                wid for (wid,) in self.db.execute(
                    "SELECT DISTINCT word_id FROM attempts WHERE day=? AND direction=? AND via IS NULL",
                    (day.isoformat(), direction),
                )
            }
            # Count previously-read words whose backfill in this direction started today (tried or passed).
            started_backfill = sum(
                1 for m in reading
                if counts(m) and not m.learned_on(day) and (
                    mems[m.word_id].learned_on(day)
                    or (not mems[m.word_id].learned and m.word_id in tried_today)
                )
            )
            pending: list[tuple[float, str]] = []
            for m in reading:
                if not counts(m):
                    continue
                md = mems[m.word_id]
                if not md.due(day):
                    continue
                if md.learned or m.learned_on(day) or m.word_id in tried_today:
                    out.append((m.word_id, direction))
                else:
                    pending.append((-m.consolidation, m.word_id))
            room = max(0, eff_backfill - started_backfill)
            if room and pending:
                pending.sort()
                out += [(wid, direction) for _, wid in pending[:room]]
        return out

    def clear_from(self, word_id: str, shown: str, meanings: list[str] | None = None) -> bool:
        """Whether a test showing only the word's pinyin ("pinyin") or only its meanings ("meaning")
        leaves no doubt which word it means: no other word begun, written with other characters,
        has the same pinyin, or fits every one of the meanings, or of the `meanings` given where the
        test shows only those (a label shortened on the pad, LessonWindow._pad_label). A word with no
        English meaning to check is never clear, since the test asks for its meaning or shows it."""
        w = self.word(word_id)
        senses = mn.senses(w.meanings if meanings is None else meanings)
        if not senses or not mn.senses(w.answers()):
            return False
        others = [o for o in (self.word(m.word_id) for m in self.all_memory()) if o.hanzi != w.hanzi]
        if shown == "pinyin":
            sound = py.to_numbered(w.pinyin).lower().replace(" ", "")
            return all(py.to_numbered(o.pinyin).lower().replace(" ", "") != sound for o in others)
        needed = {x for s in senses for x in mn.words(s)}
        for o in others:
            answers = o.answers()
            if needed & {x for a in answers for x in mn.words(a)} and all(mn.check(answers, s) for s in senses):
                return False
        return True

    # ------------------------------------------------------------ similar words
    def families(self, w: Word) -> list[tuple[str, list[Word]]]:
        """For each distinct character of `w`, return up to FAMILY_MOST other begun words containing
        it in course order, omitting characters not in any other begun word. Shown on a new word's
        page to link characters to words already seen. Where the character alone has multiple course
        entries, only words built on the same entry (built_on) are listed so unrelated homographs
        do not mix. Other words written identically appear separately under `same_written`."""
        begun = self.db.execute(
            "SELECT w.id, w.hanzi FROM memory m JOIN c.words w ON w.id = m.word_id WHERE w.id != ? ORDER BY w.ord",
            (w.id,)).fetchall()
        out = []
        for ch in dict.fromkeys(w.hanzi):
            mine = self.built_on(w, ch)
            ids = [wid for wid, hz in begun
                   if ch in hz and (mine is None or self.built_on(self.word(wid), ch) == mine)][:FAMILY_MOST]
            if ids:
                out.append((ch, [self.word(wid) for wid in ids]))
        return out

    def similar_groups(self) -> list[SimilarGroup]:
        """The groups of similar words, then the groups of look-alike characters, then the pairs of
        characters mixed up (mixup_group), then the groups of characters read alike (_sound_groups),
        which change as words are learned."""
        learned = self._learned()
        if self._similar is None or learned != self._similar_learned:
            if self._fixed is None:
                self._fixed = load_similar() + load_lookalikes()
            sounds = self._sound_groups(self._fixed)
            self._similar = self._fixed + self._mixup_groups(self._fixed + sounds) + sounds
            self._similar_learned = learned
        return self._similar

    def _sound_groups(self, fixed: list[SimilarGroup]) -> list[SimilarGroup]:
        """The characters of the words passed by reading that are read alike, the same sound in the
        same tone as the dictionary has them (sounds: 道 in 知道 is dào, as 到 is), each group of them
        a group of look-alikes whose words are the characters in that reading ("char:道:dào"). A
        reading with more than SOUND_MOST characters makes groups of SOUND_MOST in the order you began
        them ("sound-shi4", "sound-shi4-2"), and a character a group's page has taught stays in that
        group. A group whose characters are all in one group of content/lookalikes.toml is left out,
        since that group teaches them (做 and 作). The groups whose characters are in the most of the
        words come first."""
        found: dict[tuple[str, int | None], dict[str, tuple[str, set[str]]]] = {}  # sound: {character: (reading, words)}
        for wid, hanzi, pinyin in self.db.execute(
                "SELECT m.word_id, w.hanzi, w.pinyin FROM memory m JOIN c.words w ON w.id = m.word_id"
                " WHERE m.half_life > 0 AND m.last_day IS NOT NULL ORDER BY m.introduced_on, w.ord").fetchall():
            for ch, reading in zip(hanzi, self.sounds(hanzi, pinyin)):
                if reading:
                    s = py.split_marked(reading)[0]
                    found.setdefault((s.base, s.tone), {}).setdefault(ch, (reading, set()))[1].add(wid)
        taught = dict(self.db.execute("SELECT word_id, words FROM similar WHERE word_id LIKE ? AND words != ''",
                                      (SOUND_PREFIX + "%",)).fetchall())
        fixed_sets = [set(g.chars) for g in fixed if g.kind == "shape"]
        out = []
        for (base, tone), chars in found.items():
            if len(chars) < 2:
                continue
            name = f"{SOUND_PREFIX}{base}{tone}"
            member = {ch: f"{SHAPE_PREFIX}{ch}:{reading}" for ch, (reading, _words) in chars.items()}
            of = {m: ch for ch, m in member.items()}
            slots: dict[str, list[str]] = {}  # each group's characters
            placed: set[str] = set()
            for gid, words in taught.items():
                if gid == name or gid.startswith(name + "-"):
                    chosen = []
                    for m in words.split():
                        ch = of.get(m)
                        if ch and ch not in placed:
                            chosen.append(ch)
                            placed.add(ch)
                    slots[gid] = chosen
            for ch in chars:
                if ch not in placed:
                    k = 1
                    while len(slots.setdefault(f"{name}-{k}" if k > 1 else name, [])) >= SOUND_MOST:
                        k += 1
                    slots[f"{name}-{k}" if k > 1 else name].append(ch)
                    placed.add(ch)
            for gid, chs in slots.items():
                chs_set = set(chs)
                if len(chs) < 2 or any(chs_set <= fs for fs in fixed_sets):
                    continue
                words = set().union(*(chars[ch][1] for ch in chs))
                out.append((-len(words), len(out), SimilarGroup(gid, chars[chs[0]][0], [member[ch] for ch in chs],
                                                                {}, [], "shape", "".join(chs))))
        return [g for _n, _i, g in sorted(out)]

    def _mixup_groups(self, existing: list[SimilarGroup]) -> list[SimilarGroup]:
        """Each pair of characters mixed up that no group of content/lookalikes.toml or
        _sound_groups has both of, as a group of look-alikes of its own, with no notes."""
        covered = [set(g.chars) for g in existing if g.kind == "shape"]
        out = []
        for (chars,) in self.db.execute("SELECT chars FROM mixups ORDER BY first_day, chars"):
            if not any(set(chars) <= fs for fs in covered):
                out.append(SimilarGroup(MIXUP_PREFIX + chars, " ".join(chars), [SHAPE_PREFIX + c for c in chars],
                                        {}, [], "shape", chars))
        return out

    def mixup_group(self, asked: str, written: str, day: date) -> str:
        """Record that `written` was written in a writing test where `asked` was asked for, and give
        the group of look-alikes that teaches and tests the two: a group of content/lookalikes.toml
        that has both, or else a group of characters read alike that has both (在 and 再:
        _sound_groups), or else the pair's own (MIXUP_PREFIX), the one asked for the first time
        first (Session._mixups_after)."""
        with self.transaction():
            row = self.db.execute("SELECT chars FROM mixups WHERE chars IN (?, ?)",
                                  (asked + written, written + asked)).fetchone()
            if row is None:
                self.db.execute("INSERT INTO mixups(chars, first_day, last_day, times) VALUES (?,?,?,1)",
                                (asked + written, day.isoformat(), day.isoformat()))
                self._similar = None
            else:
                self.db.execute("UPDATE mixups SET last_day=?, times=times+1 WHERE chars=?", (day.isoformat(), row[0]))
        chars = row[0] if row else asked + written
        return next((g.id for g in self.similar_groups() if g.kind == "shape" and {asked, written} <= set(g.chars)
                     and not g.id.startswith(MIXUP_PREFIX)), MIXUP_PREFIX + chars)

    def mixup_recurring(self, group_id: str) -> bool:
        """Whether a `mixup-*` group warrants recurring SRS tests: either the pair was mixed up at
        least twice, or their stroke counts are close (difference <= 3). A one-off slip between
        structurally unrelated characters gets a side-by-side reminder page without creating a
        permanent recurring track."""
        if not group_id.startswith(MIXUP_PREFIX):
            return True
        chars = group_id[len(MIXUP_PREFIX):]
        row = self.db.execute("SELECT times FROM mixups WHERE chars=?", (chars,)).fetchone()
        if row is None:
            return False
        if row[0] >= 2:
            return True
        if len(chars) == 2:
            a, b = self.strokes(chars[0]), self.strokes(chars[1])
            if a is not None and b is not None:
                return abs(len(a.medians) - len(b.medians)) <= 3
        return False

    def mixed_up(self, group: SimilarGroup) -> bool:
        """Whether two of a look-alike group's characters were mixed up in a writing test
        (mixup_group), so that its test is written on the pad (LessonWindow.render_similar_test)."""
        if group.kind != "shape":
            return False
        return any(set(pair) <= set(group.chars) for (pair,) in self.db.execute("SELECT chars FROM mixups"))

    def learned_chars(self) -> set[str]:
        """The characters of the words passed by reading."""
        return set("".join(self.hanzi(w) for w in self._learned()))

    def similar_group(self, group_id: str) -> SimilarGroup:
        """A group; for look-alike characters, with its examples made from the words learned now
        (shape_examples)."""
        g = next(g for g in self.similar_groups() if g.id == group_id)
        return dataclasses.replace(g, examples=self.shape_examples(g), _examples_loaded=True) if g.kind == "shape" else g

    def _members(self, g: SimilarGroup, learned: set[str]) -> list[str]:
        """A group's words that are learned, in its order; of look-alike characters, those in a
        word learned."""
        if g.kind != "shape":
            return [w for w in g.words if w in learned]
        chars = set("".join(self.hanzi(w) for w in learned))
        return [w for w, c in zip(g.words, g.chars) if c in chars]

    def shape_examples(self, g: SimilarGroup) -> list[Example]:
        """For each character of a look-alike group, up to SHAPE_EXAMPLES words that have it once,
        as examples with that character's place as the gap: the words learned first, then the
        course's, in course order. A word that would be another course word with another of the
        group's characters in its place (人口, 入口) is left out, and so is one that would be
        another word of the dictionary with the same reading (做法, 作法: tools/build_twins.py),
        because its gap would have two right answers; as is a word of one character and one that
        holds a word already taken or is held in it (大学生, 大学). For a group of characters read
        alike, only words that have the character in the group's reading (not 目的, mùdì, for 的
        de), the dictionary's words read the same checked against its characters alone (其他 and
        其它: sound_twins); a character in no such word of two characters or more is asked for as
        the word it is by itself (地 de, and 她, since 她们 is left out beside 他们). A character of
        any other group that is in no word learned of two characters or more has the word it is
        by itself as well, if that word is learned (很)."""
        learned = self._learned()
        if self._hsk_rows is None:
            self._hsk_rows = self.db.execute(
                "SELECT id, hanzi, pinyin FROM c.words WHERE source='hsk' ORDER BY ord").fetchall()
            self._course_hanzi = {hz for _, hz, _ in self._hsk_rows}
            by_ch: dict[str, list[tuple[str, str, str]]] = {}
            for row in self._hsk_rows:
                for c in set(row[1]):
                    by_ch.setdefault(c, []).append(row)
            self._hsk_by_char = by_ch
        course = self._course_hanzi
        twins, sound_twins = self._twins(), self._sound_twins()
        out = []
        for member, ch in zip(g.words, g.chars):
            said = char_of(member)[1]  # the group's reading, for a group read alike
            others = [o for o in g.chars if o != ch]
            ch_rows = self._hsk_by_char.get(ch, ())
            ordered = [r for r in ch_rows if r[0] in learned] + [r for r in ch_rows if r[0] not in learned]
            found = []
            for wid, hz, pin in ordered:
                if len(found) == SHAPE_EXAMPLES:
                    break
                if len(hz) < 2 or hz.count(ch) != 1 or any(hz.replace(ch, o) in course for o in others):
                    continue
                if said:
                    if any((hz, ch, o) in sound_twins for o in others):
                        continue
                elif any((hz, ch, o) in twins for o in others) or (hz, ch, "") in twins:
                    continue
                if any(e.parts()[0] + ch + e.parts()[2] in hz or hz in e.parts()[0] + ch + e.parts()[2] for e in found):
                    continue  # 大学生 after 大学: the same use of the character again
                if "," in pin:
                    continue
                sylls = tones.syllables(hz, pin)
                if sylls is None:
                    continue
                k = hz.index(ch)
                if sylls[k].tone is None:  # final 儿 said as an erhua r
                    continue
                if said and self._sound(ch, sylls[k]) != said:
                    continue
                marked = [s.marked() if s.tone is not None else "" for s in sylls]
                before_p = ""
                for m_s in marked[:k]:
                    before_p = join_pinyin(before_p, m_s) if m_s else before_p
                after_p = ""
                for m_s in marked[k + 1 :]:
                    after_p = join_pinyin(after_p, m_s) if m_s else after_p
                zh = f"{hz[:k]}[{ch}]{hz[k + 1:]}"
                reading = f"{before_p}[{marked[k]}]{after_p}"
                found.append(Example(zh, reading, (self.word(wid).meanings or [""])[0], wid))
            if said and not found and (alone := self.word_of(ch, said)):
                found.append(Example(f"[{ch}]", f"[{said}]", (self.word(alone).meanings or [""])[0], alone))
            elif not said and not any(e.word in learned for e in found):
                # When not learned in any longer word, fall back to the standalone learned word so
                # the test does not ask for a character inside an unlearned compound.
                for wid, hz, pin in ch_rows:
                    if hz == ch and wid in learned and (meanings := self.word(wid).meanings):
                        found.append(Example(f"[{ch}]", f"[{pin}]", meanings[0], wid))
                        break
            out += found
        return out

    def _twins(self) -> set[tuple[str, str, str]]:
        """(word, character, other) for each course word that is another word of the dictionary,
        read the same, with look-alike `other` in place of `character` (tools/build_twins.py)."""
        if self._twin_words is None:
            try:
                self._twin_words = set(self.db.execute("SELECT hanzi, ch, other FROM c.twins").fetchall())
            except sqlite3.OperationalError:
                try:
                    self._twin_words = {(h, c, "") for h, c in self.db.execute("SELECT hanzi, ch FROM c.twins").fetchall()}
                except sqlite3.OperationalError:
                    self._twin_words = set()
        return self._twin_words

    def _sound_twins(self) -> set[tuple[str, str, str]]:
        """(word, character, other) for each course word that is another word of the dictionary, read
        the same, with `other` in the character's place (tools/build_twins.py): (其他, 他, 它)."""
        if self._sound_twin_words is None:
            try:
                self._sound_twin_words = set(self.db.execute("SELECT hanzi, ch, other FROM c.sound_twins").fetchall())
            except sqlite3.OperationalError:  # a content database built before the table was
                self._sound_twin_words = set()
        return self._sound_twin_words

    def _learned(self) -> set[str]:
        """Words passed by reading."""
        return {r[0] for r in self.db.execute(
            "SELECT word_id FROM memory WHERE half_life > 0 AND last_day IS NOT NULL")}

    def similar_words(self, group_id: str) -> list[str]:
        """The group's words learned so far, in the group's order; of look-alike characters, those
        in a word learned."""
        return self._members(next(g for g in self.similar_groups() if g.id == group_id), self._learned())

    def similar_to(self, word_id: str) -> list[tuple[SimilarGroup, list[str]]]:
        """Each group the word belongs to in which another word is learned, with the word and the
        group's other learned words, in the group's order."""
        learned = self._learned() | {word_id}
        out = []
        for g in self.similar_groups():
            if g.kind == "meaning" and word_id in g.words:
                ids = [w for w in g.words if w in learned]
                if len(ids) > 1:
                    out.append((g, ids))
        return out

    def taught(self, group_id: str) -> list[str]:
        """The words the group's page last taught; [] for a group not taught yet."""
        r = self.db.execute("SELECT words FROM similar WHERE word_id=?", (group_id,)).fetchone()
        return r[0].split() if r and r[0] else []

    def teach(self, group_id: str, words: list[str], day: date) -> None:
        """Record that the group's page has taught these words."""
        self.db.execute(
            "INSERT INTO similar(word_id, introduced_on, words) VALUES (?,?,?)"
            " ON CONFLICT(word_id) DO UPDATE SET words=excluded.words", (group_id, day.isoformat(), " ".join(words)))

    def _group_has_gaps(self, g: SimilarGroup, learned: set[str], ids: list[str]) -> bool:
        """Whether the group actually has at least one testable gap for the words learned."""
        lkey = hash(frozenset(learned))
        if lkey != self._gaps_learned_key:
            self._gaps_cache.clear()
            self._gaps_learned_key = lkey
        ckey = (g.id, hash(tuple(ids)))
        if ckey in self._gaps_cache:
            return self._gaps_cache[ckey]
        hanzi = {self.word(w).hanzi: w for w in ids}
        examples = self.shape_examples(g) if g.kind == "shape" else g.examples
        if not examples:
            self._gaps_cache[ckey] = False
            return False
        if g.kind != "shape":
            ok = any(any(h in hanzi for h in ex.parts()[1]) for ex in examples)
            self._gaps_cache[ckey] = ok
            return ok
        known = set("".join(self.hanzi(w) for w in learned))
        for ex in examples:
            fits = [hanzi[h] for h in ex.parts()[1] if h in hanzi]
            if not fits:
                continue
            if ex.word and ex.word in learned:
                self._gaps_cache[ckey] = True
                return True
            if ex.en and set(ex.filled(ex.parts()[1][0])[0]) <= known:
                self._gaps_cache[ckey] = True
                return True
        self._gaps_cache[ckey] = False
        return False

    def due_similar(self, day: date) -> list[str]:
        """Groups of similar words to teach or test on `day`, of those with two or more words
        learned: each group taught before whose test is due or whose page has not taught all its
        learned words (one joined it since), then up to NEW_SIMILAR a day not taught before, in
        the order of content/similar.toml, and likewise up to NEW_SHAPES groups of look-alike
        characters and NEW_SOUNDS of characters read alike (NEW_GROUPS). A group without testable
        gaps has no test, only its page. A pair of characters mixed up is taught when it is mixed up
        (Session._mixups_after), so it is never new here and takes no room from the others."""
        learned = self._learned()
        rows = {r[0]: r for r in self.db.execute(f"SELECT {self._MEMORY_COLS}, words FROM similar")}
        kind = {g.id: "sound" if g.id.startswith(SOUND_PREFIX) else g.kind for g in self.similar_groups()}
        taught_today = dict.fromkeys(NEW_GROUPS, 0)
        for r in rows.values():
            if r[1] == day.isoformat() and r[0] in kind and not r[0].startswith(MIXUP_PREFIX):
                taught_today[kind[r[0]]] += 1
        due, new = [], {k: [] for k in NEW_GROUPS}
        for g in self.similar_groups():
            ids = self._members(g, learned)
            if len(ids) < 2:
                continue
            r = rows.get(g.id)
            if r is None or not r[9]:
                if not g.id.startswith(MIXUP_PREFIX):
                    new[kind[g.id]].append(g.id)
            else:
                if g.id.startswith(MIXUP_PREFIX):
                    mem = self._memory(r)
                    if not self.mixup_recurring(g.id) or (mem.learned and mem.days >= MIXUP_RETIRE_DAYS):
                        continue
                if r[9].split() != ids or (g.testable and self._memory(r).due(day) and self._group_has_gaps(g, learned, ids)):
                    due.append(g.id)
        return due + [g for k, most in NEW_GROUPS.items() for g in new[k][:max(0, most - taught_today[k])]]

    def due_ids(self, day: date, writing: bool = False, speaking: bool = False) -> list[str]:
        """Words with a test due on `day`, in any direction."""
        return list(dict.fromkeys(wid for wid, _ in self.due(day, writing, speaking)))

    def first_tries(self, day: date) -> tuple[int, int]:
        """(words right on the first try, words tried) on `day`."""
        first: dict[str, int] = {}
        for wid, right in self.db.execute(
            "SELECT word_id, right FROM attempts WHERE day=? AND practice=0 AND direction<>'similar' ORDER BY id",
            (day.isoformat(),)
        ):
            first.setdefault(wid, right)
        return sum(first.values()), len(first)

    def most_urgent(self, day: date, ways: dict[str, list[str]], groups: list[str],
                    n: int) -> tuple[list[str], list[str]]:
        """Select up to `n` items from due words (`ways`) and due similar groups (`groups`).
        Caps similar groups to MAX_SIMILAR_PER_ROUND when words are waiting so comparisons never
        crowd out vocabulary reviews. During a backlog (> n items), fills ~70% of word slots with
        the highest-retrievability due words (score >= 0.35, descending, keeping yesterday's
        1-day reviews on schedule and rescuing words before they lapse) and ~30% with the deepest
        overdue words (score < 0.35, ascending)."""
        if n <= 0:
            return [], []
        dirs = {d for ds in ways.values() for d in ds}
        mems: dict[str, dict[str, Memory]] = {}
        for d in dirs:
            mems[d] = {r[0]: self._memory(r) for r in self.db.execute(f"SELECT {self._MEMORY_COLS} FROM {TABLES[d]}")}
        if groups:
            mems["similar"] = {r[0]: self._memory(r) for r in self.db.execute(f"SELECT {self._MEMORY_COLS} FROM similar")}

        def word_score(ref: str) -> float:
            return min((mems[d][ref].score(day) if ref in mems[d] else 0.0) for d in ways[ref])

        def group_score(ref: str) -> float:
            m = mems["similar"].get(ref)
            return m.score(day) if m else 0.0

        sorted_groups = sorted(groups, key=group_score)
        if not ways:
            return [], sorted_groups[:n]
        if len(ways) + len(sorted_groups) <= n:
            return list(ways), sorted_groups[:MAX_SIMILAR_PER_ROUND]

        group_cap = min(1 if len(ways) > n else MAX_SIMILAR_PER_ROUND, len(sorted_groups), n)
        chosen_groups = sorted_groups[:group_cap]
        word_slots = max(0, n - len(chosen_groups))
        scored = [(word_score(w), w) for w in ways]
        rescuable = sorted([(sc, w) for sc, w in scored if sc >= 0.35], key=lambda x: -x[0])
        deep = sorted([(sc, w) for sc, w in scored if sc < 0.35], key=lambda x: x[0])
        rescue_quota = round(word_slots * 0.70)
        picked_rescue = [w for _, w in rescuable[:rescue_quota]]
        deep_slots = word_slots - len(picked_rescue)
        picked_deep = [w for _, w in deep[:deep_slots]]
        picked_words = picked_rescue + picked_deep
        if len(picked_words) < word_slots:
            extra = [w for _, w in rescuable[len(picked_rescue):]]
            picked_words += extra[: word_slots - len(picked_words)]
        return picked_words, chosen_groups

    def round_words(self, day: date, since: datetime | None = None) -> set[str]:
        """The words and groups of similar words tested in rounds on `day`, or only from `since` on
        (the day's round that has come back counts those tested since it did): not counting tests
        that read a word again by the clock or fill a gap, nor a character credited from a longer
        word written (practice tries)."""
        sql = "SELECT DISTINCT word_id FROM attempts WHERE day=? AND practice=0"
        if since is None:
            return {r[0] for r in self.db.execute(sql, (day.isoformat(),))}
        return {r[0] for r in self.db.execute(sql + " AND at>=?", (day.isoformat(), since.isoformat()))}

    def passed_on(self, day: date) -> list[str]:
        """Words passed on `day`, in any direction, and groups of similar words passed."""
        return [r[0] for r in self.db.execute(
            "SELECT word_id FROM memory WHERE last_day=? UNION SELECT word_id FROM writing WHERE last_day=?"
            " UNION SELECT word_id FROM speaking WHERE last_day=?"
            " UNION SELECT word_id FROM similar WHERE last_day=?", (day.isoformat(),) * 4)]

    def known_count(self) -> int:
        return self.db.execute("SELECT count(*) FROM memory").fetchone()[0]

    def new_ids(self, day: date, due_count: int, new_per_day: int, *, readonly: bool = False) -> list[str]:
        """Words to introduce today: the next HSK words, unless reviews have piled up. Any character
        still owed from a compound already begun (owe_companions) is added on top of the day's
        extra_new quota once per day until begun. With `readonly=True`, inspects without writing to
        `days` or `companions`."""
        if self.catch_up_day(day, due_count, new_per_day):
            return []
        late = self.late_characters(not_on=day)
        if readonly:
            _done, _sent, extra = self._peek_day_row(day)
            extra += len(late)
        else:
            if late:
                with self.transaction():
                    self.add_extra_new(day, len(late))
                    self.db.executemany("UPDATE companions SET day=? WHERE word_id=?",
                                        [(day.isoformat(), w) for w in late])
            _done, _sent, extra = self._peek_day_row(day)
        introduced = self.db.execute(
            "SELECT count(*) FROM memory WHERE introduced_on=?", (day.isoformat(),)
        ).fetchone()[0]
        quota = new_per_day + extra - introduced
        if not self.known_count():
            quota = max(quota, 1)  # the first lesson has a word, even with no new words set for a day
        if quota <= 0:
            return []
        return self.next_new(quota)

    def late_characters(self, not_on: date | None = None) -> list[str]:
        """Unbegun single-character words owed with a compound already begun (owe_companions),
        excluding any already owed or counted on `not_on`."""
        rows = self.db.execute(
            "SELECT word_id FROM companions WHERE word_id NOT IN (SELECT word_id FROM memory)"
            " AND lead IN (SELECT word_id FROM memory) AND day <> ? ORDER BY rowid",
            (not_on.isoformat() if not_on else "",)).fetchall()
        return [wid for (wid,) in rows if len(self.hanzi(wid)) == 1]

    def next_new(self, n: int) -> list[str]:
        """The next n words to introduce. They come in course order (HSK level, then frequency),
        but after a word of one character, the next word is a combined one when there is one: a
        word of two or more characters you have all learned already (passed in words of their
        own or in other words; 他们 once 他 and 们 are passed), at most COMBINED_REACH levels
        beyond the next word in order. So at least every other new word combines characters,
        while the course still moves on. Before them come the words owed with a compound
        (owe_companions, including late_characters) and not yet begun, followed by any such
        compound itself not yet begun, and then the other readings of characters begun, at the
        levels reached (other_readings)."""
        rows = self.db.execute(
            "SELECT id, hanzi, level FROM c.words WHERE source='hsk' AND id NOT IN (SELECT word_id FROM memory)"
            " ORDER BY ord").fetchall()
        learned = {c for (hanzi,) in self.db.execute(
            "SELECT w.hanzi FROM memory m JOIN c.words w ON w.id = m.word_id"
            " WHERE m.half_life > 0 AND m.last_day IS NOT NULL") for c in hanzi}
        last = self.db.execute(
            "SELECT w.hanzi FROM memory m JOIN c.words w ON w.id = m.word_id ORDER BY m.rowid DESC LIMIT 1"
        ).fetchone()
        combined = last is not None and len(last[0]) > 1
        owed = [wid for (wid,) in self.db.execute(  # brought with a compound, and not yet begun
            "SELECT word_id FROM companions WHERE word_id NOT IN (SELECT word_id FROM memory) ORDER BY rowid")]
        owed += [lead for (lead,) in self.db.execute(  # a compound whose characters were brought before it
            "SELECT lead FROM companions WHERE lead NOT IN (SELECT word_id FROM memory) ORDER BY rowid")]
        picked: list[str] = list(dict.fromkeys(owed))[:n]
        if len(picked) < n:
            picked += [wid for wid in self.other_readings() if wid not in picked][:n - len(picked)]
        if len(picked) < n:
            picked += [wid for wid in self.pending_words() if wid not in picked][:n - len(picked)]
        taken: set[str] = set(picked)
        if picked:
            combined = len(self.hanzi(picked[-1])) > 1
        while len(picked) < n:
            ahead = [r for r in rows if r[0] not in taken]
            if not ahead:
                break
            pick = ahead[0]
            if not combined:
                reach = ahead[0][2] + COMBINED_REACH
                pick = next((r for r in ahead if len(r[1]) > 1 and r[2] <= reach and set(r[1]) <= learned), pick)
            picked.append(pick[0])
            taken.add(pick[0])
            combined = len(pick[1]) > 1
        return picked

    def characters_of(self, lead: str) -> list[str]:
        """Unbegun single-character words to introduce before the compound `lead`: for each character
        read as `lead` reads it (_read_as), uses the course's own word (such as 些 before 这些) or
        the standalone character entry (such as 喜 xǐ and 欢 huān before 喜欢: tools/build_content.py,
        character_entries). Characters whose standalone word has a different reading are skipped
        (觉 alone is jiào, to sleep; jué in 觉得)."""
        w = self.word(lead)
        sylls = tones.syllables(w.hanzi, w.pinyin) if len(w.hanzi) > 1 else None
        if not sylls:
            return []
        said: dict[str, py.Syllable] = {}
        for ch, s in zip(w.hanzi, sylls):
            said.setdefault(ch, s)  # a character said twice (谢谢) as first said
        begun = {wid for (wid,) in self.db.execute("SELECT word_id FROM memory")}
        out: list[str] = []
        for ch, s in said.items():
            singles = self.db.execute("SELECT id, pinyin FROM c.words WHERE source IN ('hsk', 'char') AND hanzi=?"
                                      " ORDER BY ord", (ch,)).fetchall()
            alone = self._read_as(singles, s)  # matched among all, so that 得 de begun keeps out 得 dé
            if alone and alone not in begun:
                out.append(alone)
        return out

    def companions_of(self, lead: str) -> list[str]:
        """Companion compounds to introduce after `lead` for any character not yet in another begun
        word (aside from its standalone character introduced by `characters_of`): up to COMPANIONS
        course words sharing that character whose other characters are already begun, within
        COMBINED_REACH levels of `lead`, in course order (such as 那些, 一些, and 有些 with 这些).
        Companions do not raise `_level_reached`."""
        w = self.word(lead)
        if len(w.hanzi) < 2:
            return []
        others = {c for (h,) in self.db.execute(
            "SELECT w.hanzi FROM memory m JOIN c.words w ON w.id = m.word_id WHERE m.word_id <> ?"
            " AND m.word_id NOT IN (SELECT word_id FROM companions WHERE lead = ?)", (lead, lead)) for c in h}
        known = others | set(w.hanzi)
        out: list[str] = []
        for ch in dict.fromkeys(w.hanzi):
            if ch in others:
                continue
            rows = self.db.execute(
                "SELECT id, hanzi FROM c.words WHERE source='hsk' AND length(hanzi) > 1 AND instr(hanzi, ?) > 0"
                " AND id <> ? AND level <= ? AND id NOT IN (SELECT word_id FROM memory) ORDER BY ord",
                (ch, lead, w.level + COMBINED_REACH)).fetchall()
            out += [wid for wid, hanzi in rows if set(hanzi) <= known and wid not in out][:COMPANIONS]
        return out

    @staticmethod
    def _read_as(singles: list[tuple[str, str]], said) -> str | None:
        """Of the words (id, pinyin) that are one character, the one read as the syllable `said`, or
        one read with its sound where the character is said without its tone; None if none is."""
        if said is not None:
            alone = []
            for wid, pinyin in singles:
                try:
                    alone.append((wid, py.split_marked(pinyin)[0]))
                except ValueError:
                    continue
            for wid, s in alone:
                if (s.plain, s.tone) == (said.plain, said.tone):
                    return wid
            if said.tone in (None, py.NEUTRAL):
                for wid, s in alone:
                    if s.plain == said.plain:
                        return wid
        return None

    def owe_companions(self, words: list[str], lead: str, day: date) -> None:
        """Keep the words brought with `lead` (companions_of), so that they come first among the new
        words (next_new) until they are begun, the app started again or not."""
        if not words:
            return
        with self.transaction():
            self.db.executemany("INSERT OR IGNORE INTO companions(word_id, lead, day) VALUES (?,?,?)",
                                [(wid, lead, day.isoformat()) for wid in words])

    def catch_up_day(self, day: date, due_count: int, new_per_day: int) -> bool:
        return new_per_day > 0 and due_count > max(50, 10 * new_per_day) and self._peek_day_row(day)[2] == 0

    # ------------------------------------------------------------ sentences
    def _sentence(self, sid: int) -> Sentence:
        r = self.db.execute(
            "SELECT id, zh, en, pinyin, tokens FROM c.sentences WHERE id=?", (sid,)
        ).fetchone()
        return Sentence(r[0], r[1], r[2], r[3], json.loads(r[4]))

    def count_readable_sentences(self, limit: int = 50, max_unknown: int = 1) -> int:
        """Fast bounded count of unseen readable sentences (avoids scanning all 34k rows on Home)."""
        if limit <= 0:
            return 0
        if max_unknown <= 0:
            return self.db.execute(
                "SELECT count(*) FROM (SELECT 1 FROM c.sentences s"
                " WHERE s.id NOT IN (SELECT sentence_id FROM seen_sentences)"
                " AND NOT EXISTS (SELECT 1 FROM c.sentence_need n WHERE n.sentence_id = s.id"
                "   AND n.word_id NOT IN (SELECT word_id FROM memory)) LIMIT ?)",
                (limit,),
            ).fetchone()[0]
        return self.db.execute(
            "SELECT count(*) FROM (SELECT 1 FROM c.sentences s"
            " WHERE s.id NOT IN (SELECT sentence_id FROM seen_sentences)"
            " AND (SELECT count(DISTINCT n.word_id) FROM c.sentence_need n"
            "      WHERE n.sentence_id = s.id AND n.word_id NOT IN (SELECT word_id FROM memory)) <= ?"
            " LIMIT ?)",
            (max_unknown, limit),
        ).fetchone()[0]

    def readable_sentence_ids(self, max_unknown: int = 0) -> list[tuple[int, int]]:
        """(id, number of characters) of unseen sentences with at most `max_unknown` unbegun words."""
        if max_unknown <= 0:
            return self.db.execute(
                "SELECT s.id, s.nhan FROM c.sentences s"
                " WHERE s.id NOT IN (SELECT sentence_id FROM seen_sentences)"
                " AND NOT EXISTS (SELECT 1 FROM c.sentence_need n WHERE n.sentence_id = s.id"
                "   AND n.word_id NOT IN (SELECT word_id FROM memory))"
            ).fetchall()
        return self.db.execute(
            "SELECT s.id, s.nhan FROM c.sentences s"
            " WHERE s.id NOT IN (SELECT sentence_id FROM seen_sentences)"
            " AND (SELECT count(DISTINCT n.word_id) FROM c.sentence_need n"
            "      WHERE n.sentence_id = s.id AND n.word_id NOT IN (SELECT word_id FROM memory)) <= ?",
            (max_unknown,),
        ).fetchall()

    @staticmethod
    def _has_western_name(zh: str) -> bool:
        return any(name in zh for name in WESTERN_NAMES)

    def choose_sentences(self, n: int, prefer: list[str], *, allow_unknown: int = 0) -> list[Sentence]:
        if n <= 0:
            return []
        zero_cands = self.readable_sentence_ids(0)
        extra_cands: list[tuple[int, int]] = []
        if allow_unknown > 0:
            zero_ids = {sid for sid, _ in zero_cands}
            extra_cands = [c for c in self.readable_sentence_ids(allow_unknown) if c[0] not in zero_ids]
        if not zero_cands and not extra_cands:
            return []
        with_new: set[int] = set()
        if prefer:
            marks = ",".join("?" * len(prefer))
            with_new = {
                r[0]
                for r in self.db.execute(
                    f"SELECT DISTINCT sentence_id FROM c.sentence_need WHERE word_id IN ({marks})", prefer
                )
            }
        ideal = min(14, 4 + self.known_count() // 40)
        rng = random.Random()

        def pick_from(pool: list[tuple[int, int]], want: int, covered: set[str]) -> list[int]:
            if want <= 0 or not pool:
                return []
            # Peek zh for the top candidates so Western-name translationese (汤姆/玛丽) sorts last.
            pool = sorted(pool, key=lambda c: (c[0] not in with_new, abs(c[1] - ideal), rng.random()))
            sample = pool[: max(60, 40 * want)]
            marks = ",".join("?" * len(sample))
            zhs = dict(self.db.execute(f"SELECT id, zh FROM c.sentences WHERE id IN ({marks})",
                                       [s for s, _ in sample]).fetchall())
            sample.sort(key=lambda c: (
                c[0] not in with_new,
                self._has_western_name(zhs.get(c[0], "")),
                abs(c[1] - ideal),
                rng.random(),
            ))
            picked: list[int] = []
            for sid, _ in sample:
                if len(picked) == want:
                    break
                words = {r[0] for r in self.db.execute(
                    "SELECT word_id FROM c.sentence_need WHERE sentence_id=?", (sid,))}
                new_here = words & set(prefer)
                if new_here and new_here <= covered:
                    continue
                covered |= new_here
                picked.append(sid)
            for sid, _ in sample:
                if len(picked) == want:
                    break
                if sid not in picked:
                    picked.append(sid)
            return picked

        covered: set[str] = set()
        if allow_unknown > 0 and extra_cands:
            # Mix up to ~40% i+1 glossed sentences alongside 0-unknown sentences for natural exposure.
            want_extra = min(len(extra_cands), max(1, round(n * 0.4))) if zero_cands else min(n, len(extra_cands))
            want_zero = min(len(zero_cands), n - want_extra)
            chosen_zero = pick_from(zero_cands, want_zero, covered)
            chosen_extra = pick_from(extra_cands, n - len(chosen_zero), covered)
            picked: list[int] = []
            iz = ie = 0
            while iz < len(chosen_zero) or ie < len(chosen_extra):
                if iz < len(chosen_zero):
                    picked.append(chosen_zero[iz])
                    iz += 1
                if ie < len(chosen_extra):
                    picked.append(chosen_extra[ie])
                    ie += 1
            return [self._sentence(sid) for sid in picked]
        return [self._sentence(sid) for sid in pick_from(zero_cands, n, covered)]

    def example_sentence(self, word_id: str) -> Sentence | None:
        """Pick an example sentence containing `word_id`, preferring 0-unknown sentences without
        Western names and falling back to <= 1 unknown word when needed."""
        for max_unk in (0, 1):
            if max_unk == 0:
                rows = self.db.execute(
                    "SELECT s.id, s.zh FROM c.sentences s JOIN c.sentence_need m ON m.sentence_id = s.id"
                    " WHERE m.word_id = ? AND NOT EXISTS (SELECT 1 FROM c.sentence_need n"
                    "   WHERE n.sentence_id = s.id AND n.word_id <> ? AND n.word_id NOT IN"
                    "   (SELECT word_id FROM memory)) ORDER BY s.nhan LIMIT 16",
                    (word_id, word_id),
                ).fetchall()
            else:
                rows = self.db.execute(
                    "SELECT s.id, s.zh FROM c.sentences s JOIN c.sentence_need m ON m.sentence_id = s.id"
                    " WHERE m.word_id = ? AND (SELECT count(DISTINCT n.word_id) FROM c.sentence_need n"
                    "   WHERE n.sentence_id = s.id AND n.word_id <> ?"
                    "     AND n.word_id NOT IN (SELECT word_id FROM memory)) <= 1"
                    " ORDER BY s.nhan LIMIT 16",
                    (word_id, word_id),
                ).fetchall()
            if rows:
                natural = [sid for sid, zh in rows if not self._has_western_name(zh)]
                pool = natural[:8] if natural else [sid for sid, _ in rows[:8]]
                return self._sentence(random.choice(pool))
        return None

    def record_sentence_try(self, sid: int, day: date, typed: str, mark: float, accepted: bool,
                            score: float | None = None, grader: str | None = None) -> None:
        """The English typed for a sentence (sentence_tries in SCHEMA)."""
        self.db.execute("INSERT INTO sentence_tries(at, day, sentence_id, typed, mark, accepted, score, grader)"
                        " VALUES (?,?,?,?,?,?,?,?)",
                        (self.now().isoformat(), day.isoformat(), sid, typed, float(mark), int(accepted),
                         None if score is None else float(score), grader))

    def mark_sentence_seen(self, sid: int, day: date) -> None:
        with self.transaction():
            self._day_row(day)
            cur = self.db.execute(
                "INSERT OR IGNORE INTO seen_sentences VALUES (?,?)", (sid, day.isoformat())
            )
            if cur.rowcount:
                self.db.execute(
                    "UPDATE days SET sentences_done = sentences_done + 1 WHERE day=?", (day.isoformat(),)
                )

    # ------------------------------------------------------------ news sentences
    def learned_word_map(self) -> tuple[set[str], set[str], dict[str, str]]:
        """Return (learned_hanzi, learned_chars, hanzi_to_word_id) for all words begun in memory."""
        words: set[str] = set()
        chars: set[str] = set()
        word_ids: dict[str, str] = {}
        for wid, hanzi in self.db.execute(
            "SELECT w.id, w.hanzi FROM memory m JOIN c.words w ON w.id = m.word_id"
        ):
            words.add(hanzi)
            chars.update(hanzi)
            word_ids.setdefault(hanzi, wid)
        return words, chars, word_ids

    def save_news_sentences(self, items: list[dict[str, str]]) -> int:
        """Store fetched or pasted Chinese news sentences, skipping exact duplicates; returns count added."""
        now = self.now().isoformat()
        added = 0
        with self.transaction():
            for item in items:
                zh = (item.get("zh") or "").strip()
                if not zh:
                    continue
                cur = self.db.execute(
                    "INSERT OR IGNORE INTO news_sentences(zh, en, source, title, url, glosses, fetched_at)"
                    " VALUES (?,?,?,?,?,?,?)",
                    (
                        zh,
                        (item.get("en") or "").strip(),
                        (item.get("source") or "").strip(),
                        (item.get("title") or "").strip(),
                        (item.get("url") or "").strip(),
                        json.dumps(item.get("glosses") or {}, ensure_ascii=False),
                        now,
                    ),
                )
                added += cur.rowcount
        return added

    def _row_to_news(self, r: tuple):
        from .news import NewsSentence

        try:
            glosses = json.loads(r[6]) if r[6] else {}
        except ValueError:
            glosses = {}
        return NewsSentence(r[0], r[1], r[2], r[3], r[4], r[5], glosses, r[7], r[8])

    def news_sentence(self, nid: int):
        r = self.db.execute(
            "SELECT id, zh, en, source, title, url, glosses, fetched_at, seen_day"
            " FROM news_sentences WHERE id=?",
            (nid,),
        ).fetchone()
        return self._row_to_news(r) if r else None

    def unseen_news_sentences(self, limit: int = 200) -> list:
        rows = self.db.execute(
            "SELECT id, zh, en, source, title, url, glosses, fetched_at, seen_day"
            " FROM news_sentences WHERE seen_day IS NULL ORDER BY id DESC LIMIT ?",
            (limit,),
        ).fetchall()
        return [self._row_to_news(r) for r in rows]

    def choose_news_sentences(self, n: int) -> list:
        """Pick up to `n` unseen news sentences ranked by known-word coverage and readability."""
        if n <= 0:
            return []
        from . import news

        cands = self.unseen_news_sentences(limit=max(120, n * 15))
        if not cands:
            return []
        learned_words, learned_chars, _ = self.learned_word_map()
        return news.rank_sentences(cands, learned_words, learned_chars)[:n]

    def news_counts(self) -> tuple[int, int]:
        """Return (unseen_count, total_count) of stored news sentences."""
        unseen = self.db.execute("SELECT COUNT(*) FROM news_sentences WHERE seen_day IS NULL").fetchone()[0]
        total = self.db.execute("SELECT COUNT(*) FROM news_sentences").fetchone()[0]
        return int(unseen), int(total)

    def update_news_enrichment(self, nid: int, en: str, glosses: dict[str, str]) -> None:
        with self.transaction():
            self.db.execute(
                "UPDATE news_sentences SET en=?, glosses=? WHERE id=?",
                (en.strip(), json.dumps(glosses, ensure_ascii=False), nid),
            )

    def mark_news_seen(self, nid: int, day: date, count_towards_daily: bool = False) -> None:
        with self.transaction():
            self._day_row(day)
            cur = self.db.execute(
                "UPDATE news_sentences SET seen_day=? WHERE id=? AND seen_day IS NULL",
                (day.isoformat(), nid),
            )
            if cur.rowcount and count_towards_daily:
                self.db.execute(
                    "UPDATE days SET sentences_done = sentences_done + 1 WHERE day=?", (day.isoformat(),)
                )

    def record_news_try(self, nid: int, day: date, typed: str, mark: float, accepted: bool,
                        score: float | None = None, grader: str | None = None) -> None:
        self.db.execute(
            "INSERT INTO news_tries(at, day, news_id, typed, mark, accepted, score, grader)"
            " VALUES (?,?,?,?,?,?,?,?)",
            (self.now().isoformat(), day.isoformat(), nid, typed, float(mark), int(accepted),
             None if score is None else float(score), grader),
        )

    # ------------------------------------------------------------ poems
    def _poem(self, poem_id: str) -> Poem:
        r = self.db.execute(
            "SELECT id, title, title_pinyin, title_en, author, dynasty, lines, pinyin, translation,"
            " note, glossed FROM c.poems WHERE id=?",
            (poem_id,),
        ).fetchone()
        known = self.known_chars()
        glossed = [g for g in json.loads(r[10]) if g[0] not in known]
        return Poem(r[0], r[1], r[2], r[3], r[4], r[5], json.loads(r[6]), json.loads(r[7]),
                    json.loads(r[8]), r[9], glossed)

    def known_chars(self) -> set[str]:
        """Characters of words whose test you have passed on at least two days."""
        chars: set[str] = set()
        for (hanzi,) in self.db.execute(
            "SELECT w.hanzi FROM memory k JOIN c.words w ON w.id = k.word_id WHERE k.days >= 2",
        ):
            chars.update(hanzi)
        return chars

    def new_poems(self, day: date) -> list[Poem]:
        """Unlock poems whose characters you now know; return those not shown yet."""
        known = self.known_chars()
        with self.transaction():
            for pid, chars in self.db.execute(
                "SELECT id, required_chars FROM c.poems WHERE id NOT IN (SELECT poem_id FROM poems_unlocked)"
                " ORDER BY ord"
            ).fetchall():
                if chars and len(set(chars) & known) >= POEM_UNLOCK_SHARE * len(set(chars)):
                    self.db.execute("INSERT INTO poems_unlocked VALUES (?,?,0)", (pid, day.isoformat()))
        return [
            self._poem(r[0])
            for r in self.db.execute("SELECT poem_id FROM poems_unlocked WHERE shown=0 ORDER BY rowid")
        ]

    def mark_poem_shown(self, poem_id: str) -> None:
        self.db.execute("UPDATE poems_unlocked SET shown=1 WHERE poem_id=?", (poem_id,))

    def unlocked_poems(self) -> list[Poem]:
        return [self._poem(r[0]) for r in self.db.execute("SELECT poem_id FROM poems_unlocked ORDER BY rowid")]

    # ------------------------------------------------------------ status and reminders
    def status(self, new_per_day: int, writing: bool = False, speaking: bool = False, goal: int = 10) -> Status:
        """Where the day stands, for a round of `goal` words (settings.words_per_day; see session.py):
        done while its round is done (is_done), or has come back with nothing left to test, and no
        word learned that day is due to be read again and no new words are waiting. Read-only."""
        day = self.study_day()
        ways: dict[str, list[str]] = {}
        for w, d in self.due(day, writing, speaking, backfill=BACKFILL_PER_DAY, backlog_goal=goal):
            ways.setdefault(w, []).append(d)
        new_left = len(self.new_ids(day, len(ways), new_per_day, readonly=True))
        follow = len(self.follow_ups_due(day))
        due = similar = 0
        waiting = not self.is_done(day)
        if waiting:  # what the day's round has left (Session.build)
            back = self.round_back(day)
            tried = self.round_words(day, back)
            due_sim = self.due_similar(day)
            room = max(0, goal - len(tried) - new_left)
            words, groups = self.most_urgent(day, {w: d for w, d in ways.items() if w not in tried},
                                             [g for g in due_sim if g not in tried], room)
            due = sum(1 for w in ways if w in tried) + len(words)
            similar = sum(1 for g in due_sim if g in tried) + len(groups)
            waiting = back is None or bool(due or similar or new_left)
        return Status(day, not waiting and not follow and not new_left, due, new_left, self.streak(day),
                      similar, follow, waiting)

    def claim_reminder(self, day: date, slot: str) -> bool:
        cur = self.db.execute("INSERT OR IGNORE INTO notified VALUES (?,?)", (day.isoformat(), slot))
        return bool(cur.rowcount)

    def totals(self) -> dict[str, int]:
        q = lambda sql, *a: self.db.execute(sql, a).fetchone()[0]  # noqa: E731
        return {
            "words": q("SELECT count(*) FROM memory"),
            "attempts": q("SELECT count(*) FROM attempts"),
            "sentences": q("SELECT count(*) FROM seen_sentences"),
            "chars": len(self.known_chars()),
        }
