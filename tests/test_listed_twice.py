"""Entries the HSK list gives again for an earlier one, with the same characters and pinyin and a
meaning the earlier one's page already shows, are no words of their own (content/listed_twice.toml,
tools/build_content.py fold_listed_twice, Store._let_go_of_folded; their request of 2026-12-06)."""

import re
import tomllib
from datetime import timedelta

import pytest

from chinese_daily import meaning as mn
from chinese_daily import pinyin as py
from chinese_daily.paths import CONTENT_DB, CONTENT_DIR
from chinese_daily.store import Store

pytestmark = pytest.mark.skipif(not CONTENT_DB.exists(), reason="run tools/build_content.py first")

HAO, HAO_ADV = "L1-0138", "L2-0214"  # 好 good; 好 the adverb, so; very
HUI, HUI_N = "L1-0160", "L2-0245"  # 会 can; 会 the noun, a meeting
TWICE = tomllib.loads((CONTENT_DIR / "listed_twice.toml").read_text(encoding="utf-8"))


def test_each_entry_folded_is_an_earlier_entry_listed_again_whose_page_shows_and_takes_its_meaning(store):
    assert TWICE["twice"]
    for entry in TWICE["twice"]:
        w, into = store.word(entry["id"]), store.word(entry["into"])
        assert (w.hanzi, py.to_numbered(w.pinyin)) == (into.hanzi, py.to_numbered(into.pinyin)), entry
        source, ord_ = store.db.execute("SELECT source, ord FROM c.words WHERE id=?", (w.id,)).fetchone()
        into_source, into_ord = store.db.execute("SELECT source, ord FROM c.words WHERE id=?", (into.id,)).fetchone()
        assert (source, into_source) == ("twice", "hsk") and into_ord < ord_, entry
        assert mn.check(into.meanings, entry["meaning"]), entry  # shown on the earlier entry's page
        assert mn.grade_box(into.answers(), entry["meaning"], into.uses) >= 1, entry  # and taken by its test


def test_every_later_entry_written_and_read_like_an_earlier_one_is_folded_or_a_word_of_its_own(store):
    folded = {e["id"] for e in TWICE["twice"]}
    own = {e["id"] for e in TWICE["own"]}
    assert not folded & own
    first, later = {}, set()
    for wid, hanzi, pinyin in store.db.execute(
            "SELECT id, hanzi, pinyin FROM c.words WHERE source IN ('hsk', 'twice') ORDER BY ord"):
        key = (hanzi, py.to_numbered(pinyin).lower().replace(" ", ""))
        if key in first:
            later.add(wid)
        first.setdefault(key, wid)
    assert later == folded | own


def pieces(meanings: list[str]) -> list[str]:
    """Each meaning's parts between semicolons, as a learner would type them: without bracketed notes."""
    bare = [re.sub(r"\s*\([^)]*\)", "", m) for m in meanings]
    return [p.strip() for m in bare for p in m.split(";") if p.strip()]


def test_each_word_of_its_own_shows_its_meaning_and_none_of_the_earlier_entrys(store):
    # until 2026-12-06 the pages of 25 of them showed the earlier entry's glosses (花 to spend: flower)
    for entry in TWICE["own"]:
        w = store.word(entry["id"])
        key = py.to_numbered(w.pinyin).lower().replace(" ", "")
        earlier = next(store.word(wid) for wid, pinyin in store.db.execute(
            "SELECT id, pinyin FROM c.words WHERE hanzi=? AND source='hsk' ORDER BY ord", (w.hanzi,))
            if py.to_numbered(pinyin).lower().replace(" ", "") == key)
        assert earlier.id != w.id, entry
        assert any(mn.check(w.meanings, p) for p in pieces([entry["means"]])), (entry, w.meanings)
        assert not [p for p in pieces(w.meanings) if mn.check(earlier.meanings, p)], (entry, w.meanings)
        assert not [p for p in pieces(earlier.meanings) if mn.check(w.meanings, p)], (entry, earlier.meanings)


def test_bie_zheng_ting_and_bao_show_the_use_taught_at_their_level_first(store):
    # the dictionary's first glosses (别 to leave, 正 straight, 挺 erect, 报 to report) until 2026-12-06
    for wid, first in (("L1-0025", "don't"), ("L1-0472", "just"), ("L2-0541", "quite"), ("L3-0024", "newspaper")):
        w = store.word(wid)
        assert mn.check(w.meanings[:1], first), (wid, w.meanings)


def test_the_earlier_entry_has_the_part_of_speech_of_the_one_folded_into_it(store):
    assert store.word(HAO).pos == "Adj/Adv"
    assert store.word(HAO).same_hanzi  # 好 hào is another word written 好
    hui = store.word(HUI)
    assert hui.pos == "V/N" and not hui.same_hanzi  # no other course word is written 会
    assert "meeting; gathering" in hui.meanings


def test_a_folded_entry_never_comes_as_a_new_word(store):
    day = store.study_day()
    store.learn(HAO, day - timedelta(days=3))
    store.learn("L2-0109", day - timedelta(days=3))  # 倒 dǎo: the course has reached HSK 2
    found = store.next_new(20)
    assert HAO_ADV not in store.other_readings() and HAO_ADV not in found and HUI_N not in found
    store.learn(HAO_ADV, day - timedelta(days=1))  # begun before it was folded, until the store opens again
    assert store.same_written(HAO) == []  # not read on 好's page as another word written 好


def test_a_folded_word_begun_before_is_let_go_with_the_extra_new_word_that_brought_it(tmp_path):
    path = tmp_path / "p.sqlite"
    store = Store(progress_path=path)
    day = store.study_day()
    store.learn(HAO, day - timedelta(days=3))
    store.learn(HAO_ADV, day)  # brought in early today beside 好 (Session._bring_other_readings)
    store.add_extra_new(day, 1)
    store.learn(HUI_N, day - timedelta(days=2))
    store.learn(HUI_N, day - timedelta(days=2), direction="write")
    store.db.close()
    store = Store(progress_path=path)
    assert [m.word_id for m in store.all_memory()] == [HAO]
    for table in ("memory", "writing", "speaking"):
        assert store.db.execute(f"SELECT count(*) FROM {table} WHERE word_id IN (?, ?)",
                                (HAO_ADV, HUI_N)).fetchone() == (0,)
    assert store.db.execute("SELECT extra_new FROM days WHERE day=?", (day.isoformat(),)).fetchone() == (0,)
    assert store.new_ids(day, 0, 0) == []  # no other new word comes in its place


def test_curated_words_drop_raw_glosses_and_yao_homographs_pair(store):
    gan = store.word("L1-0113")  # 干 gàn: curated ("to do; to work"), not raw gloss "tree trunk"
    assert gan.curated and not mn.check(gan.answers(), "tree trunk")
    yao_want, yao_if = store.word("L1-0423"), store.word("L4-0860")
    assert yao_if.curated and not mn.check(yao_if.answers(), "to want")
    store.learn(yao_want.id, store.study_day() - timedelta(days=3))
    store.learn(yao_if.id, store.study_day() - timedelta(days=3))
    assert store.same_written(yao_want.id) == [yao_if.id]
    assert store.same_written(yao_if.id) == [yao_want.id]


def test_folded_words_are_also_removed_from_companions(tmp_path):
    path = tmp_path / "p.sqlite"
    store = Store(progress_path=path)
    day = store.study_day()
    store.owe_companions([HAO_ADV], HAO, day)
    store.db.close()
    store = Store(progress_path=path)
    assert store.db.execute("SELECT count(*) FROM companions WHERE word_id=?", (HAO_ADV,)).fetchone() == (0,)
