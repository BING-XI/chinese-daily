"""Questions on hearing tones, asked on words not begun (hearing.py), and the tones page."""

import json
import os
import re
import random
from collections import Counter
from datetime import datetime, timezone

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest  # noqa: E402

from chinese_daily import hearing  # noqa: E402
from chinese_daily.paths import CONTENT_DB  # noqa: E402
from chinese_daily.session import Session, Step  # noqa: E402
from chinese_daily.settings import Settings  # noqa: E402
from chinese_daily.store import Store  # noqa: E402
from chinese_daily.theme import TONE_SHAPES, pair_shapes  # noqa: E402

pytestmark = pytest.mark.skipif(not CONTENT_DB.exists(), reason="run tools/build_content.py first")

# 冰箱 1+1, 高峰 1+1, 关机 1+1, 技巧 4+3, 当晚 4+3, 东西 1+5, 可以 3+3, 明天 2+1
BINGXIANG, GAOFENG, GUANJI, JIQIAO, DANGWAN, DONGXI, KEYI, MINGTIAN = (
    "L4-0048", "L6-0309", "L2-0201", "L4-0363", "L7-0765", "L1-0086", "L2-0322", "L1-0248")
WORDS = {BINGXIANG: ("冰箱", "bīngxiāng"), GAOFENG: ("高峰", "gāofēng"), GUANJI: ("关机", "guānjī"),
         JIQIAO: ("技巧", "jìqiǎo"), DANGWAN: ("当晚", "dàngwǎn"), DONGXI: ("东西", "dōngxi"),
         KEYI: ("可以", "kěyǐ"), MINGTIAN: ("明天", "míngtiān")}
WO, WOMEN = "L1-0380", "L1-0381"  # 我 我们


class Clock:
    def __init__(self):
        self.t = datetime(2026, 11, 23, 10, 0).astimezone().astimezone(timezone.utc)

    def __call__(self):
        return self.t


@pytest.fixture
def store(tmp_path):
    return Store(progress_path=tmp_path / "p.sqlite", clock=Clock())


def write_clips(words=WORDS, voices=("cloned-A", "cloned-B"), pitch: dict | None = None):
    """An index of clips of these words in these voices (the files need not exist); `pitch` gives
    the pitch measured in each clip of a voice, as the tool lists it."""
    hearing.FOLDER.mkdir(parents=True, exist_ok=True)
    clips = [{"word_id": wid, "hanzi": hz, "pinyin": pin, "voice": v, "file": f"{v}/{wid}.ogg",
              **({"pitch": pitch[v]} if pitch and v in pitch else {})}
             for wid, (hz, pin) in words.items() for v in voices]
    hearing.INDEX.write_text(json.dumps({"voices": {}, "clips": clips}, ensure_ascii=False), encoding="utf-8")


def pass_first_stage(store):
    """Answers that pass every contrast of two tones, so that questions offer all five."""
    for a, b in hearing.CONTRASTS:
        for _ in range(hearing.PASS_LAST // 2):  # two syllables each
            store.record_tone(BINGXIANG, store.study_day(), "hear", None, "11", True, voice="cloned-A",
                              choices=f"{a}{b}")


def test_a_pair_is_the_tones_a_word_of_two_syllables_writes():
    assert hearing.pair_of("bīngxiāng") == (1, 1) and hearing.pair_of("dōngxi") == (1, 5)
    assert hearing.pair_of("wǒ") is None and hearing.pair_of("nǐ hǎo ma") is None
    assert hearing.pair_of("ma ma") is None  # a first syllable is never neutral
    assert len(hearing.PAIRS) == 20


def test_no_clips_before_the_tool_has_run(store):
    assert hearing.clips() == [] and hearing.pick(store, store.study_day()) is None


def test_words_begun_and_words_sharing_a_character_with_one_are_left_out(store):
    write_clips()
    day = store.study_day()
    store.learn(KEYI, day)  # 可以
    store.learn("L2-0202", day)  # 关心
    usable = {c.word_id for c in hearing.usable(store)}
    assert KEYI not in usable and GUANJI not in usable  # 关机 shares 关
    assert usable == set(WORDS) - {KEYI, GUANJI}


def test_a_pair_got_wrong_comes_more_often_and_a_word_asked_today_less(store):
    write_clips()
    day = store.study_day()
    for _ in range(6):
        store.record_tone(JIQIAO, day, "hear", None, "42", False, voice="cloned-A")  # 4+3 missed
        store.record_tone(BINGXIANG, day, "hear", None, "11", True, voice="cloned-A")  # 1+1 right
    pairs = Counter(hearing.pick(store, day, rng=random.Random(i)).pair for i in range(400))
    # 4+3 misses 7 in 8, 1+1 one in 8, the untried 1+5, 3+3 and 2+1 one in 2
    assert pairs[(4, 3)] > 5 * pairs[(1, 1)] > 0 and pairs[(4, 3)] > pairs[(1, 5)]
    words = Counter(hearing.pick(store, day, pair=(4, 3), rng=random.Random(i)).word_id for i in range(50))
    assert words == {DANGWAN: 50}  # 技巧 has been asked today
    assert hearing.pick(store, day, avoid={DANGWAN, JIQIAO}, pair=(4, 3)) is None


def test_the_record_counts_pairs_and_tones_and_leaves_out_syllables_speech_may_change(store):
    write_clips()
    day = store.study_day()
    store.record_tone(JIQIAO, day, "hear", None, "42", False, voice="cloned-A")
    store.record_tone(KEYI, day, "hear", None, "23", True, voice="cloned-B")  # 可 said ké
    store.record_tone(DONGXI, day, "hear", None, "15", True, voice="cloned-B")
    store.record_tone(WOMEN, day, "hear", None, "35", True)  # a learned word, before: not counted
    pairs, tones = hearing.tallies(store, day)
    assert {p: (t.right, t.tries) for p, t in pairs.items()} == {(4, 3): (0, 1), (3, 3): (1, 1), (1, 5): (1, 1)}
    assert (tones[4].right, tones[4].tries) == (1, 1)
    assert (tones[3].right, tones[3].tries, tones[3].heard) == (1, 2, Counter({"2": 1}))  # 巧 and 以, not 可
    assert (tones[5].right, tones[5].tries) == (1, 1)


def test_a_lesson_asks_hearing_on_a_word_not_begun_and_keeps_its_voice(store):
    write_clips()
    day = store.study_day()
    store.learn(WOMEN, day)
    s = Session(store, Settings(new_per_day=0, sentences_per_day=0))
    step = s._tone_question()
    assert step.direction == "hear" and step.ref in WORDS and step.clip.endswith(f"/{step.ref}.ogg")
    s.queue = [step]
    s.answer_tone("11", False)
    assert store.db.execute("SELECT word_id, kind, voice FROM tone_tries").fetchall() == [
        (step.ref, "hear", step.clip.split("/")[0])]


def test_only_words_said_as_written_can_be_asked_with_two_tones():
    assert hearing.fixed("bīngxiāng") and hearing.fixed("jìqiǎo")
    assert not hearing.fixed("kěyǐ")  # 可 is said ké before 以
    assert not hearing.fixed("bùyào") and not hearing.fixed("yīqǐ")  # said búyào, yìqǐ
    assert hearing.fixed("búyào")  # written as said
    clip = hearing.Clip(JIQIAO, "技巧", "jìqiǎo", "cloned-A", "cloned-A/x.ogg")
    assert hearing.fits(clip, (3, 4)) and not hearing.fits(clip, (1, 4))
    one = hearing.Clip(BINGXIANG, "冰箱", "bīngxiāng", "cloned-A", "cloned-A/x.ogg")
    assert hearing.fits(one, (1, 4)) and hearing.fits(one, (1, 3))


def test_all_contrasts_are_always_open_and_passing_is_monotonic():
    assert hearing.open_contrasts({}) == list(hearing.CONTRASTS)
    nearly = [True] * 15 + [False] * 5
    assert not hearing.passed(nearly)  # 15 of 20
    assert hearing.open_contrasts({(1, 4): nearly}) == list(hearing.CONTRASTS)
    passed = [False] * 30 + [True] * 16 + [False, True, True, True]  # the last 20: 19 right
    assert hearing.passed(passed)
    # Later misses never un-pass a contrast
    assert hearing.passed(passed + [False] * 30)
    assert hearing.open_contrasts({c: [True] * 20 for c in hearing.CONTRASTS}) == list(hearing.CONTRASTS)


def test_questions_offer_all_five_tones_while_contrast_drills_count_separately(store):
    write_clips()
    day = store.study_day()
    s = Session(store, Settings(new_per_day=0, sentences_per_day=0))
    step = s._tone_question()
    assert step.tones == ()  # always all five tones, no stage-1 lock gate
    clip, choices = hearing.question(store, day, rng=random.Random(0))
    assert clip is not None and choices is None
    # Explicit contrast drills still record `choices` and stay separate from 5-tone tallies
    store.record_tone(BINGXIANG, day, "hear", None, "14", False, voice="cloned-A", choices="14")
    assert store.db.execute("SELECT typed, choices FROM tone_tries").fetchall() == [("14", "14")]
    assert hearing.contrast_record(store) == {(1, 4): [True, False]}
    assert hearing.tallies(store, day) == ({}, {})  # the pairs and tones count five choices only
    store.record_tone(JIQIAO, day, "hear", None, "34", False, voice="cloned-A", choices="34")
    record = hearing.contrast_record(store)
    assert record[(3, 4)][-2:] == [False, False]  # 技巧 is 4 + 3


def test_tone3_contrast_balances_pair_weights_across_syllables(store):
    day = store.study_day()
    # (1, 1), (1, 3), (3, 1); (3, 3) is excluded by fixed()
    words = {BINGXIANG: ("冰箱", "bīngxiāng"), "L1-0174": ("机场", "jīchǎng"),
             "L1-0213": ("老师", "lǎoshī"), KEYI: ("可以", "kěyǐ")}
    write_clips(words)
    tone_counts = Counter()
    for i in range(600):
        clip = hearing.pick(store, day, contrast=(1, 3), rng=random.Random(i))
        assert clip.pair in ((1, 1), (1, 3), (3, 1))
        for t in clip.pair:
            tone_counts[t] += 1
    # Balanced so Tone 3 is ~45.5% of syllables (rather than 33% under uniform pair weights)
    share_3 = tone_counts[3] / (tone_counts[1] + tone_counts[3])
    assert 0.41 < share_3 < 0.50


def test_falls_handles_single_syllables_and_voices_of_filters_flat_fourth_tones():
    falling = (5.0, 4.0, 2.5, 1.0, 0.0)
    flat = (1.5, 1.4, 1.2, 1.0, 0.8)
    assert hearing.falls(hearing.Clip("x", "唱", "chàng", "v", "v/x.ogg", pitch=(falling,)))
    assert not hearing.falls(hearing.Clip("x", "唱", "chàng", "v", "v/x.ogg", pitch=(flat,)))
    assert not hearing.falls(hearing.Clip("x", "唱", "chàng", "v", "v/x.ogg", pitch=((),)))
    assert hearing.falls(hearing.Clip("x", "唱", "chàng", "v", "v/x.ogg", pitch=None))
    # voices_of filters out another voice whose fourth tone does not fall
    write_clips({"L1-0040": ("唱", "chàng")}, voices=("cloned-A", "cloned-B", "cloned-C"),
                pitch={"cloned-A": [list(falling)], "cloned-B": [list(flat)], "cloned-C": [list(falling)]})
    clip_a = next(c for c in hearing.clips() if c.voice == "cloned-A")
    assert [c.voice for c in hearing.voices_of(clip_a)] == ["cloned-C"]


def test_with_no_clips_a_lesson_asks_no_tone_question(store):
    day = store.study_day()
    store.learn("L2-0035", day, half_life=30, days=5)  # 不要, which says 不 as bú
    s = Session(store, Settings(new_per_day=0, sentences_per_day=0))
    assert s._tone_question() is None  # a learned word is never asked about


def test_pairs_are_drawn_as_they_are_said():
    assert pair_shapes(3, 1)[0] == [(0, 2), (1, 1)]  # the half third
    assert pair_shapes(3, 3)[0] == TONE_SHAPES[2]
    assert pair_shapes(3, 4)[1] == TONE_SHAPES[4]
    assert pair_shapes(4, 4)[0][-1] == (1, 3)  # the first fourth falls halfway
    assert pair_shapes(4, 1)[1] == [(0, 3), (1, 3)]  # a first tone after a fourth: level, at the middle
    assert all(pair_shapes(a, 1)[1] == TONE_SHAPES[1] for a in (1, 2, 3))
    assert [pair_shapes(a, 5)[1][0][1] for a in (1, 2, 3, 4)] == [2, 3, 4, 1]  # the neutral tone's height


def test_the_tones_page_plays_pairs_and_runs_practice(store):
    from PySide6.QtWidgets import QApplication, QPushButton

    from chinese_daily import window as window_module

    played = []

    class SilentSpeech:
        voice = "zf_001"

        def play(self, kind, ref):
            played.append((kind, ref))
            return True

        def __getattr__(self, name):
            return lambda *a, **k: False

    write_clips()
    app = QApplication.instance() or QApplication([])
    store.learn(WO, store.study_day())
    win = window_module.LessonWindow(store, Settings(new_per_day=0, sentences_per_day=0, drawing=False),
                                     SilentSpeech())
    win.resize(1300, 900)
    win.open()
    win.render_home()

    def text():
        app.processEvents()
        return " ".join(w.text() for w in win.scroll.widget().findChildren(type(win.title)))

    def buttons():
        app.processEvents()
        return [b.text() for b in win.footer.findChildren(QPushButton) if not b.isHidden()]

    win.show_tones_page()
    assert win.page == "hearing" and len(win.pair_cells) == 20
    assert "TONE PAIRS" in text() and "SECOND SYLLABLE" in text() and "TONE CHANGES" in text()
    assert "TONE CONTRASTS" in text() and "first or fourth" in re.sub(r"<[^>]+>", "", text())
    win.pair_cells[(4, 3)].clicked.emit()
    assert played[-1][0] == "file" and played[-1][1].endswith((f"{JIQIAO}.ogg", f"{DANGWAN}.ogg"))
    assert "Practise this pair" in buttons()
    win.practise_hearing((4, 3))
    assert "Which tones do you hear?" in text()
    first = win.tone.step.ref
    win._pick_key(4)
    win._pick_key(3)
    win._enter()
    assert "Another voice" in buttons()
    win._enter()
    assert win.tone.step.ref != first  # the other word of the pair
    win._pick_key(1)
    win._pick_key(1)
    win._enter()
    assert "Back to the tones  ⏎" in buttons()  # no word of the pair is left
    win._enter()
    assert win.page == "hearing" and win.count.text().startswith("1 of 2 right just now")
    rows = store.db.execute("SELECT word_id, typed, right FROM tone_tries ORDER BY id").fetchall()
    assert rows == [(first, "43", 1), (({JIQIAO, DANGWAN} - {first}).pop(), "11", 0)]
    win.render_sound("tone", "3")
    win._enter()  # back to the list it came from
    assert win.page == "hearing"
    win.practise_hearing(contrast=(1, 4))  # two tones offered: the other keys do nothing
    tones = [b.text() for b in win.scroll.widget().findChildren(QPushButton) if b.objectName() == "choice"]
    assert tones == ["1   first", "4   fourth"] and win.tone.choices == (1, 4)
    win._pick_key(2)
    assert win.tone.given == []
    win._pick_key(1)
    win._pick_key(1)
    win._enter()
    win._enter()
    assert store.db.execute("SELECT typed, choices FROM tone_tries ORDER BY id DESC LIMIT 1").fetchone() == ("11", "14")



def test_a_result_draws_the_pitch_measured_in_the_clip_played_and_in_another_voice_once_played(store):
    from PySide6.QtWidgets import QApplication

    from chinese_daily import window as window_module

    class SilentSpeech:
        voice = "zf_001"

        def __getattr__(self, name):
            return lambda *a, **k: False

    level, falls = [[1.0] * 5, [0.5] * 5], [[4.0, 2.0, 0.0, -2.0, -4.0], []]  # 箱 too little voiced to follow
    write_clips({BINGXIANG: WORDS[BINGXIANG]}, pitch={"cloned-A": level, "cloned-B": falls})
    assert {c.voice: c.pitch for c in hearing.clips()} == {
        "cloned-A": ((1.0,) * 5, (0.5,) * 5), "cloned-B": ((4.0, 2.0, 0.0, -2.0, -4.0), ())}
    app = QApplication.instance() or QApplication([])
    store.learn(WO, store.study_day())
    win = window_module.LessonWindow(store, Settings(new_per_day=0, sentences_per_day=0, drawing=False),
                                     SilentSpeech())
    win.resize(1300, 900)
    win.open()
    win.render_home()
    win.show_tones_page()
    win.practise_hearing((1, 1))
    assert win.tone_pitch is None  # the question shows nothing of the clip
    win._pick_key(1)
    win._pick_key(1)
    win._enter()
    app.processEvents()
    drawn = win.tone_pitch.text()
    assert drawn.startswith("<img ")
    assert "Pitch" in [w.text() for w in win.scroll.widget().findChildren(type(win.title))]
    win._another_voice()
    assert win.tone_pitch.text().startswith("<img ") and win.tone_pitch.text() != drawn
    assert win._clip_pitch(None) == ""
    assert win._clip_pitch(hearing.Clip(BINGXIANG, "冰箱", "bīngxiāng", "cloned-C", "cloned-C/x.ogg")) == ""  # not measured
    win._enter()
    assert win.page == "hearing"  # the run had the one word


def test_a_first_stage_question_plays_only_clips_whose_fourth_tones_clearly_fall():
    def clip(pinyin, pitch):
        return hearing.Clip("x", "字字", pinyin, "v", "v/x.ogg", pitch=pitch)

    level = (1.0, 1.1, 1.0, 0.9, 1.0)
    assert hearing.falls(clip("dàjiā", ((5.0, 4.2, 3.0, 2.1, 1.4), level)))  # falls 3.6 semitones
    assert not hearing.falls(clip("dàjiā", ((2.0, 1.8, 1.5, 1.2, 0.6), level)))  # 1.4: barely falls
    assert not hearing.falls(clip("dàjiā", ((), level)))  # too little voiced to follow
    assert hearing.falls(clip("dàjiā", None))  # not measured
    assert hearing.falls(clip("bīngxiāng", (level, level)))  # no fourth tone in it
    flat = clip("dàjiā", ((2.0, 1.8, 1.5, 1.2, 0.6), level))
    assert not hearing.fits(flat, (1, 4)) and hearing.fits(clip("dàjiā", ((5.0, 4.2, 3.0, 2.1, 1.4), level)), (1, 4))


def test_word_clips_prioritise_human_recordings_dedup_speakers_and_skip_missing_files():
    voices = ("cloned-Luilui6666", "recorded-Luilui6666", "cloned-Alpha", "recorded-Alpha", "cloned-Beta", "cloned-Missing")
    write_clips({"L1-0024": ("比", "bǐ")}, voices=voices)
    # Create files for all except cloned-Missing
    for v in voices[:-1]:
        p = hearing.FOLDER / v / "L1-0024.ogg"
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(b"OggS")
    got = [c.voice for c in hearing.word_clips("L1-0024")]
    # Real human recordings come first, cloned-Alpha is deduped against recorded-Alpha,
    # cloned-Luilui6666 is deprioritised/deduped, and missing files are excluded.
    assert got == ["recorded-Alpha", "recorded-Luilui6666", "cloned-Beta"]

    # Deprioritised voice still works as fallback when it is the only verified clip
    write_clips({"L1-0024": ("比", "bǐ")}, voices=("cloned-Luilui6666",))
    assert [c.voice for c in hearing.word_clips("L1-0024")] == ["cloned-Luilui6666"]

    # Northeastern accent preference selects tagged Northeastern voices in alternating F/M order
    ne_voices = ("recorded-CanonNi", "cloned-ne-M2", "cloned-ne-F1", "cloned-ne-M1", "cloned-ne-F2")
    clips = [{"word_id": "L1-0024", "hanzi": "比", "pinyin": "bǐ", "voice": v, "file": f"{v}/L1-0024.ogg"}
             for v in ne_voices]
    voice_meta = {v: ({"accent": "northeastern"} if v.startswith("cloned-ne-") else {}) for v in ne_voices}
    hearing.INDEX.write_text(json.dumps({"voices": voice_meta, "clips": clips}), encoding="utf-8")
    for v in ne_voices:
        p = hearing.FOLDER / v / "L1-0024.ogg"
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(b"OggS")
    assert [c.voice for c in hearing.word_clips("L1-0024", "northeastern")] == [
        "cloned-ne-F1", "cloned-ne-M1", "cloned-ne-F2", "cloned-ne-M2",
    ]
    # Mixed Standard Mandarin ("") keeps human recordings ahead of clones
    assert hearing.word_clips("L1-0024", "")[0].voice == "recorded-CanonNi"
    # human_only=True strictly excludes cloned voices and returns [] if no recorded-* clip exists
    assert [c.voice for c in hearing.word_clips("L1-0024", "northeastern", human_only=True)] == ["recorded-CanonNi"]
    write_clips({"L1-0024": ("比", "bǐ")}, voices=("cloned-ne-F1",))
    p = hearing.FOLDER / "cloned-ne-F1" / "L1-0024.ogg"
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(b"OggS")
    assert hearing.word_clips("L1-0024", "northeastern", human_only=True) == []
    # tone_example_clips returns real human recordings of mā/má/mǎ/mà only
    write_clips({"L1-0225": ("妈", "mā")}, voices=("cloned-ne-F1", "recorded-Yue_Tan"))
    for v in ("cloned-ne-F1", "recorded-Yue_Tan"):
        fp = hearing.FOLDER / v / "L1-0225.ogg"
        fp.parent.mkdir(parents=True, exist_ok=True)
        fp.write_bytes(b"OggS")
    assert [c.voice for c in hearing.tone_example_clips("1")] == ["recorded-Yue_Tan"]
