"""A compound with a character in no word begun comes with other compounds of that character and the
character's own word (Store.companions_of, Session._bring_companions; their request of 2026-12-08)."""

from datetime import timedelta

import pytest

from chinese_daily.paths import CONTENT_DB
from chinese_daily.session import Session, Step
from chinese_daily.settings import Settings
from chinese_daily.store import Store

pytestmark = pytest.mark.skipif(not CONTENT_DB.exists(), reason="run tools/build_content.py first")

ZHEXIE, XIE = "L1-0468", "L4-0812"  # 这些; 些, an HSK 4 word


@pytest.fixture
def store(tmp_path):
    return Store(progress_path=tmp_path / "p.sqlite")


def wid(store, hanzi):
    return store.db.execute("SELECT id FROM c.words WHERE hanzi=? AND source='hsk' ORDER BY ord", (hanzi,)).fetchone()[0]


def begin(store, *hanzi):
    for h in hanzi:
        store.learn(wid(store, h), store.study_day() - timedelta(days=5))


def test_a_compound_with_a_new_character_brings_others_with_it_and_the_character(store):
    begin(store, "这", "那", "一", "有")
    store.learn(ZHEXIE, store.study_day())
    found = [store.hanzi(w) for w in store.companions_of(ZHEXIE)]
    assert found == ["一些", "那些", "有些", "些"]  # up to three compounds, in course order, then 些 alone


def test_only_compounds_of_known_characters_come_and_no_character_read_otherwise(store):
    begin(store, "得")  # 得 de, so that 得 is in a word begun
    store.learn(wid(store, "觉得"), store.study_day())
    found = [store.hanzi(w) for w in store.companions_of(wid(store, "觉得"))]
    assert "觉" not in found  # 觉 alone is jiào, to sleep: not the jué of 觉得
    assert all(set(h) <= {"觉", "得"} for h in found)  # no compound with a character not begun
    store.learn(wid(store, "喜欢"), store.study_day())
    assert store.companions_of(wid(store, "喜欢")) == []  # nothing to bring


def test_they_come_after_the_compounds_page_on_top_of_the_days_words_and_keep_after_a_restart(store):
    settings = Settings(new_per_day=0, sentences_per_day=0)
    begin(store, "这", "那", "一", "有")
    session = Session(store, settings)
    store.add_extra_new(session.day, 1)  # 这些's page, as Learn 1 more word brings it
    session.queue.insert(0, Step("intro", ZHEXIE))
    session.finish_intro()
    assert store._day_row(session.day)[2] == 5  # four on top of the one asked for
    intros = [store.hanzi(st.ref) for st in session.queue[:4]]
    assert intros == ["一些", "那些", "有些", "些"] and all(st.kind == "intro" for st in session.queue[:4])
    restarted = Session(store, settings)  # none of them begun yet: they are still the next new words
    assert [store.hanzi(st.ref) for st in restarted.queue if st.kind == "intro"][:4] == intros


def test_a_word_brought_with_a_compound_counts_for_no_level_reached(store):
    begin(store, "这", "那", "一", "有", "地")  # 地 de, HSK 1
    store.learn(ZHEXIE, store.study_day())
    store.owe_companions(store.companions_of(ZHEXIE), ZHEXIE, store.study_day())
    store.learn(XIE, store.study_day())  # 些, an HSK 4 word
    assert store._level_reached() == 1
