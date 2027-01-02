"""Unit and UI tests for glossed Chinese news reading (news.py, store, session, widgets, ui_reading)."""

from __future__ import annotations

import os
from datetime import datetime, timezone

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtWidgets import QApplication

from chinese_daily import news
from chinese_daily.paths import CONTENT_DB
from chinese_daily.session import Session
from chinese_daily.settings import Settings
from chinese_daily.store import Store
from chinese_daily.widgets import GlossedSentence
from chinese_daily.window import LessonWindow

pytestmark = pytest.mark.skipif(not CONTENT_DB.exists(), reason="run tools/build_content.py first")


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


class QuietSpeech:
    def __init__(self):
        self.requested = []
        self.played = []

    def request(self, kind, ref, urgent=False):
        self.requested.append((kind, ref, urgent))

    def play(self, kind, ref):
        self.played.append((kind, ref))

    def play_all(self, refs):
        self.played.extend(refs)

    def stop(self):
        pass

    def prefetch(self, items):
        pass

    def set_voice(self, v):
        pass

    def configure(self, vol, out):
        pass


@pytest.fixture
def env(tmp_path):
    store = Store(progress_path=tmp_path / "p.sqlite", clock=lambda: datetime(2026, 12, 25, 12, 0, tzinfo=timezone.utc))
    settings = Settings(words_per_day=5, new_per_day=0, sentences_per_day=4, drawing=False, speech=False,
                        play_sentences=False, set_up=True)
    return store, settings


def test_clean_html_and_split_sentences():
    raw = (
        "<p>IT之家 12 月 25 日消息，高通今天发布新款芯片。</p>"
        "<p>人工智能正在改变我们的生活和工作！</p>"
        "<p>太短。</p>"
        "<p>https://example.com/abc def ghi jkl</p>"
        "<script>alert('x')</script>"
        "<p>广告声明：本文含广告链接。</p>"
    )
    sents = news.split_sentences(raw)
    assert "高通今天发布新款芯片。" in sents
    assert "人工智能正在改变我们的生活和工作！" in sents
    assert all("太短" not in s and "alert" not in s and "广告声明" not in s and "http" not in s for s in sents)


def test_parse_rss_and_atom_feeds():
    rss = b"""<?xml version="1.0" encoding="UTF-8"?>
    <rss version="2.0"><channel><title>QbitAI</title>
    <item>
      <title>\xe5\xa4\xa7\xe6\xa8\xa1\xe5\x9e\x8b\xe6\x8e\xa8\xe7\x90\x86\xe9\x80\x9f\xe5\xba\xa6\xe6\x8f\x90\xe5\x8d\x87\xe4\xb8\xa4\xe5\x80\x8d</title>
      <description>&lt;p&gt;\xe4\xba\xba\xe5\xb7\xa5\xe6\x99\xba\xe8\x83\xbd\xe6\xad\xa3\xe5\x9c\xa8\xe6\x94\xb9\xe5\x8f\x98\xe6\x88\x91\xe4\xbb\xac\xe7\x9a\x84\xe5\xb7\xa5\xe4\xbd\x9c\xe3\x80\x82&lt;/p&gt;</description>
      <link>https://example.com/1</link>
    </item>
    </channel></rss>"""
    items = news.parse_feed(rss, "https://www.qbitai.com/feed")
    zhs = [it["zh"] for it in items]
    assert "大模型推理速度提升两倍" in zhs
    assert "人工智能正在改变我们的工作。" in zhs
    assert all(it["source"] == "量子位" for it in items)

    atom = b"""<?xml version="1.0" encoding="UTF-8"?>
    <feed xmlns="http://www.w3.org/2005/Atom"><title>TestFeed</title>
    <entry>
      <title>\xe5\xbc\x80\xe6\xba\x90\xe6\xa8\xa1\xe5\x9e\x8b\xe8\xb6\x8a\xe6\x9d\xa5\xe8\xb6\x8a\xe5\xbc\xba</title>
      <summary>\xe6\x9c\xac\xe5\x9c\xb0\xe8\xbf\x90\xe8\xa1\x8c\xe5\xa4\xa7\xe6\xa8\xa1\xe5\x9e\x8b\xe9\x9c\x80\xe8\xa6\x81\xe5\xbe\x88\xe5\xa4\x9a\xe6\x98\xbe\xe5\xad\x98\xe3\x80\x82</summary>
      <link href="https://example.com/2"/>
    </entry></feed>"""
    atom_items = news.parse_feed(atom, "https://example.com/atom.xml")
    assert any("显存" in it["zh"] for it in atom_items)
    assert atom_items[0]["url"] == "https://example.com/2"


def test_annotate_and_rank_against_learned_vocabulary():
    learned_words = {"我们", "的", "和", "工作"}
    learned_chars = set("".join(learned_words))
    zh = "人工智能正在改变我们的工作。"
    toks = news.annotate(zh, learned_words, learned_chars, llm_glosses={"改变": "transform"})
    by_text = {tok.text: tok for tok in toks}
    assert by_text["我们"].known and by_text["工作"].known
    assert not by_text["人工智能"].known and by_text["人工智能"].gloss == "artificial intelligence"
    assert not by_text["改变"].known and by_text["改变"].gloss == "transform"

    s1 = news.NewsSentence(1, "沙箱优化提速强化学习架构。")
    s2 = news.NewsSentence(2, "人工智能改变我们的工作和生活。")
    ranked = news.rank_sentences([s1, s2], learned_words, learned_chars)
    assert ranked[0].id == 2


def test_store_and_session_mix_news_sentences(env):
    store, settings = env
    # Learn a couple of basic words so memory is non-empty
    day = store.study_day()
    for hanzi in ("我们", "工作", "中国"):
        row = store.db.execute("SELECT id FROM c.words WHERE hanzi=? LIMIT 1", (hanzi,)).fetchone()
        if row:
            wid = row[0]
            store.introduce(wid, day)
            m = store.memory(wid)
            m.days = 2
            m.half_life = 4.0
            m.last_day = day
            store.save_memory(m, "read")

    added = store.save_news_sentences([
        {"zh": "人工智能正在改变我们的工作。", "en": "AI is changing our work.", "source": "量子位"},
        {"zh": "人工智能正在改变我们的工作。", "en": "duplicate", "source": "量子位"},
        {"zh": "中国公司发布开源大模型。", "en": "Chinese companies released an open-source large model.", "source": "36氪"},
    ])
    assert added == 2
    assert store.news_counts() == (2, 2)

    sess = Session(store, settings, writing=False, speaking=False)
    sess.queue.clear()
    sess._build_tail()
    news_steps = [st for st in sess.queue if st.kind == "news"]
    assert len(news_steps) >= 2

    first_news = news_steps[0]
    while sess.queue and sess.queue[0].kind != "news":
        sess.queue.pop(0)
    assert sess.queue[0].ref == first_news.ref
    sess.finish_news("AI is changing our work.", 1.0, False, (), 1.0, "words")
    assert store.news_counts() == (1, 2)
    assert store.sentences_done(day) == 1


def test_news_reader_ui_flow_and_glossed_widget(app, env):
    store, settings = env
    speech = QuietSpeech()
    win = LessonWindow(store, settings, speech)
    win.resize(900, 820)
    win.prepare()

    # Empty state first
    win.show_news_reader()
    assert win.page == "news" and win.news_item is None

    # Save a sentence and reopen
    store.save_news_sentences([
        {"zh": "人工智能正在改变我们的工作。", "en": "AI is changing our work.", "source": "量子位",
         "title": "AI 日报"},
    ])
    win.show_news_reader()
    assert win.page == "news" and win.news_item is not None
    assert win.findChild(GlossedSentence) is not None
    assert win.sentence_box is not None

    # Toggle pinyin preserves typed text
    win.sentence_box.setText("AI is changing our work")
    win._toggle_news_pinyin()
    assert win.news_show_pinyin is True
    assert win.sentence_box.text() == "AI is changing our work"

    # Check reveals breakdown and Next marks seen
    win.shown_at = 0.0
    win._check_news()
    assert win.revealed is True and win.sentence_try is not None
    assert win.sentence_try.mark == 1.0
    win._next_news()
    assert store.news_counts() == (0, 1)
    assert win.news_item is None


def test_settings_sentences_limit_and_news_fields(tmp_path):
    path = tmp_path / "settings.json"
    s = Settings(sentences_per_day=35, news_in_rounds=False, news_feeds=["https://www.qbitai.com/feed"])
    s.save(path)
    loaded = Settings.load(path)
    assert loaded.sentences_per_day == 35
    assert loaded.news_in_rounds is False
    assert loaded.news_feeds == ["https://www.qbitai.com/feed"]


def test_wave4_i_plus_1_sentences_pending_words_poem_unlock_and_stroke_anim(app, store):
    from datetime import timedelta
    from chinese_daily.session import Step
    from chinese_daily.store import POEM_UNLOCK_SHARE
    from chinese_daily.widgets import GlossedSentence, StrokeAnimation
    from chinese_daily import window as window_module

    day = store.study_day()
    # 1. pending_words are prioritised in next_new and cleared on introduce
    target_wid = store.db.execute(
        "SELECT id FROM c.words WHERE source='hsk' AND level=2 ORDER BY ord LIMIT 1"
    ).fetchone()[0]
    assert store.queue_word(target_wid) and store.is_queued(target_wid)
    assert store.next_new(1) == [target_wid]
    store.introduce(target_wid, day)
    assert not store.is_queued(target_wid)

    # 2. Poem unlocks at 50% known characters (POEM_UNLOCK_SHARE = 0.50)
    assert POEM_UNLOCK_SHARE == 0.50
    poem_chars = set("床前明月光疑是地上霜举头望低思故乡")
    known: set[str] = set()
    for wid, hz in store.db.execute("SELECT id, hanzi FROM c.words WHERE source='hsk' ORDER BY ord"):
        if len(known & poem_chars) >= 0.50 * len(poem_chars):
            break
        if set(hz) & (poem_chars - known):
            store.learn(wid, day, days=2)
            known |= set(hz)
    assert "jing-ye-si" in {p.id for p in store.new_poems(day)}

    # 3. i+1 sentences and pre-reveal Listen + Listen-first toggle + StrokeAnimation render cleanly
    for (wid,) in store.db.execute("SELECT id FROM c.words WHERE source='hsk' ORDER BY ord LIMIT 45"):
        store.learn(wid, day - timedelta(days=3))
    sents = store.choose_sentences(6, [], allow_unknown=1)
    assert sents
    known_ids = {m.word_id for m in store.all_memory()}
    i1_sent = next((s for s in sents if any(wid and wid not in known_ids for _t, wid, _p, _g in s.tokens)), sents[0])

    class Speech:
        def __getattr__(self, name):
            return lambda *a, **k: False

    win = window_module.LessonWindow(store, Settings(new_per_day=0, sentences_per_day=3, drawing=False, speech=False), Speech())
    win.resize(1000, 860)
    win.open()
    win.session.queue = [Step("sentence", i1_sent.id)]
    win.render_sentence(Step("sentence", i1_sent.id))
    assert ("sentence", i1_sent.id) in win.audio_refs  # pre-reveal Listen · R wired
    if any(wid and wid not in known_ids for _t, wid, _p, _g in i1_sent.tokens):
        assert win.scroll.widget().findChildren(GlossedSentence)
    win._toggle_listen_first()
    assert win.listen_first and "Listen first" in " ".join(
        l.text() for l in win.scroll.widget().findChildren(type(win.title))
    )
    win._peek_sentence_text()
    assert win._sentence_peeked

    # 4. StrokeAnimation builds and ticks cleanly offscreen
    anim = StrokeAnimation(store.strokes("好"), size=72)
    anim.replay()
    anim._tick()
    assert anim._playing
    win.close()


def test_legacy_pending_words_table_does_not_break_learn_more(tmp_path):
    """Databases from Nov 2026 contain a legacy `pending_words(word_id, added_on, reason)` table
    with retired episode entries (including unknown IDs like 'I001'). Our Learn-next queue uses
    `queued_words` and filters against `c.words` so `learn_more()` never crashes on legacy DBs."""
    import sqlite3
    from chinese_daily.session import Session

    db_path = tmp_path / "legacy.sqlite"
    con = sqlite3.connect(db_path)
    con.execute("CREATE TABLE pending_words(word_id TEXT PRIMARY KEY, added_on TEXT NOT NULL, reason TEXT)")
    con.execute("INSERT INTO pending_words VALUES ('L6-0800', '2026-11-23', 'episode 1')")
    con.execute("INSERT INTO pending_words VALUES ('I001', '2026-11-23', 'episode 1')")
    con.commit()
    con.close()

    store = Store(progress_path=db_path)
    day = store.study_day()
    store.learn("L1-0380", day)
    store.complete_day(day)
    assert store.pending_words() == []

    # Invalid IDs manually inserted into queued_words are ignored too
    store.db.execute("INSERT INTO queued_words VALUES ('NONEXISTENT', '2026-12-29T00:00:00+00:00')")
    assert store.pending_words() == []

    s = Session(store, Settings(new_per_day=0, sentences_per_day=0, drawing=False, speech=False))
    s.learn_more(1)
    assert s.queue and s.queue[0].kind == "intro"
    assert s.queue[0].ref not in ("L6-0800", "I001", "NONEXISTENT")


def test_news_grading_passes_inline_glosses_and_course_meanings(app, env):
    from PySide6.QtCore import QObject, Signal

    store, settings = env
    settings.grading_model = "qwen4-35b-a3b"
    day = store.study_day()
    for hanzi in ("他", "在", "的"):
        row = store.db.execute("SELECT id FROM c.words WHERE hanzi=? ORDER BY ord LIMIT 1", (hanzi,)).fetchone()
        assert row is not None
        store.learn(row[0], day)

    store.save_news_sentences([{
        "zh": "他在节目中分享了华为鸿蒙系统的诞生。",
        "en": "On the show, he shared how Huawei's HarmonyOS system came into being.",
        "source": "量子位",
        "glosses": {"节目": "show", "诞生": "birth, origin"},
    }])

    class RecordingMarker(QObject):
        graded = Signal(int, object)
        enriched = Signal(int, str, object)

        def __init__(self):
            super().__init__()
            self.asked = []

        def available(self):
            return True

        def prepare(self, zh, en):
            pass

        def enrich(self, nid, zh, unknown_words):
            return False

        def ask(self, zh, en, typed, *, glosses=None, meanings=None):
            self.asked.append((zh, en, typed, glosses, meanings))
            return len(self.asked)

    marker = RecordingMarker()
    win = LessonWindow(store, settings, QuietSpeech(), marker=marker)
    win.resize(900, 820)
    win.prepare()
    win.show_news_reader()
    assert win.news_item is not None and win.sentence_box is not None

    win.sentence_box.setText("On the show he shared Huawei's HarmonyOS system origins")
    win.shown_at = 0.0
    win._check_news()
    assert len(marker.asked) == 1
    _zh, _en, _typed, got_glosses, got_meanings = marker.asked[0]
    assert got_glosses.get("诞生") == "birth, origin"
    assert got_glosses.get("节目") == "show"
    assert "他" in got_meanings and "他" not in got_glosses

    # Listen-first mode hides inline glosses until peeked
    win.listen_first = True
    win._sentence_peeked = False
    hid_glosses, hid_meanings = win._news_grade_context()
    assert hid_glosses == {}
    assert "他" in hid_meanings
    win.close()
