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


def test_every_later_entry_written_and_read_like_an_earlier_one_is_folded(store):
    folded = {e["id"] for e in TWICE["twice"]}
    assert not TWICE.get("own")
    first, later = {}, set()
    for wid, hanzi, pinyin in store.db.execute(
            "SELECT id, hanzi, pinyin FROM c.words WHERE source IN ('hsk', 'twice') ORDER BY ord"):
        key = (hanzi, py.to_numbered(pinyin).lower().replace(" ", ""))
        if key in first:
            later.add(wid)
        first.setdefault(key, wid)
    assert later == folded
    # Zero active HSK entries share (hanzi, pinyin)
    active = {}
    for wid, hanzi, pinyin in store.db.execute("SELECT id, hanzi, pinyin FROM c.words WHERE source='hsk' ORDER BY ord"):
        key = (hanzi, py.to_numbered(pinyin).lower().replace(" ", ""))
        assert key not in active, (active[key], wid, hanzi, pinyin)
        active[key] = wid


def test_every_same_hanzi_active_word_is_a_true_polyphone(store):
    by_hanzi: dict[str, set[str]] = {}
    for hanzi, pinyin in store.db.execute("SELECT hanzi, pinyin FROM c.words WHERE source='hsk' AND same_hanzi=1"):
        by_hanzi.setdefault(hanzi, set()).add(py.to_numbered(pinyin).lower().replace(" ", ""))
    assert by_hanzi
    for hanzi, readings in by_hanzi.items():
        assert len(readings) >= 2, (hanzi, readings)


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


def test_exclusions_optional_uses_and_added_meaning_migration(tmp_path):
    path = tmp_path / "p.sqlite"
    store = Store(progress_path=path)
    # 干 gàn excludes "tree trunk" explicitly while keeping modern CC-CEDICT senses like "to manage"
    gan = store.word("L1-0113")
    assert not mn.check(gan.answers(), "tree trunk")
    assert mn.check(gan.answers(), "to do") and mn.check(gan.answers(), "to manage")
    # 间 shows core "between; among; ...; room" and optional "for counting rooms", asking for 1 box
    jian = store.word("L1-0172")
    assert jian.optional == [False, True] and store.uses_required(jian) == 1
    for ans in ("between", "among", "room", "space", "for counting rooms"):
        assert mn.grade_box(jian.answers(), ans, jian.uses) == 1, ans
    # 要 folds "if" (L4-0860) as optional; 两 folds "liang" as optional without adding a 3rd box
    yao = store.word("L1-0423")
    assert mn.check(yao.answers(), "if") and yao.optional[-1] is True
    liang = store.word("L1-0215")
    assert liang.required_uses == 2 and store.uses_required(liang) == 1 and mn.check(liang.answers(), "liang")
    store.learn("L1-0215", store.study_day(), days=4)
    assert store.uses_required(liang) == 2
    # User-added meanings on a folded entry migrate cleanly to the canonical word on store open
    store.db.execute("INSERT INTO added_meanings VALUES ('L2-0589', 'a whack', '2026-12-05')")
    store.db.commit()
    store.db.close()
    store = Store(progress_path=path)
    assert "a whack" in store.word("L1-0389").added
    assert store.db.execute("SELECT count(*) FROM added_meanings WHERE word_id='L2-0589'").fetchone() == (0,)


def test_folded_words_are_also_removed_from_companions(tmp_path):
    path = tmp_path / "p.sqlite"
    store = Store(progress_path=path)
    day = store.study_day()
    store.owe_companions([HAO_ADV], HAO, day)
    store.db.close()
    store = Store(progress_path=path)
    assert store.db.execute("SELECT count(*) FROM companions WHERE word_id=?", (HAO_ADV,)).fetchone() == (0,)
