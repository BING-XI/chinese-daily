"""Speaking tests in a lesson: a word's third memory, kept like its reading and writing ones, and
the page that listens (with a made-up microphone and listening process)."""

import os
from dataclasses import replace
from datetime import datetime, timedelta, timezone

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import numpy as np  # noqa: E402
import pytest  # noqa: E402
from PySide6.QtCore import QObject, Signal  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from chinese_daily import phones as ph  # noqa: E402
from chinese_daily import pinyin as py  # noqa: E402
from chinese_daily import speaking  # noqa: E402
from chinese_daily.memory import KNOWN  # noqa: E402
from chinese_daily.paths import CONTENT_DB  # noqa: E402
from chinese_daily.session import SAID_MAX, Attempt, Session, Step  # noqa: E402
from chinese_daily.settings import Settings  # noqa: E402
from chinese_daily.store import Store  # noqa: E402

pytestmark = pytest.mark.skipif(not CONTENT_DB.exists(), reason="run tools/build_content.py first")

DE, LE, WO, SHI, NI, HAO = "L1-0067", "L1-0210", "L1-0380", "L1-0337", "L1-0271", "L1-0138"  # 的 了 我 是 你 好
HE, ZHE = "L1-0145", "L1-0464"  # 和 这 (full-tone 'e' finals)
# Standalone single-syllable neutral particles (的/了) are intentionally skipped in speaking tests.
WORDS = [WO, SHI, NI, HAO]


class Clock:
    def __init__(self):
        self.t = datetime(2026, 11, 23, 10, 0).astimezone().astimezone(timezone.utc)  # 10:00 local time

    def __call__(self):
        return self.t

    def advance(self, **kw):
        self.t += timedelta(**kw)


@pytest.fixture
def env(tmp_path):
    clock = Clock()
    return Store(progress_path=tmp_path / "p.sqlite", clock=clock), clock


def settings(**kw):
    return Settings(new_per_day=0, sentences_per_day=0, **kw)


def read_yesterday(store, words=WORDS):
    """The words were passed by reading yesterday, well enough not to be due today."""
    for wid in words:
        store.learn(wid, store.study_day() - timedelta(days=1), half_life=8, days=4)


def say(session: Session, score: float = 1.0) -> list:
    """Answer the speaking tests on the current page, each with this score."""
    steps = session.group()
    assert steps and all(st.direction == "speak" for st in steps)
    return session.answer_group([Attempt(score, pinyin="de5", direction="speak") for _ in steps])


# ---------------------------------------------------------------- the store and the session
def test_a_word_passed_by_reading_is_due_to_be_said_when_speaking_is_possible(env):
    from chinese_daily.store import BACKFILL_PER_DAY

    store, _ = env
    read_yesterday(store)
    day = store.study_day()
    assert store.due(day) == [] and store.due(day, writing=True, speaking=False) == [(w, "write") for w in WORDS]
    assert sorted(store.due(day, speaking=True)) == sorted((w, "speak") for w in WORDS)
    # Daily status & rounds drip-introduce at most BACKFILL_PER_DAY newly-enabled speaking words per day
    assert store.status(0).due == 0 and store.status(0, speaking=True).due == min(len(WORDS), BACKFILL_PER_DAY)
    assert Session(store, settings()).current().kind == "done"


def test_a_word_not_yet_read_is_not_said(env):
    store, _ = env
    store.introduce(WO, store.study_day())
    assert store.due(store.study_day(), speaking=True) == [(WO, "read")]


def test_a_word_whose_sounds_the_model_has_no_labels_for_is_never_said(env):
    store, _ = env
    odd = [r[0] for r in store.db.execute("SELECT id FROM c.words WHERE source='hsk' AND pinyin IN ('ǹg', 'ń', 'hm', 'ńg')")]
    assert store.speakable(WO) and all(not store.speakable(w) for w in odd)
    # Standalone neutral-tone particles (的/了) are skipped in speaking; multi-syllable neutral words (我们) stay speakable
    assert not store.speakable(DE) and not store.speakable(LE) and store.speakable("L1-0381")
    read_yesterday(store, odd[:1])
    assert store.due(store.study_day(), speaking=True) == []


def test_speaking_tests_come_after_the_reading_tests(env):
    store, _ = env
    read_yesterday(store, [WO, NI])
    store.learn(SHI, store.study_day() - timedelta(days=3))  # due for reading too
    s = Session(store, settings(), speaking=True)
    assert [st.direction for st in s.queue] == ["read", "speak", "speak", "speak"]


def test_a_word_is_shown_with_its_pinyin_until_saying_it_is_known(env):
    store, clock = env
    read_yesterday(store, [WO])
    s = Session(store, settings(), speaking=True)
    assert s.current().prompt == "pinyin"
    # Already learned in reading on an earlier day: one solid try (>= 0.80) passes backfilled speaking
    assert s.current().direction == "speak"
    say(s)
    assert s.current().kind == "done"
    mem = store.memory(WO, "speak")
    assert mem.learned and mem.consolidation < KNOWN
    assert store.memory(WO).last_day == s.day - timedelta(days=1)  # the reading memory is left alone
    for _ in range(5):  # each next day it is said right at once, until it is known
        clock.advance(days=1)
        s = Session(store, settings(), speaking=True)
        prompts = [st.prompt for st in s.queue if st.direction == "speak"]
        if store.memory(WO, "speak").consolidation >= KNOWN:
            if prompts:
                assert prompts == ["hanzi"]
                break
            continue
        if prompts:
            assert prompts == ["pinyin"]
        while s.current().kind != "done":  # its reading may be due again too
            say(s) if s.current().direction == "speak" else s.answer(1)
    else:
        raise AssertionError("never known")


def test_a_speaking_try_is_right_from_the_lower_mark(env):
    store, _ = env
    read_yesterday(store, [WO])
    store.learn(WO, store.study_day() - timedelta(days=6), half_life=1, days=3, direction="speak")
    s = Session(store, settings(), speaking=True)
    outcome, = s.answer_group([Attempt(0.8, pinyin="wo3", direction="speak")])  # heard right, none too surely
    assert outcome.passed and store.memory(WO, "speak").last_day == s.day
    assert store.db.execute("SELECT right FROM attempts WHERE direction='speak'").fetchone() == (1,)
    assert 2.0 < store.memory(WO, "speak").days < 4.0  # it counts for less than a try at 100% would


def test_a_word_said_wrong_comes_back_until_it_is_said_right(env):
    store, _ = env
    read_yesterday(store, [WO, NI, SHI, DE])
    s = Session(store, settings(), speaking=True)
    s.queue = [replace(st, page=None) for st in s.queue]  # pages of one at a time
    s._group = [s.queue[0]]
    first = s.queue[0].ref
    outcome, = s.answer_group([Attempt(0.575, pinyin="wo4", direction="speak")])  # one tone wrong
    assert not outcome.passed and not store.memory(first, "speak").learned
    assert [st.ref for st in s.queue].index(first) == 2  # after two other words
    assert store.tries(first, s.day, "speak") == [(0.575, False)] and store.tries(first, s.day) == []


def test_a_page_has_at_most_four_words_to_say_all_shown_the_same(env):
    store, _ = env
    ids = [r[0] for r in store.db.execute("SELECT id FROM c.words WHERE source='hsk' ORDER BY ord LIMIT 40")]
    read_yesterday(store, ids)
    for wid in ids[:10]:  # known: shown without pinyin
        store.learn(wid, store.study_day() - timedelta(days=6), half_life=1, days=3, direction="speak")
    s = Session(store, settings(), speaking=True)
    sizes = set()
    while s.current().kind != "done":
        step = s.current()
        if step.kind == "similar":  # so many words bring pages of similar words and tone questions
            s.finish_similar()
        elif step.kind == "explain":
            s.finish_explain()
        elif step.kind == "tone":
            s.answer_tone("1", True)
        elif step.direction != "speak":
            s.answer_group([Attempt(1.0, direction=st.direction) for st in s.group()])
        else:
            steps = s.group()
            sizes.add(len(steps))
            assert len(steps) <= SAID_MAX and len({st.prompt for st in steps}) == 1
            say(s)
    assert max(sizes) > 1


def test_a_new_word_is_read_until_it_is_passed_and_then_said(env):
    store, _ = env
    # Mark 的/了 (standalone neutral particles) as already learned so the new word is speakable
    read_yesterday(store, [DE, LE])
    s = Session(store, Settings(new_per_day=1, sentences_per_day=0), speaking=True)
    wid = s.current().ref
    assert store.speakable(wid)
    s.finish_intro()
    ways = []
    for _ in range(12):
        step = s.current()
        if step.kind == "done":
            break
        if step.ref == wid:
            ways.append(step.direction)
        s.answer_group([Attempt(1.0, direction=step.direction)])
    # said only once its reading is passed (Session._left), as the window gives the tests
    assert ways == ["read", "read", "speak", "speak"]
    assert store.memory(wid).learned and store.memory(wid, "speak").learned


def test_words_not_due_that_fill_a_round_are_said_too(env):
    store, _ = env
    read_yesterday(store)
    for wid in WORDS:  # nothing due
        store.learn(wid, store.study_day() - timedelta(days=1), half_life=8, days=4, direction="speak")
    ways = set()
    s = Session(store, settings(), speaking=True)
    for _ in range(20):
        s.next_round()
        ways |= {st.direction for st in s.queue if st.kind == "test" and st.direction != "similar"}
    assert ways == {"read", "speak"}


SH_X, I_UN, E_OU = ("initial", "sh", "x"), ("final", "iii", "vn"), ("final", "e", "ou")


def test_a_sound_heard_as_another_brings_a_page_on_the_two_once_a_day(env):
    store, _ = env
    read_yesterday(store, [SHI, HE, ZHE, WO])
    for wid in (SHI, HE, ZHE, WO):
        store.learn(wid, store.study_day() - timedelta(days=3), direction="speak")
    s = Session(store, settings(), speaking=True)
    s.queue.sort(key=lambda st: [SHI, HE, ZHE, WO].index(st.ref))
    s._group = [s.queue[0]]
    s.answer_group([Attempt(0.15, pinyin="xvn4", direction="speak", sounds=(SH_X, I_UN))])
    page = s.current()
    assert page.kind == "sound" and page.ref == SHI and page.sounds == (SH_X, I_UN)
    s.finish_sound()
    assert s.current().kind == "test" and s.current().ref == HE
    s._group = [s.queue[0]]
    s.answer_group([Attempt(0.32, pinyin="hou2", direction="speak", sounds=(E_OU,))])
    assert s.current().kind == "sound" and s.current().sounds == (E_OU,)
    s.finish_sound()
    s._group = [s.queue[0]]  # 这 with the same slip: its pair has had its page today
    assert s.current().ref == ZHE
    s.answer_group([Attempt(0.32, pinyin="zhou4", direction="speak", sounds=(E_OU,))])
    assert s.current().kind == "test"
    assert Session(store, settings(), speaking=True).sounds_explained == set()  # another day, or the app started again


def test_sounds_that_are_no_known_pair_bring_no_page(env):
    store, _ = env
    read_yesterday(store, [SHI, WO])
    s = Session(store, settings(), speaking=True)
    s._group = [s.queue[0]]
    s.answer_group([Attempt(0.15, pinyin="ma1", direction="speak", sounds=(("initial", "sh", "m"), ("final", "iii", "a")))])
    assert s.current().kind == "test"  # another word altogether: nothing to learn from the pairs


def test_tone_mistakes_list_a_tone_said_wrong(env):
    store, _ = env
    read_yesterday(store, [WO])
    s = Session(store, settings(), speaking=True)
    s.answer_group([Attempt(0.575, pinyin="wo4", direction="speak")])
    mistake, = store.tone_mistakes(s.day)
    assert mistake.word_id == WO and mistake.typed == {4: 1}


# ---------------------------------------------------------------- the page
@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


class SilentSpeech:
    voice = "zf_001"

    def __init__(self):
        self.played = []
        self.clips = []

    def play(self, kind, ref):
        self.clips.append((kind, str(ref)))
        return True

    def play_files(self, files):
        self.played.append(files)

    def __getattr__(self, name):
        return lambda *a, **k: False


class Cutter:
    speaking = False
    resets = 0

    def reset(self):
        self.resets += 1


class Mic(QObject):
    """A microphone that hears what the test says it does."""

    utterance = Signal(object)
    level = Signal(float, bool)

    def __init__(self):
        super().__init__()
        self.listening, self.cutter, self.flushed = False, Cutter(), 0

    def start(self):
        self.listening = True
        return True

    def stop(self):
        self.listening = False

    def configure(self, _device):
        pass

    def flush(self):
        self.flushed += 1

    def hear(self, sound=True):
        self.utterance.emit(np.ones(1600) if sound else np.zeros(0))


class Ear(QObject):
    """A listening process that hears every word said right, except those named in `wrong`
    (their last syllable in another tone); an utterance of no samples holds nothing."""

    heard = Signal(int, object)
    failed = Signal(int, str)

    def __init__(self):
        super().__init__()
        self.n, self.files, self.wrong, self.broken, self.warmed = 0, {}, set(), False, 0
        self.sure = (None, 1.0, 1.0)  # how sure of each syllable's initial, final and tone
        self.mishear: dict[str, tuple[str, str]] = {}  # a word heard with another initial and final
        self.wav = ""  # a recording to give every utterance, each syllable half a second of it

    def available(self):
        return True

    def warm(self):
        self.warmed += 1

    def ask(self, samples, pinyin, word_id="", hanzi=""):
        from PySide6.QtCore import QTimer

        self.n += 1
        n = self.n
        self.last_hanzi = hanzi
        if self.broken:
            QTimer.singleShot(0, lambda: self.failed.emit(n, "broken"))
            return n
        said = []
        word = ph.word_sounds(pinyin)
        for k, s in enumerate(word):
            bad = word_id in self.wrong and k == len(word) - 1
            if word_id in self.mishear:
                initial, final = self.mishear[word_id]
                said.append(speaking.Said(initial, final, s.tone, False, False, True, [], 0.0, 0.0, [], 0.0, 0.0, 1.0))
                continue
            said.append(speaking.Said(s.initial, s.finals[-1], s.tone % 4 + 1 if bad else s.tone, True, True, not bad,
                                      [], 0.5 * k, 0.5 * k + 0.5, [0.0, 2.0, 4.0], *self.sure))
        self.files[n] = self.wav or f"/tmp/said-{n}.wav"
        result = speaking.Heard(pinyin, said, len(samples) > 0)
        # answered once the window has noted the request's number, as the real process's answer is
        QTimer.singleShot(0, lambda: self.heard.emit(n, result))
        return n


def lesson(app, tmp_path, monkeypatch, words, known=(), **kw):
    """A lesson in which the words, read well yesterday, are to be said; those in `known` have
    been said right on enough days to be shown without pinyin."""
    from chinese_daily import microphone
    from chinese_daily import window as window_module

    monkeypatch.setattr(microphone, "connected", lambda: True)
    store = Store(progress_path=tmp_path / "p.sqlite")
    read_yesterday(store, words)
    for wid in known:
        store.learn(wid, store.study_day() - timedelta(days=6), half_life=1, days=3, direction="speak")
    mic, ear = Mic(), Ear()
    win = window_module.LessonWindow(store, settings(**kw), SilentSpeech(), mic, ear)
    win.resize(900, 860)
    win.open()
    win.start()
    return store, win, mic, ear


def page_text(win):
    from PySide6.QtWidgets import QLabel

    return " ".join(lab.text() for lab in win.scroll.widget().findChildren(QLabel))


def settle(app):
    for _ in range(4):
        app.processEvents()


def test_a_word_is_said_and_checked_as_soon_as_it_is_heard(app, tmp_path, monkeypatch):
    store, win, mic, ear = lesson(app, tmp_path, monkeypatch, [WO])
    assert win.direction == "speak" and mic.listening and ear.warmed
    assert "我" in page_text(win) and "wǒ" in page_text(win)  # new to say: with its pinyin
    assert not win.inputs  # nothing to type
    mic.hear()
    settle(app)
    assert ear.last_hanzi == "我"
    assert win.results is not None and not mic.listening
    r, = win.results
    assert r.direction == "speak" and r.score == 1 and r.pinyin == "wo3" and r.recording.endswith(".wav")
    assert "Next speaking test" in page_text(win)  # already learned in reading: passes on 1 solid try
    win.play_mine()
    assert win.speech.played == [[r.recording]]
    win._next()
    assert store.tries(WO, win.session.day, "speak") == [(1.0, False)]


def test_a_word_known_is_shown_without_its_pinyin(app, tmp_path, monkeypatch):
    store, win, mic, ear = lesson(app, tmp_path, monkeypatch, [WO], known=[WO])
    assert win.direction == "speak" and win.prompt == "hanzi"
    assert "我" in page_text(win) and "wǒ" not in page_text(win)
    mic.hear()
    settle(app)
    assert "Next speaking test: tomorrow" in page_text(win)
    win._next()
    assert win.session.current().kind == "done" and store.memory(WO, "speak").last_day == win.session.day


def test_a_tone_said_wrong_is_shown_as_heard(app, tmp_path, monkeypatch):
    store, win, mic, ear = lesson(app, tmp_path, monkeypatch, [WO])
    ear.wrong = {WO}
    mic.hear()
    settle(app)
    r, = win.results
    assert r.score == pytest.approx(0.575) and r.pinyin == "wo4" and r.pinyin_half and not r.pinyin_ok
    assert "wò" in page_text(win) and "Again in this round" in page_text(win)


def test_a_word_heard_wrong_can_be_accepted_as_said_right(app, tmp_path, monkeypatch):
    store, win, mic, ear = lesson(app, tmp_path, monkeypatch, [WO], known=[WO])
    ear.wrong = {WO}
    mic.hear()
    settle(app)
    r, = win.results
    assert win._can_accept(r) and "Accept my pronunciation" in " ".join(
        b.text() for b in win.footer.findChildren(type(win.check_button)))
    win.accept_meaning()  # the A key
    assert r.accepted and r.score == 1 and not win._can_accept(r) and "(accepted)" in page_text(win)
    win._next()
    assert store.memory(WO, "speak").last_day == win.session.day  # passed
    assert store.tone_mistakes(win.session.day) == []  # and not listed as a tone said wrong
    assert store.db.execute("SELECT pinyin, accepted, score FROM attempts WHERE direction='speak'").fetchall() == [
        ("wo4", 1, 1.0)]


def test_a_word_heard_right_shows_how_sure_and_the_part_least_sure(app, tmp_path, monkeypatch):
    store, win, mic, ear = lesson(app, tmp_path, monkeypatch, [WO], known=[WO])
    ear.sure = (None, 0.9, 0.3)  # the tone barely heard as a third
    mic.hear()
    settle(app)
    r, = win.results
    assert r.score == pytest.approx(1 - 0.25 * (1 - (0.3 * 0.9 + 0.5 * 0.3) / 0.8)) and not win._can_accept(r)
    text = page_text(win)
    assert "Least sure" in text and "the tone of wǒ" in text and "30%" in text and "Next speaking test: tomorrow" in text
    win._next()
    assert store.tries(WO, win.session.day, "speak") == [(pytest.approx(r.score), False)]
    assert store.memory(WO, "speak").last_day == win.session.day  # under 90%, and right all the same


def test_a_sound_heard_as_another_is_shown_and_explained_on_a_page_of_its_own(app, tmp_path, monkeypatch):
    store, win, mic, ear = lesson(app, tmp_path, monkeypatch, [SHI, WO, NI], known=[SHI, WO, NI])
    win.session.queue.sort(key=lambda st: [SHI, WO, NI].index(st.ref))
    win.session._group = []
    win.render()
    while len(win.tested) > 1 or win.tested[0].id != SHI:  # a page with 是 alone
        win.session._group = [win.session.queue[0]]
        win.render()
    ear.mishear = {SHI: ("x", "vn")}
    mic.hear()
    settle(app)
    r, = win.results
    assert r.score == pytest.approx(0.15) and "xùn" in page_text(win)  # ü is written u after x
    win._next()
    assert win.session.current().kind == "sound"
    text = page_text(win)
    assert "THE WORD'S SOUND" in text and "THE SOUND HEARD" in text
    from chinese_daily import sounds as snd

    notes = snd.notes()
    assert notes.sound("initial", "sh").made in text
    assert notes.sound("initial", "x").made in text
    assert notes.differ("sh", "x") in text  # sh, x and how they differ
    assert "i after zh, ch, sh and r" in text and "ün" in text
    assert "IN YOUR WORDS" in text and "是" in text
    win._enter()  # Got it
    assert win.session.current().kind == "test" and win.direction == "speak"


def test_a_word_accepted_as_said_right_brings_no_page_on_its_sounds(app, tmp_path, monkeypatch):
    store, win, mic, ear = lesson(app, tmp_path, monkeypatch, [SHI], known=[SHI])
    ear.mishear = {SHI: ("x", "vn")}
    mic.hear()
    settle(app)
    win.accept_meaning()
    win._next()
    assert win.session.current().kind == "done"


def test_a_word_said_right_or_not_said_has_nothing_to_accept(app, tmp_path, monkeypatch):
    store, win, mic, ear = lesson(app, tmp_path, monkeypatch, [WO, NI])
    win.session.queue = [replace(st, page=None) for st in win.session.queue]
    win.session._group = [win.session.queue[0]]
    win.render()
    mic.hear()
    settle(app)
    assert not win._can_accept(win.results[0])
    win._next()
    win.shown_at -= 2
    win._check()  # nothing said
    assert win.results[0].said is None and not win._can_accept(win.results[0])


def test_without_tones_tested_a_tone_said_wrong_costs_nothing(app, tmp_path, monkeypatch):
    store, win, mic, ear = lesson(app, tmp_path, monkeypatch, [WO], test_tones=False)
    ear.wrong = {WO}
    mic.hear()
    settle(app)
    assert win.results[0].score == 1


def test_a_sound_with_no_word_in_it_leaves_the_word_waiting(app, tmp_path, monkeypatch):
    store, win, mic, ear = lesson(app, tmp_path, monkeypatch, [WO])
    mic.hear(sound=False)  # a cough
    settle(app)
    assert win.results is None and mic.listening and win.spoken == [None]
    mic.hear()
    settle(app)
    assert win.results is not None


def test_words_on_one_page_are_said_one_after_another(app, tmp_path, monkeypatch):
    import random

    random.seed(5)
    ids = [r[0] for r in Store(progress_path=tmp_path / "q.sqlite").db.execute(
        "SELECT id FROM c.words WHERE source='hsk' ORDER BY ord LIMIT 30")]
    store, win, mic, ear = lesson(app, tmp_path, monkeypatch, ids)
    while len(win.tested) < 2:  # a page of one word: say it and go on
        mic.hear()
        settle(app)
        win._next()
    n = len(win.tested)
    ear.wrong = {win.tested[1].id}
    for i in range(n):
        assert win.results is None and win._saying() == i
        mic.hear()
        settle(app)
    assert [r.score == 1 for r in win.results] == [i != 1 for i in range(n)]
    assert [r.word.id for r in win.results] == [w.id for w in win.tested]


def many_words(tmp_path):
    return [r[0] for r in Store(progress_path=tmp_path / "q.sqlite").db.execute(
        "SELECT id FROM c.words WHERE source='hsk' ORDER BY ord LIMIT 30")]


def page_of_several(app, win, mic):
    """Go on to a page with two or more words to say."""
    while len(win.tested) < 2:
        mic.hear()
        settle(app)
        win._next()


def test_what_has_been_heard_of_a_page_can_be_forgotten_and_said_again(app, tmp_path, monkeypatch):
    import random

    random.seed(5)
    store, win, mic, ear = lesson(app, tmp_path, monkeypatch, many_words(tmp_path))
    page_of_several(app, win, mic)
    mic.hear()  # something else in the room, taken for the first word
    settle(app)
    assert win._saying() == 1 and win.results is None
    win._backspace()
    assert win._saying() == 0 and win.spoken == [None] * len(win.tested) and mic.listening and mic.cutter.resets == 1
    for _ in win.tested:
        mic.hear()
        settle(app)
    assert win.results is not None and all(r.score == 1 for r in win.results)


def test_a_test_can_be_said_again_from_its_result_which_then_counts_for_nothing(app, tmp_path, monkeypatch):
    store, win, mic, ear = lesson(app, tmp_path, monkeypatch, [WO], known=[WO])
    ear.wrong = {WO}
    mic.hear()
    settle(app)
    assert win.results[0].score < 1 and "Say again" in " ".join(
        b.text() for b in win.footer.findChildren(type(win.check_button)))
    win._backspace()
    assert win.results is None and mic.listening and win.direction == "speak" and win.tested[0].id == WO
    assert store.tries(WO, win.session.day, "speak") == []  # the first result was never recorded
    ear.wrong = set()
    mic.hear()
    settle(app)
    win._next()
    assert store.tries(WO, win.session.day, "speak") == [(1.0, False)]


def buttons(win, where=None):
    from PySide6.QtWidgets import QPushButton

    return [b for b in (where or win).findChildren(QPushButton) if b.isVisibleTo(win) or where is not None]


def test_one_word_heard_can_be_forgotten_and_said_again_before_the_check(app, tmp_path, monkeypatch):
    import random

    random.seed(5)
    store, win, mic, ear = lesson(app, tmp_path, monkeypatch, many_words(tmp_path))
    page_of_several(app, win, mic)
    n = len(win.tested)
    mic.hear()
    settle(app)
    if n > 2:
        mic.hear()
        settle(app)
    said = win._saying()
    win.say_views[0][1].click()  # the first word's tick: say that one again
    assert win._saying() == 0 and win.spoken[0] is None and win.results is None
    assert all(heard is not None for heard in win.spoken[1:said])  # the others heard stay heard
    for _ in range(n - said + 1):
        mic.hear()
        settle(app)
    assert win.results is not None and len(win.results) == n


def test_one_word_of_a_checked_page_can_be_said_again(app, tmp_path, monkeypatch):
    import random

    random.seed(5)
    store, win, mic, ear = lesson(app, tmp_path, monkeypatch, many_words(tmp_path))
    page_of_several(app, win, mic)
    words = list(win.tested)
    ear.wrong = {words[1].id}
    for _ in words:
        mic.hear()
        settle(app)
    before = list(win.results)
    assert not before[1].pinyin_ok and "Say all again" in " ".join(b.text() for b in buttons(win, win.footer))
    assert sum(b.text() == "Say again" for b in buttons(win, win.scroll.widget())) == len(words)  # one on each card
    win._say_word_again(1)
    assert win.results is None and win.tested == [words[1]] and mic.listening and len(win.say_views) == 1
    ear.wrong = set()
    mic.hear()
    settle(app)
    assert [r.word.id for r in win.results] == [w.id for w in words] and win.tested == words
    assert win.results[1].pinyin_ok and win.results[1] is not before[1]
    assert win.results[0] is before[0] and win.results[2:] == before[2:]  # the other words' results stand
    win._next()
    day = win.session.day
    assert [len(store.tries(w.id, day, "speak")) for w in words] == [1] * len(words)
    assert store.tries(words[1].id, day, "speak")[0][0] == 1.0  # the try said again is the one that counts


def test_a_word_said_again_but_not_said_keeps_its_result(app, tmp_path, monkeypatch):
    import random

    random.seed(5)
    store, win, mic, ear = lesson(app, tmp_path, monkeypatch, many_words(tmp_path))
    page_of_several(app, win, mic)
    for _ in win.tested:
        mic.hear()
        settle(app)
    before = list(win.results)
    win._say_word_again(0)
    win.shown_at -= 2
    win._enter()
    win._enter()  # checked with nothing said
    assert win.results == before and all(a is b for a, b in zip(win.results, before)) and not mic.listening


def test_each_word_and_each_character_of_it_has_its_own_recording_to_play(app, tmp_path, monkeypatch):
    import wave

    from chinese_daily import microphone

    women = "L1-0381"  # 我们
    recording = tmp_path / "said.wav"
    microphone.save_wav(recording, np.linspace(-0.5, 0.5, 16000))  # one second
    store, win, mic, ear = lesson(app, tmp_path, monkeypatch, [women, WO], known=[women, WO])
    ear.wav = str(recording)
    win.session.queue.sort(key=lambda st: [women, WO].index(st.ref))
    win.session._group = [win.session.queue[0]]
    win.render()
    mic.hear()
    settle(app)
    texts = [b.text() for b in buttons(win, win.scroll.widget())]
    assert "▶   My recording  ·  P" in texts and "▶   我" in texts and "▶   们" in texts
    next(b for b in buttons(win, win.scroll.widget()) if b.text() == "▶   们").click()
    part, = win.speech.played[-1]
    with wave.open(part) as f:  # the second half-second, with a little either side
        assert f.getnframes() / f.getframerate() == pytest.approx(0.55, abs=0.01)
    next(b for b in buttons(win, win.scroll.widget()) if b.text().startswith("▶   My recording")).click()
    assert win.speech.played[-1] == [str(recording)]
    win._next()
    mic.hear()  # 我: one character, so one button
    settle(app)
    texts = [b.text() for b in buttons(win, win.scroll.widget())]
    assert "▶   My recording  ·  P" in texts and "▶   我" not in texts


def test_a_part_of_a_recording_is_cut_out_once(tmp_path):
    import wave

    from chinese_daily import microphone

    recording = tmp_path / "said.wav"
    microphone.save_wav(recording, np.arange(32000) / 32000)
    first = microphone.part(recording, 0.5, 1.0)
    with wave.open(first) as f:
        assert f.getframerate() == 16000 and f.getnframes() == 0.6 * 16000
        start = np.frombuffer(f.readframes(1), dtype="<i2")[0] / 32767
    assert start == pytest.approx(0.45 * 16000 / 32000, abs=0.001)
    assert microphone.part(recording, 0.5, 1.0) == first and microphone.part(recording, 0.0, 0.2) != first
    assert microphone.part(tmp_path / "gone.wav", 0.0, 0.5) is None


def to_the_sounds_page(app, tmp_path, monkeypatch):
    store, win, mic, ear = lesson(app, tmp_path, monkeypatch, [SHI], known=[SHI])
    ear.mishear = {SHI: ("x", "vn")}
    mic.hear()
    settle(app)
    win._next()
    assert win.session.current().kind == "sound" and not mic.listening
    return store, win, mic, ear


def test_the_word_can_be_said_again_on_the_sounds_page(app, tmp_path, monkeypatch):
    store, win, mic, ear = to_the_sounds_page(app, tmp_path, monkeypatch)
    assert "Say it" in [b.text() for b in buttons(win, win.footer)]
    win._drill_start()
    assert mic.listening and win.drill_on and win.drill.id == SHI
    mic.hear()  # heard as xün again
    settle(app)
    assert not mic.listening and not win.drill_on and win.drill_answer.score == pytest.approx(0.15)
    assert "Heard" in page_text(win) and "xùn" in page_text(win) and "THE WORD'S SOUND" in page_text(win)
    ear.mishear = {}
    win._drill_start()  # and again, right this time
    mic.hear()
    settle(app)
    assert win.drill_answer.score == 1 and win.session.current().kind == "sound"
    win.play_mine()
    assert win.speech.played[-1] == [win.drill_answer.recording]
    assert len(store.tries(SHI, win.session.day, "speak")) == 1  # only the test's own try is recorded
    win._enter()  # Got it
    assert win.drill is None and win.session.current().kind == "test"


def test_a_sound_with_no_word_in_it_leaves_the_sounds_page_listening(app, tmp_path, monkeypatch):
    store, win, mic, ear = to_the_sounds_page(app, tmp_path, monkeypatch)
    win._drill_start()
    mic.hear(sound=False)
    settle(app)
    assert mic.listening and win.drill_on and win.drill_answer is None
    win._enter()  # going on ends it: the next page is 是's own test again, listening for that
    assert not win.drill_on and win.drill is None and win.session.current().kind == "test" and win.utterances == []


def test_a_tone_explainer_lets_the_word_be_said_again_too(app, tmp_path, monkeypatch):
    from chinese_daily.session import Step

    women = "L1-0381"  # 我们: 们 is said in the neutral tone
    store, win, mic, ear = lesson(app, tmp_path, monkeypatch, [women], known=[women])
    win.session.queue.insert(0, Step("explain", women, at=(1,)))
    win.render()
    assert win.drill.id == women and "Say it" in [b.text() for b in buttons(win, win.footer)]
    win._drill_start()
    mic.hear()
    settle(app)
    assert win.drill_answer is not None and win.drill_answer.score == 1 and "Heard" in page_text(win)
    assert store.tries(women, win.session.day, "speak") == []


def at_the_end(app, tmp_path, monkeypatch, words, log="", **kw):
    """A window on its done page: the words were read and said today. `log` is its speech log."""
    from chinese_daily import microphone

    monkeypatch.setattr(microphone, "connected", lambda: True)
    monkeypatch.setattr(microphone, "SPEECH_LOG", tmp_path / "speech.jsonl")
    if log:
        (tmp_path / "speech.jsonl").write_text(log, encoding="utf-8")
    from chinese_daily import window as window_module

    store = Store(progress_path=tmp_path / "p.sqlite")
    for wid in words:
        store.learn(wid, store.study_day(), half_life=8, days=4)
        store.learn(wid, store.study_day(), direction="speak")
    store.complete_day(store.study_day())
    mic, ear = Mic(), Ear()
    win = window_module.LessonWindow(store, settings(**kw), SilentSpeech(), mic, ear)
    win.resize(1500, 900)
    win.open()
    return store, win, mic, ear


def said_line(pinyin: str, initial: str, final: str, ok: bool) -> str:
    import json

    word = ph.word_sounds(pinyin)[0]
    said = speaking.Said(initial, final, word.tone, ok, ok, True, [], 0.0, 0.5, [], 0.9 if ok else 0.0,
                         0.9 if ok else 0.0, 0.8)
    return json.dumps({"at": datetime.now().isoformat(timespec="seconds"), "word": "w", "pinyin": pinyin, "wav": "",
                       "heard": speaking.Heard(pinyin, [said], True).to_json()}) + "\n"


def test_the_sounds_list_shows_every_sound_and_how_it_fared(app, tmp_path, monkeypatch):
    log = said_line("shì", "x", "vn", False) * 2 + said_line("shì", "sh", "iii", True)
    store, win, mic, ear = at_the_end(app, tmp_path, monkeypatch, [SHI, WO, NI], log)
    assert win.page == "done" and "Pronunciation  ·  C" in [b.text() for b in buttons(win, win.scroll.widget())]
    win.show_sounds()
    text = page_text(win)
    assert win.page == "sounds" and not mic.listening
    for name in ("TONES", "TONE CHANGES", "INITIALS", "FINALS", "Third tone", "The neutral tone", "zh", "ü",
                 "i after zh, ch, sh and r", "SPOKEN RIGHT", "HEARD AS"):
        assert name in text, name
    assert "1 of 3" in text and "×2" in text  # sh: right once in three, heard as x twice
    win._enter()
    assert win.page == "done"  # back where it was opened from


def test_a_sound_has_a_page_of_its_own_to_read_hear_and_say(app, tmp_path, monkeypatch):
    log = said_line("shì", "x", "vn", False) * 2 + said_line("shì", "sh", "iii", True)
    store, win, mic, ear = at_the_end(app, tmp_path, monkeypatch, [SHI, WO, NI], log)
    win.show_sounds()
    win.render_sound("initial", "sh")
    text = page_text(win)
    assert win.page == "sound" and win.drill.id == SHI and not mic.listening
    from chinese_daily import sounds as snd

    notes = snd.notes()
    assert notes.sound("initial", "sh").made in text and "1 of 3" in text and "WORDS WITH IT" in text and "OFTEN TAKEN FOR" in text
    assert "是" in text and notes.differ("sh", "s") in text
    words = win._sound_examples("initial", "sh")
    assert words[0].id == SHI and len(words) == 6 and all(ph.word_sounds(w.pinyin) for w in words)  # filled from the course
    said = [b for b in buttons(win, win.scroll.widget()) if b.text() == "Say it"]
    assert len(said) == 6 and "Say it" in [b.text() for b in buttons(win, win.footer)]
    ear.mishear = {SHI: ("x", "vn")}
    win._drill_start()  # say the first word
    assert mic.listening and win.drill_on
    mic.hear()
    settle(app)
    text = page_text(win)
    assert not mic.listening and "This sound" in text and "heard as x" in text and "xùn" in text and "Said" in text
    assert store.tries(SHI, win.session.day, "speak") == []  # said here, it is no try
    ear.mishear = {}
    said[1].click()  # another of the words
    assert win.drill is words[1] or win.drill.id == words[1].id
    mic.hear()
    settle(app)
    assert "This sound" in page_text(win) and "✓" in page_text(win)
    win.play_mine()
    assert win.speech.played[-1] == [win.drill_answer.recording]
    win._enter()
    assert win.page == "sounds" and win.drill is None


def test_a_tone_and_a_tone_change_have_pages_too(app, tmp_path, monkeypatch):
    women = "L1-0381"
    store, win, mic, ear = at_the_end(app, tmp_path, monkeypatch, [SHI, WO, NI, women])
    win.show_sounds()
    win.render_sound("tone", "3")
    text = page_text(win)
    assert "Third tone" in text and "bottom of your voice" in text and "Second tone" in text  # and what it is taken for
    assert {w.id for w in win._sound_examples("tone", "3")[:3]} == {WO, NI, women}
    ear.wrong = {WO}
    next(b for b in buttons(win, win.scroll.widget()) if b.text() == "Say it").click()
    mic.hear()
    settle(app)
    assert "This tone" in page_text(win) and "heard as" in page_text(win)
    win.render_tone_rule("neutral")
    text = page_text(win)
    assert "The neutral tone" in text and "IN YOUR WORDS" in text and "们" in text and win.drill.id == women
    win._enter()
    assert win.page == "sounds"


def test_without_a_microphone_the_sounds_can_still_be_read_and_heard(app, tmp_path, monkeypatch):
    from chinese_daily import microphone

    store, win, mic, ear = at_the_end(app, tmp_path, monkeypatch, [SHI])
    monkeypatch.setattr(microphone, "connected", lambda: False)
    win.show_sounds()
    assert "—" in page_text(win)
    win.render_sound("final", "iong")
    texts = [b.text() for b in buttons(win, win.scroll.widget())]
    assert win.drill is None and "Say it" not in texts and any(t.startswith("▶   Listen") for t in texts)
    win._backspace()
    assert not mic.listening


def test_backspace_still_takes_back_a_tone_and_does_nothing_on_other_pages(app, tmp_path, monkeypatch):
    store, win, mic, ear = lesson(app, tmp_path, monkeypatch, [WO], speech=False)
    win._backspace()  # the done page
    assert win.page == "done" and not mic.listening


def test_a_word_not_said_is_marked_before_the_test_is_checked_and_scores_nothing(app, tmp_path, monkeypatch):
    store, win, mic, ear = lesson(app, tmp_path, monkeypatch, [WO])
    win.shown_at -= 2
    win._enter()
    assert win.results is None and win.warned  # the first Enter asks
    win._enter()
    r, = win.results
    assert r.score == 0 and r.said is None and r.pinyin == "" and not mic.listening
    assert "—" in page_text(win)
    win._next()
    assert store.tries(WO, win.session.day, "speak") == [(0.0, False)]


def test_enter_takes_what_is_being_said_without_waiting_for_the_pause(app, tmp_path, monkeypatch):
    store, win, mic, ear = lesson(app, tmp_path, monkeypatch, [WO])
    mic.cutter.speaking = True
    win.shown_at -= 2
    win._enter()
    assert mic.flushed == 1 and win.results is None and not win.warned


def test_a_listening_process_that_fails_ends_the_speaking_tests(app, tmp_path, monkeypatch):
    store, win, mic, ear = lesson(app, tmp_path, monkeypatch, [WO, NI])
    ear.broken = True
    mic.hear()
    settle(app)
    assert win.deaf and not win.speaking_possible() and not mic.listening
    assert win.session.current().kind == "done" and not win.session.speaking  # nothing else was due
    assert store.tries(WO, win.session.day, "speak") == [] and store.tries(NI, win.session.day, "speak") == []


def test_speech_switched_off_or_no_microphone_means_no_speaking_tests(app, tmp_path, monkeypatch):
    from chinese_daily import microphone

    store, win, mic, ear = lesson(app, tmp_path, monkeypatch, [WO], speech=False)
    assert not win.speaking_possible() and win.session.current().kind == "done"
    store, win, mic, ear = lesson(app, tmp_path / "b", monkeypatch, [WO])
    monkeypatch.setattr(microphone, "connected", lambda: False)
    win.prepare()
    assert not win.speaking_possible() and not win.session.speaking


def test_the_word_list_shows_speaking_scores(app, tmp_path, monkeypatch):
    store, win, mic, ear = lesson(app, tmp_path, monkeypatch, [WO, NI], known=[WO])
    win.render_home()
    win.show_word_list()
    assert "SPEAKING" in page_text(win)
    win.render_word(WO)
    assert "speaking" in page_text(win)


DAO3, DAO4 = "L2-0109", "L2-0111"  # 倒 dǎo, to fall; 倒 dào, to pour: both verbs


class Says(Ear):
    """A listening process that hears each utterance as the pinyin given for it, in turn: judged as
    a word with that pinyin it is right, and as any other its last tone is wrong."""

    def __init__(self, said):
        super().__init__()
        self.said, self.k, self.logged = list(said), -1, []

    def ask(self, samples, pinyin, word_id="", same_as=None, log=True, hanzi=""):
        if same_as is None:  # a new utterance; else the same one judged as another word
            self.k += 1
        self.wrong = set() if py.to_numbered(pinyin) == py.to_numbered(self.said[self.k]) else {word_id}
        return super().ask(samples, pinyin, word_id, hanzi=hanzi)

    def log_answer(self, n, others=()):
        self.logged.append((n, list(others)))


def test_words_written_the_same_way_are_said_on_one_page_in_any_order(app, tmp_path, monkeypatch):
    from chinese_daily import microphone
    from chinese_daily import window as window_module

    monkeypatch.setattr(microphone, "connected", lambda: True)
    store = Store(progress_path=tmp_path / "p.sqlite")
    read_yesterday(store, [DAO3, DAO4])
    for wid in (DAO3, DAO4):  # known: shown without pinyin, so the characters don't say which
        store.learn(wid, store.study_day() - timedelta(days=6), half_life=1, days=3, direction="speak")
    mic, ear = Mic(), Says([])
    win = window_module.LessonWindow(store, settings(), SilentSpeech(), mic, ear)
    win.resize(900, 860)
    win.open()
    win.start()
    assert win.direction == "speak" and win.prompt == "hanzi" and {w.id for w in win.tested} == {DAO3, DAO4}
    first, second = win.tested
    ear.said = [second.pinyin, first.pinyin]  # the second said first, while the first is waiting
    mic.hear()
    settle(app)
    assert win.spoken[0] is None and win.spoken[1] is not None  # taken as the second
    assert len(ear.logged) == 1 and len(ear.logged[0][1]) == 1  # logged as that word alone
    mic.hear()
    settle(app)
    assert [(r.word.id, r.score) for r in win.results] == [(first.id, 1.0), (second.id, 1.0)]


def test_on_a_repeat_test_the_word_written_the_same_way_is_shown_with_its_pinyin_and_not_said(
        app, tmp_path, monkeypatch):
    from chinese_daily import microphone
    from chinese_daily import window as window_module

    monkeypatch.setattr(microphone, "connected", lambda: True)
    store = Store(progress_path=tmp_path / "p.sqlite")
    read_yesterday(store, [DAO3, DAO4])
    for wid in (DAO3, DAO4):
        store.learn(wid, store.study_day() - timedelta(days=6), half_life=1, days=3, direction="speak")
    mic, ear = Mic(), Says([])
    win = window_module.LessonWindow(store, settings(), SilentSpeech(), mic, ear)
    win.resize(900, 860)
    win.open()
    win.start()
    first, second = win.tested
    ear.said = [second.pinyin, second.pinyin]  # the second said twice: the first is heard wrong
    mic.hear()
    settle(app)
    mic.hear()
    settle(app)
    assert [(r.word.id, r.score == 1.0) for r in win.results] == [(first.id, False), (second.id, True)]
    win._next()
    win.session.queue = [st for st in win.session.queue if st.kind == "test" and st.ref == first.id
                         and st.direction == "speak"]
    win.session._group = []
    win.render()
    assert win.direction == "speak" and win.prompt == "hanzi"
    assert [w.id for w in win.tested] == [first.id] and [w.id for w in win.shown_words] == [second.id]
    assert len(win.say_views) == 1 and second.pinyin in html_text(page_text(win))
    assert len(store.tries(second.id, store.study_day(), "speak")) == 1


def html_text(markup: str) -> str:
    import re

    return re.sub(r"<[^>]+>", "", markup)


def test_a_word_shown_with_its_pinyin_is_said_on_its_own(env):
    store, _clock = env
    read_yesterday(store, [DAO3, DAO4])
    s = Session(store, settings(), speaking=True)
    page = s.group()
    assert page[0].direction == "speak" and page[0].prompt == "pinyin"  # the pinyin says which
    assert not any(st.same_written for st in page)


def _listen_buttons(win):
    from PySide6.QtWidgets import QPushButton

    return [b for b in win.scroll.widget().findChildren(QPushButton)
            if "Listen" in b.text() and not b.isHidden()]


def test_speaking_test_shows_listen_until_high_speaking_rating(app, tmp_path, monkeypatch):
    from chinese_daily import microphone
    from chinese_daily import window as window_module

    monkeypatch.setattr(microphone, "connected", lambda: True)
    # New word (0% speaking consolidation): shows pinyin and Listen · R
    store, win, mic, _ear = lesson(app, tmp_path / "new", monkeypatch, [WO])
    btns = _listen_buttons(win)
    assert len(btns) == 1 and "R" in btns[0].text()
    win.replay()
    assert ("word", WO) in win.speech.clips

    # Known word below high rating (days=3 -> 86% consolidation, >= KNOWN 80%, < WELL_LEARNED 90%):
    # pinyin is hidden, Listen · R is still offered
    store2, win2, _mic2, _ear2 = lesson(app, tmp_path / "mid", monkeypatch, [WO], known=[WO])
    assert win2.prompt == "hanzi" and "wǒ" not in page_text(win2)
    btns2 = _listen_buttons(win2)
    assert len(btns2) == 1 and "R" in btns2[0].text()
    btns2[0].click()
    assert ("word", WO) in win2.speech.clips

    # High speaking rating achieved (days=4 -> 90% >= WELL_LEARNED): Listen button hidden and R ignored
    store3 = Store(progress_path=tmp_path / "high" / "p.sqlite")
    read_yesterday(store3, [WO])
    store3.learn(WO, store3.study_day() - timedelta(days=20), half_life=1, days=4, direction="speak")
    speech3 = SilentSpeech()
    win3 = window_module.LessonWindow(store3, settings(), speech3, Mic(), Ear())
    win3.resize(900, 860)
    win3.open()
    win3.start()
    assert win3.direction == "speak" and win3.prompt == "hanzi"
    assert _listen_buttons(win3) == []
    win3.replay()
    assert speech3.clips == []


def test_speaking_listen_pauses_mic_and_resumes_after_playback(app, tmp_path, monkeypatch):
    from chinese_daily import microphone
    from chinese_daily import ui_speaking
    from chinese_daily import window as window_module

    class TrackingSpeech(QObject):
        finished = Signal()

        def __init__(self):
            super().__init__()
            self.played = []
            self.requested = []

        def request(self, kind, ref, urgent=False):
            self.requested.append((kind, str(ref)))

        def prefetch(self, items):
            pass

        def play(self, kind, ref):
            self.played.append((kind, str(ref)))
            return True

        def play_all(self, items):
            self.played.append(list(items))

        def play_files(self, files):
            self.played.append(list(files))

        def stop(self):
            pass

    monkeypatch.setattr(microphone, "connected", lambda: True)
    monkeypatch.setattr(ui_speaking, "MIC_RESUME_TAIL_MS", 0)
    store = Store(progress_path=tmp_path / "p.sqlite")
    read_yesterday(store, [WO])
    speech, mic, ear = TrackingSpeech(), Mic(), Ear()
    win = window_module.LessonWindow(store, settings(), speech, mic, ear)
    win.resize(900, 860)
    win.open()
    win.start()
    assert mic.listening and ("word", WO) in speech.requested

    # Clicking Listen stops the mic while playing so speakers cannot echo into recognition
    _listen_buttons(win)[0].click()
    assert speech.played == [("word", WO)]
    assert not mic.listening and win._resume_mic_after_audio
    assert "Paused while playing" in html_text(win._speak_mic_label.text())

    # Once playback finishes, mic resumes listening cleanly
    speech.finished.emit()
    settle(app)
    assert mic.listening and not win._resume_mic_after_audio
    assert "Listening" in html_text(win._speak_mic_label.text())

    # If the user submits/leaves while paused, a late finished signal must NOT reopen the mic
    _listen_buttons(win)[0].click()
    assert not mic.listening
    win._leave_page()
    speech.finished.emit()
    settle(app)
    assert not mic.listening


def test_group_speaking_page_shows_listen_only_for_words_below_high_rating(app, tmp_path, monkeypatch):
    from chinese_daily import microphone
    from chinese_daily import session as session_module
    from chinese_daily import window as window_module

    monkeypatch.setattr(microphone, "connected", lambda: True)
    monkeypatch.setattr(session_module.random, "randint", lambda a, b: b)
    store = Store(progress_path=tmp_path / "p.sqlite")
    # Four learned words so max_group() = floor(sqrt(4)) = 2; only WO and NI are due for speaking
    read_yesterday(store, [WO, NI, SHI, HAO])
    for wid in (SHI, HAO):
        store.learn(wid, store.study_day(), half_life=8, days=4, direction="speak")
    # Both past KNOWN (hanzi prompt) so they share one page; WO is below high rating, NI is mastered
    store.learn(WO, store.study_day() - timedelta(days=6), half_life=1, days=3, direction="speak")
    store.learn(NI, store.study_day() - timedelta(days=20), half_life=1, days=4, direction="speak")
    speech, mic, ear = SilentSpeech(), Mic(), Ear()
    win = window_module.LessonWindow(store, settings(), speech, mic, ear)
    win.resize(900, 860)
    win.open()
    win.start()
    assert win.direction == "speak" and {w.id for w in win.tested} == {WO, NI}
    btns = _listen_buttons(win)
    assert len(btns) == 1 and btns[0].text().startswith("▶   Listen")
    # Active word determines whether R plays
    active = win._word_to_say()
    win.replay()
    if active.id == WO:
        assert speech.clips == [("word", WO)]
    else:
        assert speech.clips == []
    # Clicking the eligible word's Listen button always plays that word
    speech.clips.clear()
    btns[0].click()
    assert speech.clips == [("word", WO)]


def test_alien_sound_guide_matches_unfamiliar_mandarin_sounds_only():
    from chinese_daily import sounds as snd

    # Plain English-like syllables yield no alien tips
    assert snd.alien_tips(["wǒ", "bàba", "māma", "dà", "lái", "mǎi", "yǒu", "wèi", "wèn"]) == []
    # Retroflex ch + buzzed iii (吃)
    chi = dict(snd.alien_tips(["chī"]))
    assert "ch" in chi and "i (after zh, ch, sh, r)" in chi
    # Palatal q + hidden ü written as u (去)
    qu = dict(snd.alien_tips(["qù"]))
    assert "q" in qu and any("ü" in k and "u / yu" in k for k in qu)
    # Deceptively spelt ian (天), ui (对), iu (六), neutral e (的), full-tone e (这)
    assert any("ian" in k for k, _ in snd.alien_tips(["tiān"]))
    assert any(k == "ui" for k, _ in snd.alien_tips(["duì"]))
    assert any(k == "iu" for k, _ in snd.alien_tips(["liù"]))
    assert any(k == "e (neutral)" for k, _ in snd.alien_tips(["de"]))
    zhe = dict(snd.alien_tips(["zhè"]))
    assert "zh" in zhe and "e" in zhe
    # Erhua (哪儿)
    assert any("erhua" in k for k, _ in snd.alien_tips(["nǎr"]))


def test_speaking_test_shows_sound_guide_until_high_rating_and_folds_on_hanzi(app, tmp_path, monkeypatch):
    from chinese_daily import microphone
    from chinese_daily import window as window_module

    CHI = "L1-0046"  # 吃 chī: ch + iii
    monkeypatch.setattr(microphone, "connected", lambda: True)

    # New word (pinyin shown): Sound guide is visible open right away
    store, win, _mic, _ear = lesson(app, tmp_path / "new", monkeypatch, [CHI])
    assert win.prompt == "pinyin"
    assert "SOUND GUIDE" in html_text(page_text(win)).upper()
    assert "lips flat rather than rounded" in html_text(page_text(win))
    assert win._speak_guide_fold is None

    # Word without alien sounds (我 wǒ): no Sound guide shown
    _s_wo, win_wo, _, _ = lesson(app, tmp_path / "wo", monkeypatch, [WO])
    assert "SOUND GUIDE" not in html_text(page_text(win_wo)).upper()

    # Known word below high rating (hanzi prompt, 86%): Sound guide starts folded so it doesn't spoil pinyin,
    # and opens when Listen is clicked
    _s_mid, win_mid, _, _ = lesson(app, tmp_path / "mid", monkeypatch, [CHI], known=[CHI])
    assert win_mid.prompt == "hanzi" and win_mid._speak_guide_fold is not None
    assert not win_mid._speak_guide_fold.body.isVisible()
    _listen_buttons(win_mid)[0].click()
    assert not win_mid._speak_guide_fold.body.isHidden()

    # High speaking rating achieved (days=4 -> >= 90%): no Sound guide at all
    store_hi = Store(progress_path=tmp_path / "hi" / "p.sqlite")
    read_yesterday(store_hi, [CHI])
    store_hi.learn(CHI, store_hi.study_day() - timedelta(days=20), half_life=1, days=4, direction="speak")
    win_hi = window_module.LessonWindow(store_hi, settings(), SilentSpeech(), Mic(), Ear())
    win_hi.resize(900, 860)
    win_hi.open()
    win_hi.start()
    assert win_hi.direction == "speak"
    assert "SOUND GUIDE" not in html_text(page_text(win_hi)).upper()
    assert win_hi._speak_guide_fold is None


def test_speaking_tests_never_use_tts_and_only_offer_listen_with_human_audio(app, tmp_path, monkeypatch):
    import json
    from chinese_daily import audio, hearing, microphone, tts
    from chinese_daily import window as window_module

    monkeypatch.setattr(microphone, "connected", lambda: True)
    monkeypatch.setattr(tts, "AUDIO_DIR", tmp_path / "tts_audio")
    # Put a Kokoro TTS file and a cloned-TTS clip for WO, and a real human recording for NI only
    hearing.FOLDER.mkdir(parents=True, exist_ok=True)
    cloned_p = hearing.FOLDER / "cloned-ne-F1" / f"{WO}.ogg"
    cloned_p.parent.mkdir(parents=True, exist_ok=True)
    cloned_p.write_bytes(b"OggS")
    human_p = hearing.FOLDER / "recorded-Yue_Tan" / f"{NI}.ogg"
    human_p.parent.mkdir(parents=True, exist_ok=True)
    human_p.write_bytes(b"OggS")
    hearing.INDEX.write_text(json.dumps({
        "voices": {"cloned-ne-F1": {"accent": "northeastern"}, "recorded-Yue_Tan": {}},
        "clips": [
            {"word_id": WO, "hanzi": "我", "pinyin": "wǒ", "voice": "cloned-ne-F1", "file": f"cloned-ne-F1/{WO}.ogg"},
            {"word_id": NI, "hanzi": "你", "pinyin": "nǐ", "voice": "recorded-Yue_Tan", "file": f"recorded-Yue_Tan/{NI}.ogg"},
        ],
    }), encoding="utf-8")

    speech = audio.Speech("zf_001")
    spawned = []
    played = []
    monkeypatch.setattr(speech, "_ensure_proc", lambda: spawned.append(True) or None)
    monkeypatch.setattr(speech.player, "play", lambda: played.append(speech.player.source().toLocalFile()))

    # Word with only cloned/Kokoro TTS: Listen button hidden, replay does nothing, Kokoro never spawned
    store_wo = Store(progress_path=tmp_path / "wo.sqlite")
    read_yesterday(store_wo, [WO])
    win_wo = window_module.LessonWindow(store_wo, settings(), speech, Mic(), Ear())
    win_wo.resize(900, 860)
    win_wo.open()
    win_wo.start()
    assert win_wo.direction == "speak"
    assert _listen_buttons(win_wo) == []
    win_wo.replay()
    assert played == [] and spawned == []

    # Word with a real human recording: Listen button shown and plays ONLY the human recording
    store_ni = Store(progress_path=tmp_path / "ni.sqlite")
    read_yesterday(store_ni, [NI])
    win_ni = window_module.LessonWindow(store_ni, settings(), speech, Mic(), Ear())
    win_ni.resize(900, 860)
    win_ni.open()
    win_ni.start()
    assert win_ni.direction == "speak"
    btns = _listen_buttons(win_ni)
    assert len(btns) == 1
    btns[0].click()
    assert played == [str(human_p)] and spawned == []


def test_speaking_mic_bar_shows_hearing_checking_and_missed_feedback(app, tmp_path, monkeypatch):
    from chinese_daily import microphone

    monkeypatch.setattr(microphone, "connected", lambda: True)
    _store, win, mic, ear = lesson(app, tmp_path, monkeypatch, [WO])
    assert "Listening" in html_text(win._speak_mic_label.text())

    # Active speech triggers live "Hearing you…" status
    mic.level.emit(0.5, True)
    assert "Hearing you" in html_text(win._speak_mic_label.text())

    # Cold speech model shows "Loading speech model…" while judging
    ear.is_ready = False
    mic.utterance.emit([0.1, 0.2])
    assert "Loading speech model" in html_text(win._speak_mic_label.text())

    # Model returns found=False -> clear "Didn't catch a word — try again" feedback
    ear.is_ready = True
    ear.heard.emit(win.asking, speaking.Heard.nothing("wǒ"))
    assert "Didn't catch a word" in html_text(win._speak_mic_label.text())

    # Speaking again clears the missed hint and returns to "Hearing you…"
    mic.level.emit(0.4, True)
    assert "Hearing you" in html_text(win._speak_mic_label.text())

    # Warm speech model shows "Checking…" while judging
    mic.utterance.emit([0.1, 0.2])
    assert "Checking" in html_text(win._speak_mic_label.text())


def test_speaking_undo_last_and_course_say_auto_listen_flush_and_replay(app, tmp_path, monkeypatch):
    from chinese_daily import course as crs
    from chinese_daily import microphone
    from chinese_daily.markup import CourseRun

    monkeypatch.setattr(microphone, "connected", lambda: True)
    store, win, mic, _ear = lesson(app, tmp_path, monkeypatch, [WO, NI, HAO])
    from chinese_daily.session import Step

    win.session.queue = [Step("test", wid, direction="speak") for wid in (WO, NI, HAO)]
    win.session._group = list(win.session.queue)
    win.render()
    assert len(win.tested) == 3
    mic.hear()
    settle(app)
    mic.hear()
    settle(app)
    assert win._saying() == 2 and win.spoken[0] is not None and win.spoken[1] is not None
    # Backspace undoes only word 1 (last recorded), keeping word 0 intact
    win._backspace()
    assert win._saying() == 1 and win.spoken[0] is not None and win.spoken[1] is None

    # Course-say: auto-starts listening, Enter flushes active speech, Listen pauses/resumes mic
    flushed = []
    mic.cutter.speaking = True
    mic.flush = lambda: flushed.append(True)
    unit = crs.tone_units()[0]
    win.course_run = CourseRun(unit, "say", crs.SAY_RUN, asked=[WO])
    win._enter_page("course-say")
    win.drill, win.drill_answer = store.word(WO), None
    win.audio_refs = [("word", WO)]
    win.drill_on = win._start_mic()
    win._show_course_word()
    assert win.drill_on and mic.listening and win._speak_mic_label is not None
    win._enter()
    assert flushed == [True]
    win.replay()
    assert win.drill_on and mic.listening  # audio finished synchronously -> mic resumed cleanly


