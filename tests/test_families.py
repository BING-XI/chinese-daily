"""Family tests (families.py): pages testing together the words begun that share a character, a
part, or a kind."""

import os
from datetime import timedelta

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest  # noqa: E402

from chinese_daily import families as fam  # noqa: E402
from chinese_daily.paths import CONTENT_DB  # noqa: E402
from chinese_daily.session import Attempt, Session  # noqa: E402
from chinese_daily.settings import Settings  # noqa: E402
from chinese_daily.store import Store  # noqa: E402

pytestmark = pytest.mark.skipif(not CONTENT_DB.exists(), reason="run tools/build_content.py first")

SHENME, ZENME, GONGZUO, XIANG, ZUOTIAN, SHUI = "L1-0328", "L1-0460", "L1-0124", "L1-0400", "L1-0495", "L1-0325"
# 什么, 怎么, 工作, 想, 昨天, 谁


@pytest.fixture
def store(tmp_path, monkeypatch):
    monkeypatch.setattr(fam, "FAMILIES_A_DAY", 3)  # the tests' conftest keeps them out of other tests
    return Store(progress_path=tmp_path / "p.sqlite")


def begin(store, *ids, days_ago=3):
    for wid in ids:
        store.learn(wid, store.study_day() - timedelta(days=days_ago))


def test_every_word_of_a_kind_is_a_course_word_of_one_reading(store):
    """A word listed without its reading must not take in a word of another reading: until
    2026-12-05 哪, 好 and 看 also stood for 哪 na (a particle), 好 hào and 看 kān."""
    from chinese_daily import pinyin as py

    for fid, _name, listed in fam.kinds():
        for entry in listed:
            said = {py.to_numbered(store.word(wid).pinyin) for wid in fam.resolve(store, entry)}
            assert len(said) == 1, f"{fid}: {entry} {said or 'is no course word'}"


def test_families_gather_the_words_begun_by_character_part_and_kind(store):
    begin(store, SHENME, ZENME, GONGZUO, XIANG, "L2-0389")  # and 那么 (not a question word)
    found = {f.id: {store.word(w).hanzi for w in f.words} for f in fam.families(store)}
    assert found["char:么"] == {"什么", "怎么", "那么"}
    assert found["part:乍"] == {"怎么", "工作"}  # 怎 and 作
    assert found["part:心"] == {"怎么", "想"}  # and 忄 counts as 心
    assert found["kind:question-words"] == {"什么", "怎么"}
    assert "char:工" not in found  # one word begun is no family
    assert "part:厶" not in found  # the same words as 么's
    names = {f.id: f.name for f in fam.families(store)}
    assert names["char:么"] == "Words with 么 me" and names["part:心"] == "Words with the part 心 or 忄"


def test_a_family_a_new_word_joins_is_tested_first_and_again_only_when_another_joins(store):
    day = store.study_day()
    begin(store, SHENME, GONGZUO, XIANG, ZUOTIAN)
    store.introduce(ZENME, day)  # 怎么, new today: it joins 么, 乍, 心 and the question words
    due = [f.id for f in fam.due(store, day)]
    # the question words (什么, 怎么: 么's family has the same words), then 乍 (工作, 昨天) and 心 (想)
    assert due == ["kind:question-words", "part:乍", "part:心"]
    for fid in due:
        f = fam.find(store, fid)
        store.family_tested(f.id, list(f.words), day)
    assert fam.due(store, day) == []  # three a day
    tomorrow = day + timedelta(days=1)
    left = [f.id for f in fam.due(store, tomorrow)]
    assert left == []  # 什 and 作 share only 亻, which makes no family (NO_FAMILY)
    begin(store, SHUI, days_ago=0)  # 谁 joins the question words
    assert "kind:question-words" in [f.id for f in fam.due(store, tomorrow)]


def test_a_family_comes_back_after_family_days(store):
    day = store.study_day()
    begin(store, SHENME, ZENME)  # the question words; 么 and its part 厶 have the same words, so no family
    assert {f.id for f in fam.families(store)} == {"kind:question-words"}
    for f in fam.families(store):
        store.family_tested(f.id, list(f.words), day)
    assert fam.due(store, day + timedelta(days=fam.FAMILY_DAYS - 1)) == []
    assert {f.id for f in fam.due(store, day + timedelta(days=fam.FAMILY_DAYS))} == {"kind:question-words"}


def test_a_family_page_tests_its_words_together_and_brings_nothing_back(store):
    day = store.study_day()
    begin(store, SHENME, ZENME)  # the question words, one page
    s = Session(store, Settings(new_per_day=0, sentences_per_day=0))
    while s.current().kind == "test" and not s.current().family:
        s.answer_group([Attempt(1.0)] * len(s.group()))
    page = s.group()
    assert page and all(st.family == page[0].family and st.practice for st in page)
    assert len(page) == len(fam.find(store, page[0].family).words) == 2
    s.answer_group([Attempt(0.0), Attempt(0.0)])  # both wrong: neither comes back for it
    assert not any(st.family == page[0].family for st in s.queue)
    assert store.db.execute("SELECT count(*) FROM family_tests WHERE day=?", (day.isoformat(),)).fetchone()[0] == 1


def test_a_family_page_is_titled_by_what_its_words_share(store):
    from PySide6.QtWidgets import QApplication

    from chinese_daily import window as window_module

    app = QApplication.instance() or QApplication([])

    class Speech:
        def __getattr__(self, name):
            return lambda *a, **k: False

    begin(store, SHENME, ZENME)
    win = window_module.LessonWindow(store, Settings(new_per_day=0, sentences_per_day=0, drawing=False), Speech())
    win.resize(900, 900)
    win.open()
    win.start()
    while not win.session.current().family:
        win.session.answer_group([Attempt(1.0)] * len(win.session.group()))
        win.render()
    app.processEvents()
    assert win.title.text() in ("Question words", "Words with 么 me", "Words with the part 心 or 忄")
    assert len(win.inputs) == 2


def test_a_syllable_the_words_on_a_page_share_is_typed_once(store):
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication

    from chinese_daily import window as window_module

    app = QApplication.instance() or QApplication([])

    class Speech:
        def __getattr__(self, name):
            return lambda *a, **k: False

    begin(store, "L1-0492", "L1-0494")  # 最 zuì and 最后 zuìhòu: the words with 最, one page
    win = window_module.LessonWindow(store, Settings(new_per_day=0, sentences_per_day=0, drawing=False), Speech())
    win.resize(900, 900)
    win.open()
    win.start()
    while not win.session.current().family:
        win.session.answer_group([Attempt(1.0)] * len(win.session.group()))
        win.render()
    app.processEvents()
    assert [w.hanzi for w in win.tested] == ["最", "最后"]
    (zui, zui_meanings), (zuihou, zuihou_meanings) = win.inputs
    assert zuihou.linked == {0} and zuihou.boxes() == [zuihou.syllables[1], zuihou.tones[1]]
    zui.setFocus()
    QTest.keyClicks(win.focusWidget(), "zui4")
    assert zuihou.syllables[0].text() == "zui" and zuihou.tones[0].text() == "4"  # shown, not typed again
    assert zuihou.blank()  # hòu is still to type
    zui_meanings[0].setFocus()
    QTest.keyClicks(win.focusWidget(), "most")
    win._enter_on_test()  # on to the next box to type in: hòu's
    assert win.focusWidget() is zuihou.syllables[1]
    QTest.keyClicks(win.focusWidget(), "hou4")
    zuihou_meanings[0].setText("finally")
    assert zuihou.text() == "zui4 hou4"
    win.shown_at -= 10
    win._check_by_hand()
    assert [r.pinyin for r in win.results] == ["zui4", "zui4 hou4"] and all(r.pinyin_ok for r in win.results)


def test_a_word_whose_syllables_are_all_shown_takes_no_typing():
    from PySide6.QtWidgets import QApplication

    from chinese_daily.pinyin_boxes import PinyinBoxes

    QApplication.instance() or QApplication([])
    zuihou, zui = PinyinBoxes(2), PinyinBoxes(1)  # 最后 first, then 最
    zui.link(0, zuihou, 0)
    assert zui.boxes() == [] and not zui.blank() and zui.syllables[0].isReadOnly()
    zuihou.setText("zui4 hou4")
    assert zui.text() == "zui4"
    zui.setText("zuo4")  # a paste leaves a syllable shown from another word as it is
    assert zui.text() == "zui4"


def test_a_characters_family_is_titled_with_the_readings_its_words_give_it(store):
    begin(store, "L1-0070", "L1-0071")  # 地点 dìdiǎn and 地方 dìfang; Make Me a Hanzi lists 地 as de
    assert fam.find(store, "char:地").name == "Words with 地 dì"


DA, TIAN, TAI, QU, NENG, NI, TA = "L1-0061", "L1-0359", "L1-0358", "L1-0302", "L1-0270", "L1-0271", "L1-0354"
# 大, 天, 太, 去, 能, 你, 他


def test_a_part_that_means_nothing_there_or_is_in_too_many_characters_makes_no_family(store):
    begin(store, QU, NENG, SHENME, NI, TA)  # 厶 in 去, 能 and 么; 亻 in 你, 他 and 什
    ids = {f.id for f in fam.families(store)}
    assert "part:厶" not in ids and "part:人" not in ids
    assert all(f.id.split(":")[1] not in fam.NO_FAMILY for f in fam.families(store) if f.kind == "part")


def test_the_word_that_is_a_part_belongs_to_the_parts_family(store):
    begin(store, TIAN, TAI)
    assert {store.word(w).hanzi for w in fam.find(store, "part:大").words} == {"天", "太"}
    begin(store, DA)
    assert [store.word(w).hanzi for w in fam.find(store, "part:大").words] == ["大", "天", "太"]  # in course order


def test_no_title_of_a_kind_is_taken_for_one_of_its_words(store):
    """The title is on the page while its words are tested, so the meaning test must not take it,
    or a piece of it, for one of them, except for a word that names the kind itself. Until
    2026-12-05 this compared the title with each meaning word for word, which let "Days" through
    for 后天 (day after tomorrow) and "Time words" for 时间, both of which the test takes."""
    import re

    from chinese_daily import meaning as mn

    own = {"family": {"家人", "家庭"}, "colours": {"颜色", "彩色"}, "food": {"食物"}, "clock": {"钟"},
           "measure-words": {"个"}, "body": {"身体"}, "animals": {"动物"}, "weather": {"天气"},
           "clothes": {"衣服"}, "sport": {"运动"}, "feelings": {"感觉"}, "money": {"钱"}}
    for fid, name, listed in fam.kinds():
        pieces = {name} | {p.strip() for p in re.split(r"[:,]| and ", name) if p.strip()}
        for entry in listed:
            for wid in fam.resolve(store, entry):
                w = store.word(wid)
                taken = [p for p in pieces if mn.grade_box(w.answers(), p, w.uses) >= 1]
                assert not taken or w.hanzi in own.get(fid, set()), f"{name}: {taken} taken for {w.hanzi}"


def test_a_new_words_first_test_does_not_split_a_familys_page(store):
    day = store.study_day()
    store.learn(SHENME, day)
    store.learn(ZENME, day)  # passed today, so not due: the question words' page is the whole round
    s = Session(store, Settings(new_per_day=0, sentences_per_day=0))
    assert [st.family for st in s.queue if st.kind == "test"] == ["kind:question-words"] * 2
    s.learn_more(3)  # two words were begun today, so this is one more
    assert s.current().kind == "intro" and sum(st.kind == "intro" for st in s.queue) == 1
    new = s.current().ref
    s.finish_intro()
    kinds = [(st.family, st.ref == new) for st in s.queue if st.kind == "test"]
    assert kinds[:3] == [("kind:question-words", False)] * 2 + [(None, True)]  # the family whole, then the new word
    assert len(s.group()) == 2


def test_a_result_says_whether_the_word_comes_again_in_this_round(store):
    begin(store, SHENME, ZENME)  # due, and a family
    s = Session(store, Settings(new_per_day=0, sentences_per_day=0))
    first = s.current()
    assert not first.family and s.preview(first, 0.0).returns  # a first miss comes back
    assert s.answer(0.0).returns
    seen = False
    while s.current().ref != first.ref or s.current().family:
        page = s.group()
        if page[0].family:  # a family's page brings nothing back, whatever is missed on it
            seen = True
            assert [st.ref for st in page] == [SHENME, ZENME]  # whole: the word missed comes back after it
            assert s.preview(page[1 - page.index(next(st for st in page if st.ref == first.ref))], 0.0).returns is False
            assert s.preview(next(st for st in page if st.ref == first.ref), 0.0).returns  # its own test is waiting
        s.answer_group([Attempt(1.0)] * len(page))
    assert seen
    # a second miss comes back too, until the word passes (since 2026-12-06; from 2026-12-03 it was out
    # of tries for the day)
    assert s.preview(s.current(), 0.0).returns
    assert s.answer(0.0).returns


def test_er_title_modern_radicals_and_unambiguous_kind_entries(store):
    # Every entry in content/families.toml resolves to one intended word (no unrelated [[own]] homographs)
    for fid, _name, listed in fam.kinds():
        for entry in listed:
            ids = fam.resolve(store, entry)
            assert len(ids) == 1, (fid, entry, ids)
    # char:儿 title does not repeat neutral erhua "er" alongside "ér"
    erzi = store.db.execute("SELECT id FROM c.words WHERE hanzi='儿子' AND source='hsk'").fetchone()[0]
    yidianr = store.db.execute("SELECT id FROM c.words WHERE hanzi='一点儿' AND source='hsk'").fetchone()[0]
    begin(store, erzi, yidianr)
    er_fam = fam.find(store, "char:儿")
    assert er_fam is not None and "er, ér" not in er_fam.name and "ér" in er_fam.name
    # Modern simplified radical forms 艹 and 纟 are used as visible labels instead of archaic 艸/糸
    caos = [r[0] for r in store.db.execute(
        "SELECT id FROM c.words WHERE hanzi IN ('茶', '花', '草') AND source='hsk'").fetchall()]
    begin(store, *caos)
    grass = fam.find(store, "part:艹")
    assert grass is not None and "艹" in grass.name and "艸" not in grass.name
