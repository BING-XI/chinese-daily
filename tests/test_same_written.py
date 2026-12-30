"""Words written the same way (倒 dǎo and 倒 dào) are read on one page, and the answers typed there
are matched to them in any order (Session._with_same_written, LessonWindow._matched)."""

import os
from datetime import timedelta

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest  # noqa: E402

from chinese_daily.paths import CONTENT_DB  # noqa: E402
from chinese_daily.session import Attempt, Session  # noqa: E402
from chinese_daily.settings import Settings  # noqa: E402
from chinese_daily.store import Store  # noqa: E402

pytestmark = pytest.mark.skipif(not CONTENT_DB.exists(), reason="run tools/build_content.py first")

DAO3, DAO4 = "L2-0109", "L2-0111"  # 倒 dǎo, to fall; 倒 dào, to pour: both verbs
YIHUIR, YIHUIR2 = "L1-0432", "L2-0649"  # 一会儿 at HSK 1 and 2: the same word listed twice (content/listed_twice.toml)


def due(store, *ids):
    for wid in ids:
        store.learn(wid, store.study_day() - timedelta(days=3))


def not_due(store, *ids):
    for wid in ids:
        store.learn(wid, store.study_day() - timedelta(days=1), half_life=60, days=10)


def test_the_words_begun_written_the_same_way_less_a_word_listed_twice(store):
    due(store, DAO3, YIHUIR, YIHUIR2)
    assert store.same_written(DAO3) == []  # 倒 dào not begun
    not_due(store, DAO4)
    assert store.same_written(DAO3) == [DAO4] and store.same_written(DAO4) == [DAO3]
    assert store.same_written(YIHUIR) == []


def test_a_word_not_due_is_read_on_the_page_of_one_written_the_same_way_and_doesnt_come_back(store):
    due(store, DAO3)
    not_due(store, DAO4)
    s = Session(store, Settings(new_per_day=0, sentences_per_day=0))
    page = s.group()
    assert [st.ref for st in page] == [DAO3, DAO4]
    assert not page[0].practice and page[1].practice and page[1].same_written
    s.answer_group([Attempt(1.0), Attempt(0.0)])
    assert not any(st.ref == DAO4 for st in s.queue)


def test_two_due_written_the_same_way_share_a_page(store):
    due(store, DAO3, DAO4)
    s = Session(store, Settings(new_per_day=0, sentences_per_day=0))
    page = s.group()
    assert sorted(st.ref for st in page) == [DAO3, DAO4] and not any(st.practice for st in page)
    assert sum(1 for st in s.queue if st.ref in (DAO3, DAO4)) == 2  # each once


def test_the_answers_are_matched_to_the_words_in_any_order(store):
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication

    from chinese_daily import window as window_module

    app = QApplication.instance() or QApplication([])

    class Speech:
        def __getattr__(self, name):
            return lambda *a, **k: False

    due(store, DAO3)
    not_due(store, DAO4)
    win = window_module.LessonWindow(store, Settings(new_per_day=0, sentences_per_day=0, drawing=False), Speech())
    win.resize(900, 900)
    win.open()
    win.start()
    app.processEvents()
    assert [w.id for w in win.tested] == [DAO3, DAO4]
    (first, (first_meaning, *_)), (second, (second_meaning, *_)) = win.inputs
    for box, text in ((first, "dao4"), (first_meaning, "to pour"), (second, "dao3"), (second_meaning, "to fall")):
        box.setFocus()
        QTest.keyClicks(win.focusWidget(), text)
    win.shown_at -= 10
    win._check_by_hand()
    assert [(r.word.id, r.pinyin, r.meaning_ok) for r in win.results] == [(DAO3, "dao3", 1.0), (DAO4, "dao4", 1.0)]
    assert all(r.score == 1.0 for r in win.results)


def test_an_utterance_judged_as_several_words_is_saved_once_and_logged_as_the_one_taken(tmp_path, monkeypatch):
    import json

    import numpy as np
    from PySide6.QtWidgets import QApplication

    from chinese_daily import microphone, speaking

    QApplication.instance() or QApplication([])
    monkeypatch.setattr(microphone, "SPEECH_DIR", tmp_path / "speech")
    monkeypatch.setattr(microphone, "SPEECH_LOG", tmp_path / "speech.jsonl")

    class Proc:
        def __init__(self):
            self.sent, self.out = [], b""

        def write(self, data):
            self.sent.append(json.loads(data))

        def readAllStandardOutput(self):
            out, self.out = self.out, b""
            return out

    hearing, proc = microphone.Hearing(), Proc()
    monkeypatch.setattr(hearing, "_ensure_proc", lambda: proc)
    hearing.proc = proc
    a = hearing.ask(np.ones(1600, dtype=np.float32), "dǎo", DAO3, log=False)
    b = hearing.ask(np.ones(1600, dtype=np.float32), "dào", DAO4, same_as=a, log=False)
    assert proc.sent[0]["wav"] == proc.sent[1]["wav"] and len(list((tmp_path / "speech").rglob("*.wav"))) == 1
    proc.out = "".join(json.dumps({"id": n, "heard": speaking.Heard(p, found=True).to_json()}) + "\n"
                       for n, p in ((a, "dǎo"), (b, "dào"))).encode()
    hearing._read()
    assert not (tmp_path / "speech.jsonl").exists()  # nothing logged before one is taken
    hearing.log_answer(b, [a])
    [entry] = [json.loads(line) for line in (tmp_path / "speech.jsonl").read_text(encoding="utf-8").splitlines()]
    assert entry["pinyin"] == "dào" and entry["word"] == DAO4 and not hearing.unlogged


def test_the_other_readings_of_characters_begun_come_first_at_the_levels_reached(store):
    DE, DI, HAO3, HAO_ADV, HAO4 = "L1-0066", "L1-0069", "L1-0138", "L2-0214", "L4-0317"
    not_due(store, DE, HAO3, YIHUIR)  # HSK 1 words: 地 de, 好 hǎo, 一会儿
    assert store.word(HAO4).pinyin == "hào" and store.word(HAO_ADV).pinyin == "hǎo"
    assert store.other_readings() == [DI]  # 好 hào (HSK 4) waits
    assert store.next_new(1) == [DI]
    not_due(store, DAO3)  # 倒 dǎo, an HSK 2 word: the course has reached HSK 2
    found = store.other_readings()
    # and 倒 dào; still not 好 hào, nor 好 the adverb (so; very, the third use of 好 hǎo) or 一会儿,
    # listed again at HSK 2 (content/listed_twice.toml; 好 the adverb came until 2026-12-06)
    assert set(found) == {DI, DAO4}
    assert found[0] == DI and store.next_new(2) == found


# ---------------------------------------------------------------- the other reading, brought in before a test
DE, DI, KAN = "L1-0066", "L1-0069", "L1-0192"  # 地 de, -ly; 地 dì, earth; 看 kàn (看 kān is an HSK 6 word)


def test_a_words_other_reading_is_begun_before_the_word_is_read_alone(store):
    due(store, DE)
    day = store.study_day()
    s = Session(store, Settings(new_per_day=0, sentences_per_day=0))
    assert [st.kind for st in s.queue] == ["test"]  # no new word asked for
    step = s.current()
    assert (step.kind, step.ref) == ("intro", DI)  # 地 dì first, though no new word was asked for
    assert s.current() is step and [st.kind for st in s.queue] == ["intro", "test"]  # once
    assert store.new_ids(day, 0, 0) == [DI]  # on top of the day's new words: a session built again has it too
    s.finish_intro()
    assert store.new_ids(day, 0, 0) == []
    page = s.group()
    assert sorted(st.ref for st in page) == [DE, DI]  # both on the page, as separate entries
    assert not any(st.practice for st in page)  # 地 de's own test, and the new word's first


def test_a_new_word_already_waiting_comes_forward_and_counts_once(store):
    due(store, DE)
    day = store.study_day()
    s = Session(store, Settings(new_per_day=1, sentences_per_day=0))  # the day's own new word is 地 dì
    assert [(st.kind, st.ref) for st in s.queue] == [("test", DE), ("intro", DI)]
    assert s.current().ref == DI and [(st.kind, st.ref) for st in s.queue] == [("intro", DI), ("test", DE)]
    assert store.db.execute("SELECT extra_new FROM days WHERE day=?", (day.isoformat(),)).fetchone() in (None, (0,))


def test_a_reading_above_the_levels_reached_is_not_brought_in(store):
    due(store, KAN)
    s = Session(store, Settings(new_per_day=0, sentences_per_day=0))
    assert s.current().kind == "test" and store.other_readings_of(KAN) == []
    assert [st.ref for st in s.group()] == [KAN]


def test_a_word_read_again_by_the_clock_brings_its_other_reading_too(store):
    from chinese_daily.session import Step

    not_due(store, DE)
    s = Session(store, Settings(new_per_day=0, sentences_per_day=0))
    s.queue = [Step("test", DE, practice=True, follow=True)]
    assert (s.current().kind, s.current().ref) == ("intro", DI)
    s.queue = [Step("test", DE, direction="write")]  # a writing test shows the pinyin and the meaning: no need
    s._group = []
    assert s.current().kind == "test"


def test_the_window_shows_the_other_readings_page_and_then_both_on_one_page(store):
    from PySide6.QtWidgets import QApplication

    from chinese_daily import window as window_module

    app = QApplication.instance() or QApplication([])

    class Speech:
        def __getattr__(self, name):
            return lambda *a, **k: False

    due(store, DE)
    win = window_module.LessonWindow(store, Settings(new_per_day=0, sentences_per_day=0, drawing=False, speech=False),
                                     Speech())
    win.resize(900, 900)
    win.open()
    win.start()
    app.processEvents()
    assert win.session.current().kind == "intro" and win.session.current().ref == DI
    win._enter()  # Got it
    assert win.direction == "read" and sorted(w.id for w in win.tested) == [DE, DI] and len(win.inputs) == 2


# ---------------------------------------------------------------- a repeat test: the other word filled in
AI, AIHAO, BA = "L1-0001", "L1-0002", "L1-0003"  # 爱, 爱好, 八: words to stand between a miss and its repeat


def test_on_a_repeat_test_the_word_written_the_same_way_is_shown_and_not_tested_again(store):
    from chinese_daily.session import Step

    not_due(store, DAO3, DAO4, AI, AIHAO, BA)
    day = store.study_day()
    s = Session(store, Settings(new_per_day=0, sentences_per_day=0))
    s.queue = [Step("test", wid) for wid in (DAO3, AI, AIHAO, BA)]
    s._group = []
    page = s.group()
    assert [st.ref for st in page if st.ref in (DAO3, DAO4)] == [DAO3, DAO4]  # the day's first test: both
    assert s.shown_with(page) == []
    s.answer_group([Attempt(0.0 if st.ref == DAO3 else 1.0) for st in page])
    for _ in range(6):
        page = s.group()
        if any(st.ref == DAO3 for st in page):
            break
        s.answer_group([Attempt(1.0) for _ in page])
    assert DAO3 in [st.ref for st in page] and DAO4 not in [st.ref for st in page]  # 倒 dào is not tested again
    assert s.shown_with(page) == [DAO4]  # and is on the page all the same, filled in
    s.answer_group([Attempt(1.0) for _ in page])
    assert len(store.tries(DAO4, day)) == 1 and len(store.tries(DAO3, day)) == 2


def test_two_missed_come_back_on_one_page_and_both_are_tested(store):
    from chinese_daily.session import Step

    due(store, DAO3, DAO4)
    not_due(store, AI, AIHAO, BA)
    s = Session(store, Settings(new_per_day=0, sentences_per_day=0))
    s.queue = [Step("test", wid) for wid in (DAO3, DAO4, AI, AIHAO, BA)]
    s._group = []
    page = s.group()
    assert {DAO3, DAO4} <= {st.ref for st in page}
    s.answer_group([Attempt(0.0 if st.ref in (DAO3, DAO4) else 1.0) for st in page])
    for _ in range(6):
        page = s.group()
        if any(st.ref in (DAO3, DAO4) for st in page):
            break
        s.answer_group([Attempt(1.0) for _ in page])
    assert {DAO3, DAO4} <= {st.ref for st in page} and s.shown_with(page) == []


def test_a_new_word_missed_at_reading_comes_back_as_a_reading_test_beside_its_other_reading(store):
    """With a pen display. Until 2026-12-04 it came back as a writing test, which the window gave
    as a reading test of the word alone, and again after every miss. It comes back until its
    reading is passed (again since 2026-12-06; from 2026-12-03 it came back only once)."""
    from chinese_daily.session import Step

    not_due(store, DE, AI, AIHAO, BA)
    day = store.study_day()
    s = Session(store, Settings(new_per_day=0, sentences_per_day=0), writing=True)
    s.queue = [Step("test", DE, practice=True, follow=True)] + [Step("test", wid) for wid in (AI, AIHAO, BA)]
    s._group = []
    assert (s.current().kind, s.current().ref) == ("intro", DI)
    s.finish_intro()
    pages = []
    for _ in range(30):
        if s.current().kind != "test":
            break
        page = s.group()
        if any(st.ref == DI and st.direction == "read" for st in page):
            pages.append(([(st.ref, st.direction) for st in page if st.ref in (DE, DI)], s.shown_with(page)))
        half = len(store.tries(DI, day)) < 2  # half right twice, then right
        s.answer_group([Attempt(0.5 if st.ref == DI and half else 1.0) for st in page])
    first, *repeats = pages
    assert sorted(first[0]) == [(DE, "read"), (DI, "read")] and first[1] == []
    assert len(repeats) == 2  # half right on the first: two more, the last right
    for tested, shown in repeats:  # 地 de on each: shown, or tested where its own follow-up test came due then
        assert (DI, "read") in tested and (shown == [DE]) != ((DE, "read") in tested)
    assert [score for score, _ in store.tries(DI, day)] == [0.5, 0.5, 1.0]


def test_a_page_given_as_reading_tests_instead_gets_the_words_written_the_same_way(store):
    from chinese_daily.session import Step

    not_due(store, DAO3, DAO4)
    s = Session(store, Settings(new_per_day=0, sentences_per_day=0), writing=True)
    s.queue = [Step("test", DAO3, direction="write")]
    s._group = []
    assert [st.ref for st in s.group()] == [DAO3]  # a writing test shows the pinyin: 倒 dǎo alone
    page = s.read_instead()  # the pen display has gone: the window reads it instead
    assert [(st.ref, st.direction) for st in page] == [(DAO3, "write"), (DAO4, "read")] and page[1].same_written
    assert s.group() == page and s.read_instead() == page  # once


def test_boxes_filled_in_take_no_typing():
    from PySide6.QtWidgets import QApplication

    from chinese_daily.pinyin_boxes import PinyinBoxes

    QApplication.instance() or QApplication([])
    boxes = PinyinBoxes(2)
    boxes.fill("di4fang5")
    assert boxes.text() == "di4 fang5" and boxes.boxes() == [] and not boxes.blank()
    assert all(box.isReadOnly() for box in boxes.syllables + boxes.tones)


def test_the_window_shows_the_word_not_tested_again_filled_in_beside_the_repeat_test(store):
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication, QLineEdit

    from chinese_daily import window as window_module
    from chinese_daily.pinyin_boxes import PinyinBoxes
    from chinese_daily.session import Step

    app = QApplication.instance() or QApplication([])

    class Speech:
        def __getattr__(self, name):
            return lambda *a, **k: False

    not_due(store, DAO3, DAO4, AI, AIHAO, BA)
    day = store.study_day()
    win = window_module.LessonWindow(store, Settings(new_per_day=0, sentences_per_day=0, drawing=False, speech=False),
                                     Speech())
    win.resize(900, 900)
    win.open()
    win.start()
    win.session.queue = [Step("test", wid) for wid in (DAO3, AI, AIHAO, BA)]
    win.session._group = []
    win.render()
    app.processEvents()
    assert [w.id for w in win.tested if w.id in (DAO3, DAO4)] == [DAO3, DAO4] and win.shown_words == []
    for w, (pinyin, meanings) in zip(win.tested, win.inputs):
        pinyin.setFocus()
        QTest.keyClicks(win.focusWidget(), "ma1" if w.id == DAO3 else "dao4")  # 倒 dǎo missed
        if w.id == DAO4:
            meanings[0].setText("to pour out")
    win.shown_at -= 10
    win._check()
    win._next()
    win.session.queue = [st for st in win.session.queue if st.ref == DAO3]  # straight to its repeat test
    win.session._group = []
    win.render()
    for _ in range(4):  # past a tone explainer, if one came
        if win.session.current().kind == "test":
            break
        win._enter()
    app.processEvents()
    assert [w.id for w in win.tested] == [DAO3] and [w.id for w in win.shown_words] == [DAO4]
    assert len(win.inputs) == 1  # one word to type; the other's boxes are no part of the test
    page = win.scroll.widget()
    filled = [b for b in page.findChildren(PinyinBoxes) if b is not win.inputs[0][0]]
    assert [b.text() for b in filled] == ["dao4"]
    shown = [b for b in page.findChildren(QLineEdit) if b.objectName() == "answer" and b.isReadOnly()]
    assert [b.text() for b in shown] == [store.word(DAO4).meanings[0]]
    assert not any(b is win.focusWidget() for b in filled[0].syllables + filled[0].tones + shown)
    pinyin, meanings = win.inputs[0]
    pinyin.setText("dao3")
    meanings[0].setText(store.word(DAO3).meanings[0])
    win.shown_at -= 10
    win._check()
    assert [r.word.id for r in win.results] == [DAO3] and win.results[0].score == 1.0
    win._next()
    assert len(store.tries(DAO4, day)) == 1  # nothing recorded for the word shown


def test_with_same_written_keeps_stolen_due_test_non_family_and_bring_other_readings_checks_family_and_speak(store):
    from chinese_daily.session import Step

    due(store, DAO3, DAO4)
    s = Session(store, Settings(new_per_day=0, sentences_per_day=0))
    # DAO3 on a family page steals DAO4's real due lesson test; DAO4 must keep family=None and practice=False
    s.queue = [Step("test", DAO3, practice=True, family="kind:test"), Step("test", DAO4)]
    s._group = []
    page = s.group()
    assert [(st.ref, st.practice, st.family) for st in page] == [
        (DAO3, True, "kind:test"), (DAO4, False, None)
    ]
    s.answer_group([Attempt(1.0), Attempt(0.0)])
    assert any(st.ref == DAO4 and not st.practice for st in s.queue)  # missed due test still returns!

    # _bring_other_readings scans a full family page (> _most("read")) and hanzi-only speaking tests
    not_due(store, DE, AI, AIHAO, BA)
    s2 = Session(store, Settings(new_per_day=0, sentences_per_day=0), speaking=True)
    s2.queue = [Step("test", w, practice=True, family="kind:wide") for w in (AI, AIHAO, BA, DAO3, DE)]
    s2._group = []
    assert (s2.current().kind, s2.current().ref) == ("intro", DI)
    s2.queue = [Step("test", DE, direction="speak", prompt="hanzi")]
    s2._group = []
    assert (s2.current().kind, s2.current().ref) == ("intro", DI)
