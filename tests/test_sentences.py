"""A sentence's test: its English typed, marked loosely, and counted for the words it shows
(LessonWindow.render_sentence, Session.finish_sentence)."""

import html
import os
from datetime import timedelta

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from chinese_daily import meaning as mn  # noqa: E402
from chinese_daily.paths import CONTENT_DB  # noqa: E402
from chinese_daily.session import Session, Step  # noqa: E402
from chinese_daily.settings import Settings  # noqa: E402
from chinese_daily.store import Store  # noqa: E402

pytestmark = pytest.mark.skipif(not CONTENT_DB.exists(), reason="run tools/build_content.py first")


class Speech:
    def __getattr__(self, name):
        return lambda *a, **k: False


@pytest.fixture
def app():
    return QApplication.instance() or QApplication([])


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
    win.sentence_box.setText(sent.en)
    win._enter()  # within the pause after the page appears: nothing
    assert win.sentence_try is None
    win.shown_at -= 2
    win._enter()
    assert win.sentence_try.mark == 1.0 and "Your English" in page_text(win)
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
    from PySide6.QtWidgets import QPushButton
    assert "Accept my answer  ·  A" in [b.text() for b in win.footer.findChildren(QPushButton)]
    win.accept_meaning()  # the A key
    assert win.sentence_try.mark == 1.0 and win.sentence_try.accepted
    win._enter()
    assert store.db.execute("SELECT typed, mark, accepted FROM sentence_tries").fetchall() == [("zzz", 1.0, 1)]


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
