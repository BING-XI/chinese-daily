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
    from chinese_daily.theme import ACCENT

    assert ACCENT not in text  # the word in its example in ink: red is the first tone's (until 5 December 2026)
    win._enter()  # Got it
    assert win.direction == "similar" and len(win.gaps) == SIMILAR_GAPS
    assert win.title.text() == "First comparison"
    assert "＿＿" in page_text(win)
    win._enter()  # untouched page within TEST_PAUSE: still blocked
    assert not win.gaps_checked
    for gap in win.gaps:  # the number keys fill the first empty gap
        win._pick_key([w.id for w in win.choices].index(gap.fits[0]) + 1)
    assert all(g.picked for g in win.gaps)
    assert ACCENT not in "".join(zh.text() for zh, _pin, _buttons in win.gap_views)  # the words picked, in ink
    win._enter()  # filling gaps unlocks Check immediately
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
    for key in "wo3":  # typed where the focus is: into the syllable's box, then its tone box
        QTest.keyClicks(win.focusWidget(), key)
    QTest.keyClick(win.focusWidget(), Qt.Key_3)
    assert pinyin.text() == "wo3" and pinyin.tones[0].text() == "3"  # a number again replaces the tone
    assert not win.gaps or all(g.picked is None for g in win.gaps)


# ---------------------------------------------------------------- look-alike characters
DA, TAI, DAXUE, BUDA, ZUO, GONGZUO = "L1-0061", "L1-0358", "L1-0062", "L1-0030", "L1-0500", "L1-0124"
# 大, 太, 大学, 不大, 做, 工作
SHIJIAN, SHIHOU, XIAOSHI = "L1-0334", "L1-0333", "L1-0405"  # 时间, 时候, 小时


def test_a_pair_of_characters_mixed_up_becomes_a_look_alike_group_of_its_own(store):
    """Asked for on 2026-12-06, after 点 was drawn for 地 in 地点 (Session._mixups_after)."""
    from chinese_daily.store import MIXUP_PREFIX

    learn(store, "L1-0070", days_ago=3)  # 地点
    day = store.study_day()
    assert store.learned_chars() >= {"地", "点"}
    group = store.mixup_group("地", "点", day)
    assert group == MIXUP_PREFIX + "地点" and store.mixup_group("点", "地", day) == group  # either way round
    g = store.similar_group(group)
    assert g.kind == "shape" and g.chars == "地点" and g.examples  # words with a gap for each
    assert store.similar_words(group) == ["char:地", "char:点"]
    assert group not in store.due_similar(day)  # taught when it is mixed up, never as new
    assert store.db.execute("SELECT chars, times FROM mixups").fetchall() == [("地点", 2)]


def test_a_group_that_teaches_two_characters_mixed_up_in_writing_is_tested_in_writing(store):
    """Their request of 2026-12-11 (LessonWindow.render_similar_test): a pair's own group, and a group
    of content/lookalikes.toml that has the pair."""
    learn(store, "L1-0070", days_ago=3)  # 地点
    day = store.study_day()
    assert not store.mixed_up(store.similar_group("shape-未末"))
    for asked, written in (("地", "点"), ("末", "未")):
        assert store.mixed_up(store.similar_group(store.mixup_group(asked, written, day)))
    assert not store.mixed_up(store.similar_group("shape-大太犬"))
    assert not store.mixed_up(store.similar_group("really"))  # a group of similar words


def test_a_pair_mixed_up_that_a_look_alike_group_has_is_taught_by_that_group(store):
    from chinese_daily.store import MIXUP_PREFIX

    assert store.mixup_group("末", "未", store.study_day()) == "shape-未末"
    assert not any(g.id.startswith(MIXUP_PREFIX) for g in store.similar_groups())


def test_a_mix_up_is_no_try_and_brings_the_pair_s_page_once_a_day(store):
    from chinese_daily.session import Step

    learn(store, "L1-0070", days_ago=3)  # 地点
    s = session(store)
    tried = Attempt(0.3, chars=(("地", 0.1), ("点", 1.0)), mixed=(("地", "点"),))
    for _ in range(2):
        s.queue[:0] = [Step("test", "L1-0070", direction="write")]
        [outcome] = s.answer_group([tried])
        assert not outcome.passed and not outcome.returns
    assert store.tries("L1-0070", s.day, "write") == []
    assert [st.ref for st in s.queue if st.kind == "similar"] == ["mixup-地点"]  # once
    assert not any(st.ref == "L1-0070" and st.direction == "write" for st in s.queue)  # 地点 isn't written again


def test_a_look_alike_group_begins_once_your_words_have_two_of_its_characters(store):
    from chinese_daily.store import NEW_SHAPES

    shape = "shape-大太犬"
    learn(store, DAXUE)
    assert shape not in store.due_similar(store.study_day())
    learn(store, TAI)
    assert store.similar_words(shape) == ["char:大", "char:太"]  # 犬 is in no word learned
    assert shape in store.due_similar(store.study_day())
    learn(store, ZUO, GONGZUO)  # 做 and 作: a second group, but one new a day
    assert sum(g.startswith("shape-") for g in store.due_similar(store.study_day())) == NEW_SHAPES
    da, tai = (store.word(w) for w in store.similar_words(shape))
    assert (da.hanzi, da.pinyin, tai.hanzi, tai.pinyin) == ("大", "dà", "太", "tài")


def test_a_look_alike_test_leaves_out_words_another_of_the_characters_also_makes(store):
    learn(store, DA, TAI, BUDA, DAXUE)
    examples = store.similar_group("shape-大太犬").examples
    words = [e.zh for e in examples]
    assert "[大]学" in words and "不[大]" not in words  # 不太 is a course word too
    # no word of one character, but for 太, learned in no longer word (since 2026-12-06)
    assert all(e.zh.count("[") == 1 and (len(e.zh) > 3 or e.zh == "[太]") for e in examples)
    first = next(e for e in examples if e.zh == "[大]学")
    assert first.pinyin == "[dà]xué" and first.filled("大") == ("大学", "dàxué")


ZUODAO, ZUOFA, DONGZUO = "L2-0770", "L2-0771", "L1-0088"  # 做到, 做法, 动作


def test_a_look_alike_test_leaves_out_a_word_the_dictionary_has_with_the_other_character_too(store):
    learn(store, ZUO, GONGZUO, ZUOFA)  # 作法 is a word too, read as 做法 is (tools/build_twins.py)
    words = [e.zh for e in store.similar_group("shape-做作").examples]
    assert "[做]法" not in words and "[做]客" not in words and "工[作]" in words


def test_a_look_alike_test_asks_for_the_words_you_have_learned(store):
    learn(store, ZUO, GONGZUO, ZUODAO)
    s = session(store)
    for _ in range(30):
        asked = sorted(ex.filled(ex.parts()[1][0])[0] for ex, _fits in s.gaps("shape-做作"))
        assert asked == ["做到", "工作"]  # and no course word not learned, as 做饭 and 作用 are
    learn(store, DONGZUO)
    assert {ex.zh for _ in range(30) for ex, _fits in s.gaps("shape-做作")} == {"[做]到", "工[作]", "动[作]"}


def test_a_look_alike_character_learned_in_no_longer_word_is_asked_for_in_a_course_word(store):
    learn(store, ZUO, GONGZUO)  # 做 alone
    s = session(store)
    for _ in range(20):
        gaps = s.gaps("shape-做作")
        assert sorted(fits[0] for _ex, fits in gaps) == ["char:作", "char:做"]
        assert "工[作]" in [ex.zh for ex, _fits in gaps]


def test_a_look_alike_test_says_its_words(app, store):
    learn(store, DA, TAI, DAXUE)
    speech = RecordingSpeech()
    win = window(app, store, speech)
    while win.session.current().kind != "similar" or not win.session.current().ref.startswith("shape-"):
        win.session.queue.pop(0)
    win.render()
    assert ("word", DAXUE) in win.audio_refs  # the page's Listen button says 大学
    win._enter()  # Got it
    clips = [win._clip(gap, gap.fits[0]) for gap in win.gaps]
    assert clips and all(kind == "word" and store.word(ref).hanzi == gap.example.filled(store.word(gap.fits[0]).hanzi)[0]
                         for (kind, ref), gap in zip(clips, win.gaps))
    assert set(clips) <= set(speech.prefetched)


def test_the_look_alike_page_shows_the_characters_and_the_test_offers_them_by_shape(app, store):
    learn(store, DA, TAI, DAXUE)
    win = window(app, store)
    while win.session.current().kind != "similar" or not win.session.current().ref.startswith("shape-"):
        win.session.queue.pop(0)  # the meaning groups and tests due before it
    win.render()
    text = re.sub(r"<[^>]+>", "", page_text(win))
    assert win.title.text() == "Look-alike characters" and "大学" in text and "university" in text
    win._enter()  # Got it
    assert win.direction == "similar" and win.title.text().endswith("look-alike characters")
    from PySide6.QtWidgets import QPushButton
    choices = {b.text() for b in win.scroll.widget().findChildren(QPushButton) if b.objectName() == "choice"}
    assert choices == {"1   大", "2   太"}  # no reading, which would give it away
    for gap in win.gaps:
        win._pick_key([w.id for w in win.choices].index(gap.fits[0]) + 1)
    win.shown_at -= 1.0
    win._enter()
    assert win.gaps_checked and "100%" in page_text(win) and "LOOK-ALIKE CHARACTERS" in page_text(win)
    win._enter()
    assert store.attempts("shape-大太犬", store.study_day(), direction="similar") == [1.0]


def test_a_new_words_page_shows_its_characters_in_your_other_words(app, store):
    learn(store, SHIHOU, XIAOSHI, DA)
    families = store.families(store.word(SHIJIAN))
    assert [(ch, [w.hanzi for w in ws]) for ch, ws in families] == [("时", ["时候", "小时"])]
    win = window(app, store)
    win.render_word(SHIJIAN, back=win.render_home)
    text = page_text(win)
    assert "ITS CHARACTERS IN YOUR WORDS" in text and "hour" in text
    win.render_word(DA, back=win.render_home)  # 大 is in no other word begun
    assert "ITS CHARACTERS IN YOUR WORDS" not in page_text(win)


XIA, XIA_M, XIACI, YIXIAR = "L1-0389", "L2-0589", "L1-0393", "L1-0434"  # 下 below; next, 下 a stroke, 下次, 一下儿
DE_LY, DI, DIDIAN = "L1-0066", "L1-0069", "L1-0070"  # 地 de, 地 dì, 地点


def test_a_word_is_listed_only_under_the_word_written_alike_that_it_is_built_on(app, store):
    """Until 2026-12-05 the page of 下 the measure word listed 下次, which is 下 (next) and 次."""
    learn(store, XIA, XIA_M, XIACI, YIXIAR, DE_LY, DI, DIDIAN)

    def listed(wid, ch):
        return [w.id for c, ws in store.families(store.word(wid)) if c == ch for w in ws]

    assert listed(XIA_M, "下") == [YIXIAR]  # content/built_on.toml
    assert listed(XIA, "下") == [XIACI]  # read the same: the word taught first
    assert listed(XIACI, "下") == [XIA] and listed(YIXIAR, "下") == [XIA_M]
    assert listed(DE_LY, "地") == [] and listed(DI, "地") == [DIDIAN]  # 地点 is read dìdiǎn
    assert listed(DIDIAN, "地") == [DI]
    win = window(app, store)
    win.render_word(XIA_M, back=win.render_home)
    text = page_text(win)
    assert "WRITTEN THE SAME WAY" in text and "noun, verb · below; under; down" in text
    assert "next time" not in text
    win.render_word(XIACI, back=win.render_home)
    assert "WRITTEN THE SAME WAY" not in page_text(win)


def test_each_word_of_built_on_is_a_course_word_built_on_a_second_word_read_like_the_first(store):
    from chinese_daily import pinyin as py
    from chinese_daily.store import load_built_on

    assert load_built_on()
    for on, listed in load_built_on():
        ch = store.hanzi(on)
        alone = store.written_alone(ch)
        mine = next(g for g in alone if on in g)
        assert len(ch) == 1 and alone.index(mine) > 0, f"{on} is not a second word written {ch}"
        said = py.to_numbered(store.word(on).pinyin)
        assert any(py.to_numbered(store.word(g[0]).pinyin) == said for g in alone[:alone.index(mine)]), on
        for hanzi in listed:
            ids = [wid for (wid,) in store.db.execute("SELECT id FROM c.words WHERE hanzi=? AND source='hsk'", (hanzi,))]
            assert ids and ch in hanzi, f"{hanzi} under {on}"
            assert all(store.built_on(store.word(wid), ch) == mine[0] for wid in ids), hanzi


def test_each_note_on_a_look_alike_is_for_a_character_of_its_group():
    import tomllib

    from chinese_daily.paths import CONTENT_DIR

    data = tomllib.loads((CONTENT_DIR / "lookalikes.toml").read_text(encoding="utf-8"))
    for chars, notes in data.get("notes", {}).items():
        assert chars in data["groups"], chars
        assert set(notes) <= set(chars), chars


def test_a_comparisons_buttons_give_their_pinyin_in_the_sans(app, store):
    """Until 5 December 2026 the whole of each button was in the characters' font, its pinyin serif."""
    from PySide6.QtGui import QFont, QFontInfo

    from chinese_daily import theme as t

    learn(store, DAO, LAI)
    win = window(app, store)
    win._enter()  # Got it: the test
    buttons = [b for _zh, _pin, row in win.gap_views for b in row]
    assert buttons and all(b.font().families() == [QFontInfo(QFont()).family(), win.hanzi_font] for b in buttons)
    card = t.ToneCard(1, "mā", "妈", "mother", "high, and level")
    syllable = next(lab for lab in card.findChildren(t.Label) if "mā" in lab.text())
    assert syllable.font().family() != t.SERIF_CJK and f'font-family:"{t.SERIF_CJK}"\'>妈' in syllable.text()


def test_the_cards_of_a_page_stand_on_the_paper(app, store):
    """Until 5 December 2026 a page of cards drew them inside a card of its own."""
    from PySide6.QtWidgets import QFrame

    from chinese_daily.session import Step

    def frames(win):
        page = win.scroll.widget()
        outer = next(f for f in page.findChildren(QFrame) if f.parentWidget() is page)
        return outer.objectName(), len(page.findChildren(QFrame, "card"))

    learn(store, DAO, LAI, ZUO, GONGZUO)
    win = window(app, store)
    win.render_similar(Step("similar", "come-go-arrive"))
    assert frames(win) == ("bare", 2)
    win.render_lookalikes(store.similar_group("shape-做作"))
    assert frames(win) == ("bare", 2)


def test_the_look_alike_page_and_its_results_say_what_each_character_is_for(app, store):
    learn(store, ZUO, GONGZUO)  # 做 and 作, which sound alike and mean nearly alike
    win = window(app, store)
    group = store.similar_group("shape-做作")
    win.render_lookalikes(group)
    text = re.sub(r"<[^>]+>", "", page_text(win))
    assert "the everyday verb for making or doing" in text and "the older character" in text
    box = win._shapes_box([store.word(w) for w in store.similar_words(group.id)], group.uses)  # after its test
    text = re.sub(r"<[^>]+>", "", " ".join(w.text() for w in box.findChildren(type(win.title))))
    assert "做饭 (to cook)" in text and "工作 (work)" in text


# ---------------------------------------------------------------- characters read alike
ZHIDAO, KANDAO, LAIDAO, XIANGDAO = "L1-0474", "L1-0194", "L1-0206", "L2-0596"  # 知道, 看到, 来到, 想到
HOU, DE, MUDI, DIDI, ZUO_SIT = "L1-0147", "L1-0067", "L2-0384", "L1-0074", "L1-0498"  # 后, 的, 目的, 弟弟, 坐
TA, TA_F, TA_IT, QITA, ZAI_AGAIN = "L1-0354", "L1-0356", "L2-0515", "L2-0426", "L1-0453"  # 他, 她, 它, 其他, 再
SHI_THING, DIANSHI, KAOSHI, SHI_CITY, SHI_ROOM = "L1-0335", "L1-0080", "L1-0197", "L2-0491", "L3-0666"
# 事, 电视, 考试, 市, 室


def sound_groups(store):
    return {g.id: set(g.chars) for g in store.similar_groups() if g.id.startswith("sound-")}


def test_characters_read_alike_are_a_group_once_your_words_have_two(store):
    """Asked for on 2026-12-06: 到 and 道, both dào, had never been set side by side."""
    learn(store, DAO)
    assert sound_groups(store) == {}
    learn(store, ZHIDAO)
    group = store.similar_group("sound-dao4")
    assert group.kind == "shape" and set(group.chars) == {"到", "道"}
    assert set(store.similar_words("sound-dao4")) == {"char:到:dào", "char:道:dào"}
    dao = store.word("char:道:dào")
    assert (dao.hanzi, dao.pinyin) == ("道", "dào") and "road" in dao.meanings
    assert "sound-dao4" in store.due_similar(store.study_day())


def test_a_syllable_in_the_neutral_tone_counts_as_the_characters_own_reading(store):
    learn(store, HOU, SHIHOU, DE, DE_LY)  # 后 hòu and 时候 shíhou; 的 and 地 de, which are de by themselves
    groups = sound_groups(store)
    assert groups["sound-hou4"] == {"后", "候"} and groups["sound-de5"] == {"的", "地"}
    de = store.word("char:的:de")
    assert de.pinyin == "de" and "of" in de.meanings  # not "particle", which 地 de is as well
    assert store.word("char:地:de").meanings == ["-ly"]
    assert store.sounds("中国", "Zhōngguó") == ["zhōng", "guó"]  # a capital is no other sound
    assert store.sounds("一点儿", "yīdiǎnr") == ["yī", "diǎn", None]  # 儿 said as an r is no syllable


def test_a_character_is_in_the_group_of_each_reading_your_words_give_it(store):
    learn(store, DE, DE_LY, DIDIAN, DIDI, MUDI)  # 地 de and 地点 dìdiǎn; 弟弟 dìdi; 目的 mùdì
    groups = sound_groups(store)
    assert groups["sound-de5"] == {"的", "地"} and groups["sound-di4"] == {"地", "弟", "的"}
    assert store.has_char(store.word(DE_LY), "char:地:de") and not store.has_char(store.word(DIDIAN), "char:地:de")
    assert store.has_char(store.word(DIDIAN), "char:地")  # a look-alike, in any reading
    examples = [e.zh for e in store.similar_group("sound-de5").examples]
    assert "目[的]" not in examples and "有[的]" in examples
    assert "[地]" in examples  # in no longer word read de, so asked for by itself


def test_characters_read_alike_that_a_look_alike_group_has_are_left_to_it(store):
    learn(store, ZUO, GONGZUO)  # 做 and 作, both zuò: the look-alike group 做作 teaches them
    assert sound_groups(store) == {}
    learn(store, ZUO_SIT)  # 坐 joins them
    assert sound_groups(store) == {"sound-zuo4": {"做", "作", "坐"}}


def test_a_reading_with_more_than_four_characters_makes_groups_of_four(store):
    learn(store, SHI, SHI_THING, DIANSHI, KAOSHI, days_ago=3)  # 是, 事, 视 and 试
    assert sound_groups(store) == {"sound-shi4": {"是", "事", "视", "试"}}
    store.teach("sound-shi4", store.similar_words("sound-shi4"), store.study_day())
    learn(store, SHI_CITY, days_ago=10)  # 市, begun before the others, still makes a group of its own
    assert sound_groups(store) == {"sound-shi4": {"是", "事", "视", "试"}}
    learn(store, SHI_ROOM)  # 室
    assert sound_groups(store) == {"sound-shi4": {"是", "事", "视", "试"}, "sound-shi4-2": {"市", "室"}}


def test_one_new_group_read_alike_a_day_the_one_in_most_of_your_words_first(store):
    from chinese_daily.store import NEW_SOUNDS

    learn(store, ZAI, ZAI_AGAIN, DAO, ZHIDAO, KANDAO, LAIDAO)  # 在 and 再 in two words, 到 and 道 in four
    day = store.study_day()
    assert [g for g in store.due_similar(day) if g.startswith("sound-")] == ["sound-dao4"][:NEW_SOUNDS]
    store.teach("sound-dao4", store.similar_words("sound-dao4"), day)
    assert "sound-zai4" not in store.due_similar(day)
    assert "sound-zai4" in store.due_similar(day + timedelta(days=1))


def test_a_test_of_characters_read_alike_leaves_out_a_word_another_of_them_also_makes(store):
    learn(store, TA, TA_F, TA_IT, QITA)  # 其它 is qítā too (tools/build_twins.py)
    examples = [e.zh for e in store.similar_group("sound-ta1").examples]
    assert "其[他]" not in examples and "[她]" in examples  # 她们 is left out beside 他们, a course word


def test_a_pair_mixed_up_that_is_read_alike_is_taught_by_its_group(store):
    learn(store, ZAI, ZAI_AGAIN)
    assert store.mixup_group("在", "再", store.study_day()) == "sound-zai4"


def test_the_page_of_characters_read_alike_and_its_test(app, store):
    from PySide6.QtWidgets import QPushButton

    learn(store, DAO, KANDAO, ZHIDAO)
    win = window(app, store)
    while win.session.current().kind != "similar" or not win.session.current().ref.startswith("sound-"):
        win.session.queue.pop(0)
    win.render()
    text = re.sub(r"<[^>]+>", "", page_text(win))
    assert win.title.text() == "Sound-alike characters" and "知道" in text and "看到" in text
    win._enter()  # Got it
    assert win.direction == "similar" and win.title.text().endswith("sound-alike characters")
    choices = {b.text() for b in win.scroll.widget().findChildren(QPushButton) if b.objectName() == "choice"}
    assert {c[-1] for c in choices} == {"到", "道"}
    for gap in win.gaps:
        win._pick_key([w.id for w in win.choices].index(gap.fits[0]) + 1)
    win.shown_at -= 1.0
    win._enter()
    assert win.gaps_checked and "100%" in page_text(win) and "SOUND-ALIKE CHARACTERS" in page_text(win)
    win._enter()
    assert store.attempts("sound-dao4", store.study_day(), direction="similar") == [1.0]


def test_a_mixed_up_character_learned_alone_is_not_asked_for_in_a_word_with_one_not_learned(store):
    """Their report, 6 December 2026: 很 and 最 were compared with ____难说 between 最后 and 最好, 难
    not learned and no meaning shown (很难说 has none in the course)."""
    learn(store, "L1-0146", "L1-0492", "L1-0494", "L1-0493")  # 很, 最, 最后, 最好
    group = store.mixup_group("最", "很", store.study_day())
    s = session(store)
    for _ in range(20):
        gaps = s.gaps(group)
        assert {ex.zh for ex, _fits in gaps} == {"[很]", "[最]后", "[最]好"}
        assert all(ex.en for ex, _fits in gaps)
    [alone] = [ex for ex, _fits in s.gaps(group) if ex.zh == "[很]"]
    assert (alone.pinyin, alone.en, alone.word) == ("[hěn]", "very; quite", "L1-0146")


def test_a_comparison_test_asks_for_each_word_where_a_sentence_takes_it_alone(tmp_path):
    """Their request of 2026-12-10: the test of 真 and 真的 almost never had 真 as the answer, since
    no sentence took 真 alone, and three sentences were drawn at random from six."""
    store = Store(progress_path=tmp_path / "p.sqlite")
    for wid in ("L1-0470", "L1-0471"):  # 真, 真的
        store.learn(wid, store.study_day() - timedelta(days=3))
    session = Session(store, Settings(new_per_day=0))
    for _ in range(30):
        gaps = session.gaps("really")
        assert len(gaps) == SIMILAR_GAPS
        assert ["L1-0470"] in [fits for _ex, fits in gaps] and ["L1-0471"] in [fits for _ex, fits in gaps]


def test_example_filled_adds_apostrophe_and_empty_gaps_never_loops(store):
    from chinese_daily.session import Step
    from chinese_daily.store import Example, SimilarGroup

    ex = Example("[平]安", "[píng]ān", "safe")
    assert ex.filled("平") == ("平安", "píng'ān")

    # A group whose examples yield zero usable gaps for the learned words must not queue a test
    learn(store, "L1-0001", "L1-0003")
    g = SimilarGroup("empty-gaps", "none", ["L1-0001", "L1-0003"], {"L1-0001": "a", "L1-0003": "b"},
                     [Example("[不]去", "[bù] qù", "not go")])
    store._similar = [g]
    store._similar_learned = store._learned()
    s = session(store)
    assert s.gaps("empty-gaps") == []
    s.queue = [Step("similar", "empty-gaps")]
    s.finish_similar()
    assert not any(st.direction == "similar" for st in s.queue)
    assert "empty-gaps" not in store.due_similar(s.day)
    # Twins table stores (hanzi, ch, other) so overlapping lookalike groups don't over-exclude
    cols = [r[1] for r in store.db.execute("PRAGMA c.table_info(twins)")]
    assert cols == ["hanzi", "ch", "other"]
