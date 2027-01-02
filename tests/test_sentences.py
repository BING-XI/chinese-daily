"""A sentence's test: its English typed, marked loosely, and counted for the words it shows
(LessonWindow.render_sentence, Session.finish_sentence)."""

import html
import math
import os
from datetime import timedelta

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest  # noqa: E402
from PySide6.QtCore import QObject, Signal  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from chinese_daily import meaning as mn  # noqa: E402
from chinese_daily.paths import CONTENT_DB  # noqa: E402
from chinese_daily.session import Session, Step  # noqa: E402
from chinese_daily.settings import Settings  # noqa: E402
from chinese_daily.store import Store  # noqa: E402
from chinese_daily.theme import rich  # noqa: E402

pytestmark = pytest.mark.skipif(not CONTENT_DB.exists(), reason="run tools/build_content.py first")


class Speech:
    def __getattr__(self, name):
        return lambda *a, **k: False


@pytest.fixture
def store(tmp_path):
    """The course's first 80 words, learned three days ago: due for reading today."""
    store = Store(progress_path=tmp_path / "p.sqlite")
    day = store.study_day()
    for (wid,) in store.db.execute("SELECT id FROM c.words WHERE source='hsk' ORDER BY ord LIMIT 80").fetchall():
        store.learn(wid, day - timedelta(days=3))
    return store


def shown_words(store, sent) -> list[str]:
    """The sentence's words that its own English shows the meaning of."""
    ids = [wid for _text, wid, _reading, _gloss in sent.tokens if wid]
    return [wid for wid in dict.fromkeys(ids) if mn.shows(store.word(wid).answers(), sent.en)]


def a_sentence(store):
    """A readable sentence whose English shows one of its words at least."""
    return next(sent for sent in store.choose_sentences(40, []) if shown_words(store, sent))


def test_a_sentence_read_right_counts_as_a_reading_try_of_the_words_it_shows(store):
    day = store.study_day()
    sent = a_sentence(store)
    wid = shown_words(store, sent)[0]
    assert store.memory(wid).due(day)
    s = Session(store, Settings(new_per_day=0, sentences_per_day=0))
    s.queue = [Step("sentence", sent.id)]
    s.finish_sentence(sent.en, 1.0, False, (wid, wid))
    rows = store.db.execute("SELECT score, practice, direction, via FROM attempts WHERE word_id=? AND day=?",
                            (wid, day.isoformat())).fetchall()
    assert rows == [(1.0, 1, "read", f"sentence:{sent.id}")]  # once, though listed twice
    assert not store.memory(wid).due(day)  # passed for today by being read in a sentence
    assert store.db.execute("SELECT sentence_id, typed, mark, accepted FROM sentence_tries").fetchall() == [
        (sent.id, sent.en, 1.0, 0)]
    assert store.sentences_done(day) == 1


def test_a_sentence_not_read_right_counts_for_no_word_and_a_word_not_learned_is_never_counted(store):
    day = store.study_day()
    sent = a_sentence(store)
    s = Session(store, Settings(new_per_day=0, sentences_per_day=0))
    s.queue = [Step("sentence", sent.id)]
    s.finish_sentence("something else", 0.0, False, ())
    assert store.db.execute("SELECT count(*) FROM attempts").fetchone()[0] == 0
    assert store.db.execute("SELECT mark FROM sentence_tries").fetchall() == [(0.0,)]
    new = store.next_new(1)[0]  # begun today and not yet passed
    store.introduce(new, day)
    s.queue = [Step("sentence", sent.id)]
    s.finish_sentence(sent.en, 1.0, False, (new,))
    assert store.db.execute("SELECT count(*) FROM attempts WHERE word_id=?", (new,)).fetchone()[0] == 0


def window(app, store, **settings):
    from chinese_daily import window as window_module

    win = window_module.LessonWindow(store, Settings(new_per_day=0, sentences_per_day=3, drawing=False, speech=False,
                                                     **settings), Speech())
    win.resize(900, 900)
    win.open()
    win.start()
    win.keepable = False
    win.kept.clear()
    return win


def page_text(win) -> str:
    return " ".join(w.text() for w in win.scroll.widget().findChildren(type(win.title)))


def test_a_sentences_page_asks_for_its_english_and_marks_it(app, store):
    win = window(app, store)
    sent = a_sentence(store)
    win.session.queue = [Step("sentence", sent.id)]
    win.render()
    assert win.title.text() == "Sentence" and win.sentence_box.placeholderText() == "English"
    assert html.escape(sent.en) not in page_text(win)
    assert footer_buttons(win) == {"Check  ⏎": False, **({"Back": True} if win.kept else {})}
    win._enter()  # untouched page within TEST_PAUSE: accidental Enter is blocked
    assert win.sentence_try is None
    win.sentence_box.setText(sent.en)
    assert footer_buttons(win) == {"Check  ⏎": True, **({"Back": True} if win.kept else {})}  # typing unlocks Check immediately
    win._enter()  # typed answer checks immediately without waiting for TEST_PAUSE
    assert win.sentence_try.mark == 1.0 and "Your English" in page_text(win)
    assert rich("<b>✓&nbsp;100%</b>") in page_text(win)  # the share of its content words (their request of 2026-12-15)
    assert page_text(win).count(html.escape(sent.en)) == 2  # the sentence's own, and yours
    credit = win._sentence_credit()
    assert credit == shown_words(store, sent)
    win._enter()  # Next
    assert store.sentences_done(store.study_day()) == 1
    assert {r[0] for r in store.db.execute("SELECT word_id FROM attempts WHERE via LIKE 'sentence:%'")} == {
        w for w in credit if store.memory(w).learned}


def test_an_answer_not_marked_right_can_be_accepted(app, store):
    win = window(app, store)
    sent = a_sentence(store)
    win.session.queue = [Step("sentence", sent.id)]
    win.render()
    win.sentence_box.setText("zzz")
    win.shown_at -= 2
    win._enter()
    assert win.sentence_try.mark == 0.0 and win._sentence_credit() == []
    assert rich("<b>✗&nbsp;0%</b>") in page_text(win)
    from PySide6.QtWidgets import QPushButton
    assert "Accept my answer  ·  A" in [b.text() for b in win.footer.findChildren(QPushButton)]
    win.accept_meaning()  # the A key
    assert win.sentence_try.mark == 1.0 and win.sentence_try.accepted
    assert rich("<b>✓&nbsp;0%</b>") in page_text(win)  # accepted, as the grader rated it
    win._enter()
    assert store.db.execute("SELECT typed, mark, accepted FROM sentence_tries").fetchall() == [("zzz", 1.0, 1)]


def test_an_answer_with_some_of_the_sentences_content_words_shows_their_share(app, store):
    def first_content_word(en):
        return next((w for w in mn.sentence_words(en) if w not in mn.STOP), "")

    win = window(app, store)
    # a sentence of more than one content word: "Is this Tom's?", of one, failed the test until
    # 2026-12-15 when it came up
    sent = next(s for s in store.choose_sentences(40, [])
                if shown_words(store, s) and 0 < mn.sentence_share(s.en, first_content_word(s.en)) < 1)
    win.session.queue = [Step("sentence", sent.id)]
    win.render()
    typed = first_content_word(sent.en)
    share = mn.sentence_share(sent.en, typed)
    win.sentence_box.setText(typed)
    win.shown_at -= 2
    win._enter()
    assert win.sentence_try.score == share and win.sentence_try.grader == "words"
    assert rich(f"&nbsp;{math.floor(100 * share + 1e-9)}%</b>&nbsp;&nbsp;{typed}") in page_text(win)


class Marker(QObject):
    """The grading process, as the window sees it (translation.Marker): grades come when a test sends them."""

    graded = Signal(int, object)

    def __init__(self):
        super().__init__()
        self.prepared, self.asked = [], []

    def available(self):
        return True

    def prepare(self, zh, en):
        self.prepared.append((zh, en))

    def ask(self, zh, en, typed):
        self.asked.append((zh, en, typed))
        return len(self.asked)


def footer_buttons(win) -> dict[str, bool]:
    from PySide6.QtWidgets import QPushButton

    return {b.text(): b.isEnabled() for b in win.footer.findChildren(QPushButton) if b.isVisibleTo(win)}


def test_an_answer_waits_for_its_grade_from_the_grading_process_then_shows_and_records_it(app, store):
    from chinese_daily import translation
    from chinese_daily import window as window_module

    marker = Marker()
    win = window_module.LessonWindow(store, Settings(new_per_day=0, sentences_per_day=3, drawing=False, speech=False),
                                     Speech(), marker=marker)
    win.resize(900, 900)
    win.open()
    win.start()
    sent = a_sentence(store)
    win.session.queue = [Step("sentence", sent.id)]
    win.render()
    assert marker.prepared == [(sent.zh, sent.en)]  # the grader is got ready while the English is typed
    win.sentence_box.setText(sent.en)
    win.shown_at -= 2
    win._enter()
    assert marker.asked == [(sent.zh, sent.en, sent.en)]
    assert rich(f"<b>⋯</b>&nbsp;&nbsp;{html.escape(sent.en)}") in page_text(win)
    assert footer_buttons(win) == {"Use quick check": True, "Next  ⏎": False}  # no Back or Accept my answer either
    win._enter()  # Next waits for the grade
    win.accept_meaning()  # and so does A
    assert store.sentences_done(store.study_day()) == 0 and not win.sentence_try.accepted
    marker.graded.emit(2, translation.Grade(0.0, 0.0, "qwen4-35b-a3b"))  # not this answer's
    assert win.sentence_try.asked == 1
    marker.graded.emit(1, translation.Grade(0.75, 1.0, "qwen4-35b-a3b"))
    assert rich("<b>✓&nbsp;75%</b>") in page_text(win)
    # Back as well where the lesson's start left a page before the sentence, which varies
    assert footer_buttons(win) == {"Next  ⏎": True, **({"Back": True} if win.kept else {})}
    credit = win._sentence_credit()
    assert credit == shown_words(store, sent)
    win._enter()
    assert store.db.execute("SELECT typed, mark, accepted, score, grader FROM sentence_tries").fetchall() == [
        (sent.en, 1.0, 0, 0.75, "qwen4-35b-a3b")]
    assert {r[0] for r in store.db.execute("SELECT word_id FROM attempts WHERE via LIKE 'sentence:%'")} == {
        w for w in credit if store.memory(w).learned}


def test_an_answer_graded_nearly_right_can_be_accepted_and_keeps_its_percentage(app, store):
    from chinese_daily import translation
    from chinese_daily import window as window_module

    marker = Marker()
    win = window_module.LessonWindow(store, Settings(new_per_day=0, sentences_per_day=3, drawing=False, speech=False),
                                     Speech(), marker=marker)
    win.open()
    win.start()
    sent = a_sentence(store)
    win.session.queue = [Step("sentence", sent.id)]
    win.render()
    win.sentence_box.setText("something close")
    win.shown_at -= 2
    win._enter()
    marker.graded.emit(1, translation.Grade(0.5, 0.5, translation.NLI_MODEL))
    assert rich("<b>≈&nbsp;50%</b>") in page_text(win)
    assert footer_buttons(win) == {"Accept my answer  ·  A": True, "Next  ⏎": True, **({"Back": True} if win.kept else {})}
    win.accept_meaning()
    assert rich("<b>✓&nbsp;50%</b>") in page_text(win)
    win._enter()
    assert store.db.execute("SELECT mark, accepted, score, grader FROM sentence_tries").fetchall() == [
        (1.0, 1, 0.5, translation.NLI_MODEL)]


def test_use_quick_check_resolves_slow_sentence_grade_immediately_and_ignores_late_grade(app, store):
    from PySide6.QtWidgets import QPushButton

    from chinese_daily import translation
    from chinese_daily import window as window_module

    marker = Marker()
    win = window_module.LessonWindow(store, Settings(new_per_day=0, sentences_per_day=3, drawing=False, speech=False),
                                     Speech(), marker=marker)
    win.resize(900, 900)
    win.open()
    win.start()
    sent = a_sentence(store)
    win.session.queue = [Step("sentence", sent.id)]
    win.render()
    win.sentence_box.setText(sent.en)
    win._enter()
    assert win._grading() and win.sentence_try.asked == 1
    assert footer_buttons(win) == {"Use quick check": True, "Next  ⏎": False}

    # Click "Use quick check" to fall back immediately to local word grading
    btn = next(b for b in win.footer.findChildren(QPushButton) if b.text() == "Use quick check" and b.isVisibleTo(win))
    btn.click()
    assert not win._grading()
    assert win.sentence_try.asked is None
    assert win.sentence_try.grader == translation.WORDS
    assert win.sentence_try.mark == 1.0 and win.sentence_try.score == 1.0
    assert rich("<b>✓&nbsp;100%</b>") in page_text(win)
    assert footer_buttons(win) == {"Next  ⏎": True, **({"Back": True} if win.kept else {})}

    # Late async grade for the skipped request must be ignored
    marker.graded.emit(1, translation.Grade(0.0, 0.0, "slow-llm"))
    assert win.sentence_try.mark == 1.0 and win.sentence_try.score == 1.0
    assert win.sentence_try.grader == translation.WORDS

    win._enter()
    assert store.db.execute("SELECT typed, mark, score, grader FROM sentence_tries").fetchall() == [
        (sent.en, 1.0, 1.0, translation.WORDS)
    ]


def test_with_meanings_not_tested_a_sentence_is_only_shown(app, store):
    win = window(app, store, test_meaning=False)
    sent = a_sentence(store)
    win.session.queue = [Step("sentence", sent.id)]
    win.render()
    assert win.sentence_box is None
    win._enter()  # Show meaning
    assert html.escape(sent.en) in page_text(win) and "Your English" not in page_text(win)
    win._enter()
    assert store.sentences_done(store.study_day()) == 1
    assert store.db.execute("SELECT count(*) FROM sentence_tries").fetchone()[0] == 0


def test_sentence_grading_passes_course_meanings_and_shown_glosses(app, store):
    from chinese_daily import window as window_module

    class ContextMarker(Marker):
        def ask(self, zh, en, typed, *, glosses=None, meanings=None):
            self.asked.append((zh, en, typed, glosses, meanings))
            return len(self.asked)

    marker = ContextMarker()
    win = window_module.LessonWindow(
        store,
        Settings(new_per_day=0, sentences_per_day=3, drawing=False, speech=False),
        Speech(),
        marker=marker,
    )
    win.resize(900, 900)
    win.open()
    win.start()

    # Known sentence passes course meanings for taught words
    sent = a_sentence(store)
    win.session.queue = [Step("sentence", sent.id)]
    win.render()
    win.sentence_box.setText(sent.en)
    win._enter()
    assert len(marker.asked) == 1
    _zh, _en, _typed, got_glosses, got_meanings = marker.asked[0]
    assert got_glosses == {}
    expected_tokens = {text for text, wid, _r, _g in sent.tokens if wid and store.word(wid).meanings}
    assert expected_tokens and expected_tokens <= set(got_meanings)

    # i+1 sentence passes the on-screen gloss when visible, and omits it in listen-first mode
    known_ids = {m.word_id for m in store.all_memory()}
    cands = store.choose_sentences(20, [], allow_unknown=1)
    i1_sent = next(
        (s for s in cands if any(wid and wid not in known_ids for _t, wid, _r, _g in s.tokens)),
        None,
    )
    if i1_sent is not None:
        win.sentence = i1_sent
        win.listen_first = False
        win._sentence_peeked = False
        g_vis, m_vis = win._sentence_grade_context(i1_sent)
        unknown_texts = {
            text for text, wid, _r, _g in i1_sent.tokens
            if wid and wid not in known_ids
        }
        assert unknown_texts & set(g_vis)
        win.listen_first = True
        win._sentence_peeked = False
        g_hid, m_hid = win._sentence_grade_context(i1_sent)
        assert g_hid == {}
        assert m_hid  # taught meanings still supplied even when text is hidden
    win.close()
