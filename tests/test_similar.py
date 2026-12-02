"""Groups of similar words (content/similar.toml): the content itself, when a group is taught and
tested, and its pages."""

import os
import re
from datetime import timedelta

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from chinese_daily.memory import Memory  # noqa: E402
from chinese_daily.paths import CONTENT_DB  # noqa: E402
from chinese_daily.session import QUIZ_GAP, SIMILAR_GAPS, Attempt, Session  # noqa: E402
from chinese_daily.settings import Settings  # noqa: E402
from chinese_daily.store import NEW_SIMILAR, Example, Store, load_similar  # noqa: E402
from chinese_daily.tts import Speaker, find_example, sentence_words  # noqa: E402

pytestmark = pytest.mark.skipif(not CONTENT_DB.exists(), reason="run tools/build_content.py first")

DAO, LAI, QU = "L1-0064", "L1-0205", "L1-0302"  # 到, 来, 去: the group "come-go-arrive"
SHI, ZAI = "L1-0337", "L1-0455"  # 是, 在: in "be"
HE, YE = "L1-0145", "L1-0425"  # 和, 也: in "and"


@pytest.fixture
def store(tmp_path):
    return Store(progress_path=tmp_path / "p.sqlite")


def learn(store, *ids, days_ago=0):
    for wid in ids:
        store.learn(wid, store.study_day() - timedelta(days=days_ago))


def session(store):
    return Session(store, Settings(new_per_day=0, sentences_per_day=0))


# ---------------------------------------------------------------- the content
def test_the_groups_agree_with_the_course(store):
    """Every word is a course word with the characters given; every example has one gap, filled
    only by words of its group, with their pinyin; and every word fills at least two gaps."""
    import tomllib

    from chinese_daily.paths import CONTENT_DIR

    raw = tomllib.loads((CONTENT_DIR / "similar.toml").read_text(encoding="utf-8"))["group"]
    groups = load_similar()
    assert len(groups) == len(raw) and len({g.id for g in groups}) == len(groups)
    for g, r in zip(groups, raw):
        assert len(g.words) >= 2 and len(set(g.words)) == len(g.words), g.id
        words = {wid: store.word(wid) for wid in g.words}
        for wid, hanzi, use in r["words"]:
            assert words[wid].hanzi == hanzi and use, (g.id, wid)
        by_hanzi = {w.hanzi: w for w in words.values()}
        gaps = dict.fromkeys(g.words, 0)
        for ex in g.examples:
            assert ex.zh.count("[") == ex.pinyin.count("[") == 1 and ex.en, ex.zh
            fits, readings = ex.parts()[1], ex.pinyin_parts()[1]
            assert len(fits) == len(readings), ex.zh
            for hanzi, reading in zip(fits, readings):
                w = by_hanzi[hanzi]
                assert re.sub(r"[\s']", "", reading.lower()) == re.sub(r"[\s']", "", w.pinyin.lower()), ex.zh
                gaps[w.id] += 1
        if g.examples:  # a group without examples has its page only
            assert min(gaps.values()) >= 2, (g.id, gaps)


def test_each_sentence_is_read_with_its_pinyin():
    """Filled with each word that fits, each sentence's pinyin divides into words that line up with
    its characters, so its clip says what the course writes (长 cháng, 东西 dōngxi)."""
    for g in load_similar():
        for ex in g.examples:
            for hanzi in ex.parts()[1]:
                zh, pinyin = ex.filled(hanzi)
                assert sentence_words(zh, pinyin), (zh, pinyin)
                assert find_example(ex.clip(hanzi)) == (zh, pinyin)


def test_a_gap_inside_a_word_keeps_the_apostrophe():
    ex = Example("我今年十[二]岁。", "Wǒ jīnnián shí[èr] suì.", "I'm twelve.")
    assert ex.filled("二") == ("我今年十二岁。", "Wǒ jīnnián shí'èr suì.")
    assert sentence_words(*ex.filled("二")) == [("我", ["wǒ"]), ("今年", ["jīn", "nián"]), ("十二", ["shí", "èr"]),
                                                ("岁", ["suì"])]


def test_erhua_takes_its_character():
    assert sentence_words("你去哪儿？", "Nǐ qù nǎr?") == [("你", ["nǐ"]), ("去", ["qù"]), ("哪儿", ["nǎ", "er"])]
    assert sentence_words("你去哪儿？", "Nǐ qù nǎ?") is None  # a character left over


def test_a_sentences_readings_hold_only_while_it_is_read():
    """The course's readings are forced while a sentence is read, then undone, so 长 cháng in one
    sentence doesn't make it cháng in another (长大 zhǎngdà)."""
    import logging

    import jieba
    import jieba.posseg as psg
    from pypinyin import Style, lazy_pinyin, load_phrases_dict

    jieba.setLogLevel(logging.WARNING)
    speaker = Speaker.__new__(Speaker)  # without the voice model
    speaker.jieba, speaker.load_phrases_dict = jieba, load_phrases_dict

    def read(text):
        return [p for w in psg.lcut(text) for p in lazy_pinyin(w.word, style=Style.TONE3, neutral_tone_with_five=True)]

    zh = "我找了很长时间。"
    before, total = read(zh), jieba.dt.total
    with speaker._forced_words(sentence_words(zh, "Wǒ zhǎo le hěn cháng shíjiān.")):
        assert read(zh)[4] == "chang2"
    assert read(zh) == before and jieba.dt.total == total


# ---------------------------------------------------------------- when groups are taught
def test_a_group_without_examples_has_its_page_and_no_test(store):
    """没 and 没有 mean the same, so no sentence fits one of them alone: their group explains
    them on its page and is never tested."""
    mei, meiyou = "L1-0232", "L1-0236"
    learn(store, mei, meiyou)
    day = store.study_day()
    assert store.due_similar(day) == ["not-have"]
    s = session(store)
    assert [(st.kind, st.ref) for st in s.queue] == [("similar", "not-have")]
    s.finish_similar()
    assert store.taught("not-have") == [mei, meiyou] and s.current().kind == "done"
    assert store.due_similar(day) == [] and store.due_similar(day + timedelta(days=30)) == []


def test_a_group_begins_once_two_of_its_words_are_learned(store):
    learn(store, DAO)
    store.introduce(LAI, store.study_day())  # begun, not yet learned
    assert store.due_similar(store.study_day()) == []
    learn(store, LAI)
    assert store.due_similar(store.study_day()) == ["come-go-arrive"]
    assert store.similar_words("come-go-arrive") == [DAO, LAI]
    assert store.status(0).similar == 1


def test_at_most_a_few_groups_are_taught_for_the_first_time_a_day(store):
    learn(store, DAO, LAI, SHI, ZAI, HE, YE)
    day = store.study_day()
    first = store.due_similar(day)
    assert len(first) == NEW_SIMILAR == 2
    store.teach(first[0], store.similar_words(first[0]), day)
    assert store.due_similar(day) == first  # the one taught is due until it passes
    assert len(store.due_similar(day + timedelta(days=1))) == 3  # and the next day there is room


def test_the_page_comes_first_then_the_test_which_passes_like_a_word(store):
    learn(store, DAO, LAI)
    s = session(store)
    assert [(st.kind, st.ref) for st in s.queue] == [("similar", "come-go-arrive")]
    assert s.similar_left == 1 and s.words_left == 0
    s.finish_similar()
    assert store.taught("come-go-arrive") == [DAO, LAI]
    step = s.current()
    assert step.kind == "test" and step.direction == "similar" and step.first_test
    assert s.group() == [step]  # one group a page
    outcome = s.answer_group([Attempt(1.0, direction="similar")])[0]
    assert not outcome.passed  # a group's first day needs two right, as a new word's does
    outcome = s.answer_group([Attempt(1.0, direction="similar")])[0]
    assert outcome.passed and outcome.next_test == s.day + timedelta(days=1)
    assert s.current().kind == "done"
    mem = store.memory("come-go-arrive", "similar")
    assert mem.learned and not mem.due(s.day) and mem.due(s.day + timedelta(days=1))
    assert store.memory(DAO).learned and store.attempts("come-go-arrive", s.day, direction="similar") == [1.0, 1.0]


def test_a_group_due_again_is_tested_without_its_page(store):
    learn(store, DAO, LAI)
    day = store.study_day()
    store.teach("come-go-arrive", [DAO, LAI], day - timedelta(days=3))
    store.save_memory(Memory("come-go-arrive", day - timedelta(days=3), 1.7, day - timedelta(days=3), 1.0),
                      "similar")
    s = session(store)
    assert [(st.kind, st.direction) for st in s.queue] == [("test", "similar")]
    assert not s.queue[0].first_test


def test_a_word_learned_today_brings_its_group_back_with_it(store):
    learn(store, DAO, LAI, days_ago=0)
    day = store.study_day()
    store.teach("come-go-arrive", [DAO, LAI], day - timedelta(days=1))
    store.save_memory(Memory("come-go-arrive", day - timedelta(days=1), 4, day, 2.0), "similar")
    store.introduce(QU, day)  # 去, not yet passed
    s = session(store)
    assert [(st.kind, st.ref) for st in s.queue] == [("test", QU)]
    s.answer(1.0)
    assert {st.ref for st in s.queue if st.follow} == {DAO, LAI}  # they fill the gap before 去 comes back
    while s.queue[0].follow:
        s.answer(1.0)
    s.answer(1.0)  # 去 is learned
    assert [(st.kind, st.ref) for st in s.queue] == [("similar", "come-go-arrive")]
    s.finish_similar()
    assert store.taught("come-go-arrive") == [DAO, LAI, QU]
    assert s.current().direction == "similar"


def test_the_page_of_a_group_replaces_its_waiting_test(store):
    """A word learned while the group's test waits: the test after the page takes its place."""
    learn(store, DAO, LAI, days_ago=3)
    day = store.study_day()
    store.teach("come-go-arrive", [DAO, LAI], day - timedelta(days=3))
    store.save_memory(Memory("come-go-arrive", day - timedelta(days=3), 1.7, day - timedelta(days=3), 1.0),
                      "similar")
    store.introduce(QU, day)
    store.record_attempt(QU, day, 1.0)  # right once already: one more right try learns it
    s = session(store)
    s.queue = [st for st in s.queue if st.ref in (QU, "come-go-arrive")]
    assert [(st.ref, st.direction) for st in s.queue] == [(QU, "read"), ("come-go-arrive", "similar")]
    s.answer(1.0)
    assert [st.kind for st in s.queue] == ["test", "similar"]
    s.queue.insert(0, s.queue.pop())  # the page, read before the waiting test
    s.finish_similar()
    assert sum(st.ref == "come-go-arrive" for st in s.queue) == 1


def test_a_test_gives_sentences_for_the_learned_words_only(store):
    learn(store, DAO, LAI)
    s = session(store)
    hanzi = {DAO: "到", LAI: "来"}
    for _ in range(20):
        gaps = s.gaps("come-go-arrive")
        assert len(gaps) == SIMILAR_GAPS
        for ex, fits in gaps:
            assert fits and set(fits) <= {DAO, LAI}
            assert ex.parts()[1] == [hanzi[fits[0]]]  # no sentence for 去, not yet learned


def test_words_meaning_the_same_both_fill_a_gap(store):
    learn(store, "L1-0192", "L1-0194", "L1-0195")  # 看, 看到, 看见
    s = session(store)
    both = [fits for _ in range(30) for _ex, fits in s.gaps("look-see") if len(fits) > 1]
    assert both and all(fits == ["L1-0194", "L1-0195"] for fits in both)


# ---------------------------------------------------------------- the pages
class SilentSpeech:
    voice = "zf_001"

    def __getattr__(self, name):
        return lambda *a, **k: False


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


class RecordingSpeech(SilentSpeech):
    def __init__(self):
        self.prefetched, self.played = [], []

    def prefetch(self, items):
        self.prefetched += items

    def play_all(self, items):
        self.played.append(list(items))


def window(app, store, speech=None):
    from chinese_daily import window as window_module

    win = window_module.LessonWindow(store, Settings(new_per_day=0, sentences_per_day=0, drawing=False),
                                     speech or SilentSpeech())
    win.resize(820, 860)
    win.open()
    win.start()
    app.processEvents()
    return win


def page_text(win):
    return " ".join(w.text() for w in win.scroll.widget().findChildren(type(win.title)))


def test_the_page_teaches_each_word_then_the_test_fills_gaps(app, store):
    learn(store, DAO, LAI)
    win = window(app, store)
    group = store.similar_group("come-go-arrive")
    text = page_text(win)
    assert win.title.text() == "Similar words" and "comparison left" in win.count.text()
    assert group.uses[DAO][:20] in text and group.uses[LAI][:20] in text
    win._enter()  # Got it
    assert win.direction == "similar" and len(win.gaps) == SIMILAR_GAPS
    assert win.title.text() == "First comparison"
    assert "＿＿" in page_text(win)
    for gap in win.gaps:  # the number keys fill the first empty gap
        win._pick_key([w.id for w in win.choices].index(gap.fits[0]) + 1)
    assert all(g.picked for g in win.gaps)
    win._enter()  # too soon after the test appeared
    assert not win.gaps_checked
    win.shown_at -= 1.0
    win._enter()
    assert win.gaps_checked and "100%" in page_text(win)
    win._enter()  # Next
    assert store.attempts("come-go-arrive", store.study_day(), direction="similar") == [1.0]
    assert win.direction == "similar" and not win.gaps_checked  # tested again: a first day needs two


def test_a_wrong_word_shows_the_right_one_and_the_answer_given(app, store):
    learn(store, DAO, LAI)
    win = window(app, store)
    win._enter()
    for i, gap in enumerate(win.gaps):
        wrong = next(w.id for w in win.choices if w.id not in gap.fits)
        win._pick(i, wrong if i == 0 else gap.fits[0])
    win.shown_at -= 1.0
    win._check_by_hand()
    text = page_text(win)
    assert "Your answer" in text and f"{int(100 * (SIMILAR_GAPS - 1) / SIMILAR_GAPS)}%" in text
    assert store.similar_group("come-go-arrive").uses[DAO][:20] in text  # what each word is for, again


def test_the_sentences_are_read_out_once_checked(app, store):
    """The test makes the sentences' clips ahead but plays them only once checked, since they say
    the answers; then it reads each sentence as shown, with the right word in its gap."""
    learn(store, DAO, LAI)
    speech = RecordingSpeech()
    win = window(app, store, speech)
    win._enter()  # Got it
    clip = {(gap.example.zh, wid): ("example", gap.example.clip(store.word(wid).hanzi))
            for gap in win.gaps for wid in gap.fits}
    assert set(speech.prefetched) == set(clip.values())
    speech.played.clear()
    for i, gap in enumerate(win.gaps):
        wrong = next(w.id for w in win.choices if w.id not in gap.fits)
        win._pick(i, wrong if i == 0 else gap.fits[-1])
    assert not speech.played
    win.shown_at -= 1.0
    win._check_by_hand()
    read = [clip[gap.example.zh, gap.fits[0] if i == 0 else gap.fits[-1]] for i, gap in enumerate(win.gaps)]
    assert speech.played == [read] and win.audio_refs == read  # R reads them again


def test_a_word_page_shows_its_similar_words(app, store):
    learn(store, DAO, LAI)
    win = window(app, store)
    win.render_word(DAO)
    text = page_text(win)
    assert "SIMILAR WORDS: TO COME, TO GO, TO ARRIVE" in text
    assert store.similar_group("come-go-arrive").uses[LAI][:20] in text


def test_numbers_typed_in_a_box_stay_there(app, store):
    """The number keys fill a comparison's gaps, but tone numbers typed into a box are typed."""
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest

    learn(store, "L1-0380", days_ago=3)  # 我, due for reading
    win = window(app, store)
    pinyin, _meaning = win.inputs[0]
    win.activateWindow()
    pinyin.setFocus()
    app.processEvents()
    QTest.keyClicks(pinyin, "wo3")
    QTest.keyClick(pinyin, Qt.Key_3)
    assert pinyin.text() == "wo33"
