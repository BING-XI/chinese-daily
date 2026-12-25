"""A compound's characters come before it as new words, each as the compound reads it (Store.characters_of,
Session._bring_characters; their request of 2026-12-11, when 喜欢 came without 欢), and a compound with
a character in no word begun comes with other compounds of that character after it (Store.companions_of,
Session._bring_companions; their request of 2026-12-08)."""

from datetime import timedelta

import pytest

from chinese_daily.paths import CONTENT_DB
from chinese_daily.session import Session, Step
from chinese_daily.settings import Settings
from chinese_daily.store import Store

pytestmark = pytest.mark.skipif(not CONTENT_DB.exists(), reason="run tools/build_content.py first")

ZHEXIE, XIE = "L1-0468", "L4-0812"  # 这些; 些, an HSK 4 word
XIHUAN, XI, HUAN = "L1-0388", "C-喜", "C-欢"  # 喜欢; 喜 and 欢, which the HSK list has as no word
DE = "L2-0118"  # 得 de, as in 觉得


def wid(store, hanzi):
    return store.db.execute("SELECT id FROM c.words WHERE hanzi=? AND source='hsk' ORDER BY ord", (hanzi,)).fetchone()[0]


def begin(store, *hanzi):
    for h in hanzi:
        store.learn(wid(store, h), store.study_day() - timedelta(days=5))


def test_a_character_the_hsk_list_has_as_no_word_has_an_entry_of_its_own(store):
    huan = store.word(HUAN)
    assert (huan.hanzi, huan.pinyin, huan.level) == ("欢", "huān", 0)  # 喜欢 says it without its tone
    assert "happy" in huan.answers()
    assert store.word(XI).pinyin == "xǐ"
    count = store.db.execute("SELECT count(*) FROM c.words WHERE hanzi='觉' AND source='char'").fetchone()[0]
    assert count == 0  # the HSK list has 觉 jiào, to sleep: no entry for the jué of 觉得
    assert not any(w.startswith("C-") for w in store.next_new(30))  # never a new word in course order


def test_a_compounds_characters_come_before_it_as_it_reads_them(store):
    begin(store, "这", "那", "一", "有")
    assert store.characters_of(ZHEXIE) == [XIE]  # the course's own word, from any level
    assert store.characters_of(XIHUAN) == [XI, HUAN]  # else the character's own entry
    assert [store.hanzi(w) for w in store.characters_of(wid(store, "觉得"))] == ["得"]  # 得 de, as 觉得 reads it
    store.learn(DE, store.study_day())
    assert store.characters_of(wid(store, "觉得")) == []  # 觉 alone is jiào, to sleep: not the jué of 觉得
    store.learn(XI, store.study_day())
    assert store.characters_of(XIHUAN) == [HUAN]  # one begun comes no more


def test_a_compound_with_a_new_character_brings_others_with_it_after_it(store):
    begin(store, "这", "那", "一", "有")
    store.owe_companions(store.characters_of(ZHEXIE), ZHEXIE, store.study_day())
    store.learn(XIE, store.study_day())  # 些 came before 这些
    store.learn(ZHEXIE, store.study_day())
    found = [store.hanzi(w) for w in store.companions_of(ZHEXIE)]
    assert found == ["一些", "那些", "有些"]  # up to three compounds, in course order


def test_only_compounds_of_known_characters_come(store):
    store.learn(DE, store.study_day() - timedelta(days=5))
    store.learn(wid(store, "觉得"), store.study_day())
    found = [store.hanzi(w) for w in store.companions_of(wid(store, "觉得"))]
    assert all(set(h) <= {"觉", "得"} for h in found)  # no compound with a character not begun
    store.learn(XI, store.study_day())
    store.learn(HUAN, store.study_day())
    store.learn(XIHUAN, store.study_day())
    assert store.companions_of(XIHUAN) == []  # 喜 and 欢 are in words begun: nothing to bring


def test_the_characters_pages_come_before_the_compounds_and_the_others_after(store):
    settings = Settings(new_per_day=0, sentences_per_day=0)
    begin(store, "这", "那", "一", "有")
    session = Session(store, settings)
    store.add_extra_new(session.day, 1)  # 这些's page, as Learn 1 more word brings it
    session.queue.insert(0, Step("intro", ZHEXIE))
    assert session.current() == Step("intro", XIE)
    assert session.queue[1] == Step("intro", ZHEXIE)
    assert store._day_row(session.day)[2] == 2  # 些 on top of the one asked for
    session.finish_intro()
    restarted = Session(store, settings)  # between 些's page and 这些's: 这些 is the next new word
    assert [st.ref for st in restarted.queue if st.kind == "intro"] == [ZHEXIE]
    assert session.current() == Step("intro", ZHEXIE)
    session.finish_intro()
    assert store._day_row(session.day)[2] == 5  # and three compounds after it
    intros = [store.hanzi(st.ref) for st in session.queue[:3]]
    assert intros == ["一些", "那些", "有些"] and all(st.kind == "intro" for st in session.queue[:3])
    restarted = Session(store, settings)  # none of them begun yet: they are still the next new words
    assert [store.hanzi(st.ref) for st in restarted.queue if st.kind == "intro"] == intros


def test_xihuan_comes_after_xi_and_huan(store):
    settings = Settings(new_per_day=0, sentences_per_day=0)
    session = Session(store, settings)
    session.queue.insert(0, Step("intro", XIHUAN))
    session.current()
    assert [st.ref for st in session.queue[:3]] == [XI, HUAN, XIHUAN]


def test_characters_owed_with_a_compound_already_begun_come_unasked_once_a_day(store):
    settings = Settings(new_per_day=0, sentences_per_day=0)
    begin(store, "喜欢")  # begun before its characters came first
    day = store.study_day()
    store.owe_companions([XI, HUAN], XIHUAN, day - timedelta(days=1))
    session = Session(store, settings)
    assert session.queue[:2] == [Step("intro", XI), Step("intro", HUAN)]  # before any test of 喜欢
    assert store._day_row(day)[2] == 2  # on top of the day's new words
    again = Session(store, settings)  # a round rebuilt the same day counts them once
    assert [st.ref for st in again.queue if st.kind == "intro"] == [XI, HUAN]
    assert store._day_row(day)[2] == 2
    store.add_extra_new(day, 1)  # Learn 1 more word still brings one more
    assert len([st for st in Session(store, settings).queue if st.kind == "intro"]) == 3


def test_a_word_brought_with_a_compound_counts_for_no_level_reached(store):
    begin(store, "这", "那", "一", "有", "地")  # 地 de, HSK 1
    store.owe_companions(store.characters_of(ZHEXIE), ZHEXIE, store.study_day())
    store.learn(XIE, store.study_day())  # 些, an HSK 4 word
    store.learn(ZHEXIE, store.study_day())
    assert store._level_reached() == 1


def test_bring_characters_only_owes_fresh_and_late_characters_precede_other_readings(store):
    day = store.study_day()
    begin(store, "这", "那", "一", "有", "地")  # 地 de begun -> 地 dì is in other_readings()
    s = Session(store, Settings(new_per_day=0, sentences_per_day=0))
    # XIE already waiting as a regular new-word step: pulling it before ZHEXIE must NOT mark it as a companion
    s.queue = [Step("intro", ZHEXIE), Step("intro", XIE)]
    assert s.current() == Step("intro", XIE)
    assert store.db.execute("SELECT count(*) FROM companions WHERE word_id=?", (XIE,)).fetchone() == (0,)
    # Late characters owed with a begun compound must not be crowded out by other_readings()
    begin(store, "喜欢")
    store.owe_companions([XI, HUAN], XIHUAN, day - timedelta(days=1))
    assert store.next_new(2) == [XI, HUAN]
