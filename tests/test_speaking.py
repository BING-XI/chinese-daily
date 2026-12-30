"""Judging a spoken word, on made-up recordings: the speech model's answer for each frame is
written by hand, and the sound is a tone gliding through a given pitch. No speech model is loaded."""

import json

import numpy as np
import pytest

from chinese_daily import phones as ph
from chinese_daily import pinyin as py
from chinese_daily import pitch, speaking
from chinese_daily.microphone import BLOCK, RATE, Utterances

LEVEL, RISE, DIP, FALL = [240, 240], [175, 185, 215, 255], [200, 172, 158, 165, 215], [265, 225, 160]
SHAPES = {1: LEVEL, 2: RISE, 3: DIP, 4: FALL}


def frames(labels: list[tuple[str, int]], sure: float = 0.99) -> np.ndarray:
    """Log-probabilities in which each label is `sure` likely for its number of frames. Half the
    rest goes to another sound of its kind (f, or o in the same tone), which is thus the next
    likeliest, and the other half to all the other labels alike."""
    rows = []
    for name, n in labels:
        if name == ph.SIL:
            other = "[PAD]"
        elif name[-1].isdigit():
            other = ("e" if name[:-1] == "o" else "o") + name[-1]
        else:
            other = "k" if name == "f" else "f"
        row = np.full(len(ph.PHONES), (1 - sure) / 2 / (len(ph.PHONES) - 2))
        row[ph.INDEX[name]], row[ph.INDEX[other]] = sure, (1 - sure) / 2
        rows += [row] * n
    return np.log(np.array(rows))


def sound(parts: list[tuple[int, list[float] | None]]) -> np.ndarray:
    """Samples at 16 kHz: for each part, that many frames of a voice gliding through the pitches
    given in Hz, or of silence (None)."""
    hz = []
    for n, pitches in parts:
        count = n * pitch.FOLLOW_HOP
        hz.append(np.zeros(count) if pitches is None
                  else np.interp(np.linspace(0, 1, count), np.linspace(0, 1, len(pitches)), pitches))
    hz = np.concatenate(hz)
    phase = 2 * np.pi * np.cumsum(hz) / 16000
    wave = sum(np.sin(k * phase) / k for k in range(1, 6))
    return np.where(hz > 0, 0.3 * wave, 0.0)


def say(pinyin: str, quiet: int = 20) -> tuple[np.ndarray, np.ndarray]:
    """A made-up recording of the syllables given with tone numbers ("ni3 hao3"), each said to its
    tone's textbook pitch: the model's frames and the sound."""
    labels, parts = [(ph.SIL, quiet)], [(quiet, None)]
    for syllable in py.parse_typed(pinyin):
        s = ph.sounds(syllable)
        if s.initial:
            labels.append((s.initial, 8))
        labels += [(f"{f}{s.tone}", 32 // len(s.finals)) for f in s.finals]
        parts.append(((8 if s.initial else 0) + 32, SHAPES.get(s.tone, [200, 190])))
    return frames(labels + [(ph.SIL, quiet)]), sound(parts + [(quiet, None)])


def heard(expected: str, said: str) -> speaking.Heard:
    return speaking.assess(*say(said), expected)


# ---------------------------------------------------------------- the model's sounds
def test_the_labels_are_in_the_speech_models_order():
    assert len(ph.PHONES) == 210
    assert [ph.INDEX[p] for p in ("[SIL]", "a1", "b", "i1", "iii1", "iou1", "j", "rr", "u1", "ve1", "zh")] == [
        1, 3, 28, 60, 95, 115, 120, 143, 147, 197, 209]


@pytest.mark.parametrize("pinyin, phones", [
    ("zhōng", ["zh", "ong1"]), ("yuè", ["ve4"]), ("shì", ["sh", "iii4"]), ("zì", ["z", "ii4"]),
    ("wēng", ["u1", "eng1"]), ("nǚ", ["n", "v3"]), ("jué", ["j", "ve2"]), ("xuǎn", ["x", "van3"]),
    ("yǒu", ["iou3"]), ("liù", ["l", "iou4"]), ("duì", ["d", "ui4"]), ("wèn", ["un4"]), ("yī", ["i1"]),
    ("wǔ", ["u3"]), ("èr", ["er4"]), ("de", ["d", "e5"]), ("diǎnr", ["d", "ian3", "rr"]), ("qù", ["q", "v4"]),
])
def test_a_syllable_as_the_model_hears_it(pinyin, phones):
    assert ph.word_sounds(pinyin)[0].phones() == phones


def test_a_syllable_the_model_has_no_labels_for():
    assert ph.word_sounds("hm") is None and ph.word_sounds("ǹg") is None
    assert ph.word_sounds("not pinyin!") is None


def test_every_syllable_is_spelt_back_as_it_was_written():
    for base in sorted(py.SYLLABLES):
        s = ph.sounds(py.Syllable(base, 1))
        if s is not None and len(s.finals) == 1 and base != "yo":
            assert ph.spelt(s.initial, s.finals[0]) == base, base


def test_a_words_sounds_are_found_in_order_with_pauses_between():
    logp = frames([(ph.SIL, 12), ("n", 6), ("i3", 20), (ph.SIL, 9), ("h", 7), ("ao3", 25), (ph.SIL, 15)])
    found = ph.align(logp, ph.word_sounds("nǐ hǎo"))
    assert [(g.phone, g.syllable, g.start, g.end) for g in found] == [
        ("n", 0, 12, 18), ("i3", 0, 18, 38), ("h", 1, 47, 54), ("ao3", 1, 54, 79)]


def test_a_final_is_found_whatever_tone_it_was_said_with():
    logp = frames([(ph.SIL, 5), ("m", 6), ("a4", 20), (ph.SIL, 5)])
    found = ph.align(logp, ph.word_sounds("mǎ"))
    assert [(g.phone, g.start, g.end) for g in found] == [("m", 5, 11), ("a3", 11, 31)]


def test_too_short_a_recording_holds_no_word():
    assert ph.align(frames([("n", 1), ("i3", 1)]), ph.word_sounds("nǐ hǎo")) is None


def test_the_frames_read_without_a_word_in_mind():
    logp = frames([(ph.SIL, 5), ("m", 6), ("a1", 2), ("a4", 20), (ph.SIL, 5)])
    assert ph.runs(logp) == [("m", 5, 11), ("a4", 13, 33)]


def test_the_syllables_in_the_frames_are_counted():
    assert ph.syllables_heard(frames([(ph.SIL, 9)])) == 0
    assert ph.syllables_heard(say("ni3 hao3")[0]) == 2
    # a final said slowly and heard as two is one syllable; an initial or a pause starts another
    assert ph.syllables_heard(frames([("h", 8), ("a3", 12), ("u2", 14)])) == 1
    assert ph.syllables_heard(frames([("a1", 12), (ph.SIL, 12), ("i1", 12), ("n", 5), ("i3", 12)])) == 3


# ---------------------------------------------------------------- the pitch of a voice
def test_the_pitch_of_a_steady_voice_is_tracked():
    f0 = pitch.follow(sound([(10, None), (40, [200, 200]), (10, None)]))
    voiced = f0[~np.isnan(f0)]
    assert 30 <= len(voiced) <= 46 and np.all(np.abs(voiced - 200) < 2)
    assert np.isnan(f0[:5]).all() and np.isnan(f0[-5:]).all()


def test_the_pitch_of_a_gliding_voice_is_followed():
    f0 = pitch.follow(sound([(40, [150, 300])]))
    voiced = f0[~np.isnan(f0)]
    assert voiced[2] < 175 and voiced[-3] > 270 and np.all(np.diff(voiced[2:-2]) > 0)


def test_an_octave_slip_and_a_spike_are_cleaned_out_of_a_contour():
    hz = np.array([200, 201, 100, 203, 204, 260, 206, 207, 208.0])
    assert np.all(np.abs(pitch.clean(hz) - 204) < 5) and len(pitch.clean(hz)) == len(hz) - 2


# ---------------------------------------------------------------- the tone classifier
def test_the_tone_classifier_is_there_and_knows_a_plain_tone():
    model = speaking.tone_model()
    assert model is not None and model.weights.shape == (24, 5)
    for tone in ph.TONES:
        logp = frames([(ph.SIL, 10), ("m", 8), (f"a{tone}", 30), (ph.SIL, 10)])
        for position in speaking.POSITIONS:
            likely = speaking.tone_probabilities(speaking.tone_evidence(np.exp(logp), 18, 48, position))
            assert likely.sum() == pytest.approx(1) and likely.argmax() + 1 == tone and likely[tone - 1] > 0.7
            others = [t for t in (1, 2, 3, 4) if t != tone]
            assert all(likely[t - 1] < speaking.TONE_OK for t in others), (position, tone, likely)


def test_a_third_tone_that_dips_and_then_rises_is_a_third_tone():
    # said alone and in full, the speech model hears a third tone and then a second
    logp = frames([(ph.SIL, 10), ("h", 8), ("ao3", 14), ("ao2", 16), (ph.SIL, 10)])
    likely = speaking.tone_probabilities(speaking.tone_evidence(np.exp(logp), 18, 48, "alone"))
    assert likely[2] >= speaking.TONE_OK
    assert speaking.assess(logp, np.zeros(58 * pitch.FOLLOW_HOP), "hǎo").right()


def test_without_its_file_the_speech_models_own_tones_are_used(tmp_path):
    assert speaking.ToneModel.load(tmp_path / "none.json") is None
    logp = frames([("m", 8), ("a4", 30)])
    evidence = speaking.tone_evidence(np.exp(logp), 8, 38, "alone")
    assert speaking.tone_probabilities(evidence, None).argmax() == 3
    kept = speaking.tone_model()
    kept.save(tmp_path / "copy.json", note="a copy")
    again = speaking.ToneModel.load(tmp_path / "copy.json")
    assert np.allclose(again.weights, kept.weights, atol=1e-4) and np.allclose(again.probabilities(evidence),
                                                                              kept.probabilities(evidence), atol=1e-3)


# ---------------------------------------------------------------- the judgement
def test_a_word_said_right_scores_as_right_and_nearly_in_full():
    h = heard("nǐ hǎo", "ni2 hao3")  # the first third tone said as a second, as speech does
    assert h.found and [s.sound_ok and s.tone_ok for s in h.syllables] == [True, True]
    assert h.right() and 0.95 < h.score() < 1 and h.numbered() == "ni3hao3"
    assert h.syllables[0].start == pytest.approx(0.2) and h.syllables[1].end == pytest.approx(1.0)
    assert len(h.syllables[0].pitch) == speaking.POINTS


@pytest.mark.parametrize("word, said, tone", [("mǎ", "ma1", 1), ("mā", "ma2", 2), ("mà", "ma1", 1), ("má", "ma4", 4)])
def test_a_wrong_tone_is_heard_and_costs_half_the_syllable(word, said, tone):
    h = heard(word, said)
    s, = h.syllables
    assert s.sound_ok and not s.tone_ok and s.tone == tone and s.spelt == "ma"
    assert h.score() == pytest.approx(1 - 0.85 * 0.5) and not h.right()
    assert h.right(tones=False) and h.score(tones=False) > 0.95  # with tones not tested, it costs nothing


def test_a_wrong_initial_is_heard():
    h = heard("nǐ", "li3")
    s, = h.syllables
    assert not s.initial_ok and s.final_ok and s.tone_ok and s.spelt == "li"
    assert h.score() == pytest.approx(0.74) and h.numbered() == "li3"  # 74.5% by its parts: kept under the mark


def test_a_wrong_final_takes_its_tone_with_it():
    h = heard("hǎo", "hou3")
    s, = h.syllables
    assert s.initial_ok and not s.final_ok and s.spelt == "hou"
    assert h.score() == pytest.approx(1 - 0.85 * 0.8)


def test_the_likeliest_sound_but_one_still_counts_as_the_words_own():
    row = np.full(len(ph.PHONES), 0.02 / (len(ph.PHONES) - 3))
    row[[ph.INDEX["b"], ph.INDEX["t"], ph.INDEX["d"]]] = 0.6, 0.09, 0.29  # b likeliest, then d, then t
    logp = np.concatenate([frames([(ph.SIL, 10)]), np.log(np.array([row] * 8)), frames([("a1", 30), (ph.SIL, 10)])])
    quiet = np.zeros(58 * pitch.FOLLOW_HOP)
    assert speaking.assess(logp, quiet, "dā").syllables[0].initial_ok  # the next likeliest
    t, = speaking.assess(logp, quiet, "tā").syllables  # third, and under SOUND_OK
    assert not t.initial_ok and t.initial == "b" and t.spelt == "ba"
    row[[ph.INDEX["t"], ph.INDEX["d"]]] = 0.11, 0.27
    logp[10:18] = np.log(row)
    assert speaking.assess(logp, quiet, "tā").syllables[0].initial_ok  # third, but likely enough


def test_the_likeliest_but_one_does_not_count_when_the_model_is_all_but_sure_of_the_other():
    row = np.full(len(ph.PHONES), 0.01 / (len(ph.PHONES) - 2))
    row[[ph.INDEX["x"], ph.INDEX["sh"]]] = 0.98, 0.01  # as it heard a learner's 是
    logp = np.concatenate([frames([(ph.SIL, 10)]), np.log(np.array([row] * 20)), frames([("iii4", 20), (ph.SIL, 10)])])
    s, = speaking.assess(logp, np.zeros(60 * pitch.FOLLOW_HOP), "shì").syllables
    assert not s.initial_ok and s.initial == "x" and s.initial_p == pytest.approx(0.01, abs=0.002)
    row[[ph.INDEX["x"], ph.INDEX["sh"]]] = 0.96, 0.03  # likely enough to be the model's own slip
    logp[10:30] = np.log(row)
    assert speaking.assess(logp, np.zeros(60 * pitch.FOLLOW_HOP), "shì").syllables[0].initial_ok


def test_the_sounds_heard_as_others_are_named():
    assert heard("shì", "xun4").mistaken() == (("initial", "sh", "x"), ("final", "iii", "vn"))
    assert heard("le", "lou5").mistaken() == (("final", "e", "ou"),)
    assert heard("nǐ hǎo", "ni3 hao3").mistaken() == () and heard("mǎ", "ma1").mistaken() == ()  # a tone is no sound
    assert speaking.Heard.nothing("shì").mistaken() == ()


def test_one_syllable_wrong_in_a_word_of_two():
    assert heard("péngyou", "peng2 you5").right()
    h = heard("lǎoshī", "lao3 shi4")
    assert [s.tone_ok for s in h.syllables] == [True, False] and h.numbered() == "lao3shi4"
    assert h.score() == pytest.approx(0.74)  # 79% by its parts


# ---------------------------------------------------------------- how sure, and the score
def said(initial_p, final_p, tone_p, ok=(True, True, True)) -> speaking.Said:
    return speaking.Said("h" if initial_p is not None else None, "ao", 3, *ok, initial_p=initial_p, final_p=final_p,
                         tone_p=tone_p)


def test_a_word_heard_right_scores_by_how_sure_the_judge_was():
    from chinese_daily.memory import SPEAK_RIGHT, right

    sure = speaking.Heard("hǎo", [said(1.0, 1.0, 1.0)], True)
    assert sure.right() and sure.score() == 1 and sure.sureness() == 1
    unsure = speaking.Heard("hǎo", [said(0.9, 0.8, 0.4)], True)
    assert unsure.sureness() == pytest.approx((0.3 * 0.9 + 0.3 * 0.8 + 0.5 * 0.4) / 1.1)
    assert unsure.score() == pytest.approx(1 - 0.25 * (1 - unsure.sureness())) == pytest.approx(0.9114, abs=1e-4)
    assert unsure.least_sure() == (0, "tone", 0.4)
    # with tones not tested the tone has no say; a syllable with no initial has none to be sure of
    assert unsure.score(tones=False) == pytest.approx(1 - 0.25 * (1 - 0.85)) and unsure.least_sure(False) == (0, "final", 0.8)
    assert speaking.Heard("ǎo", [said(None, 0.5, 1.0)], True).sureness() == pytest.approx((0.3 * 0.5 + 0.5) / 0.8)
    # however unsure, a word heard right is right, and a word with a part wrong never is
    barely = speaking.Heard("hǎo", [said(0.0, 0.0, 0.0)], True)
    assert barely.score() == SPEAK_RIGHT and right(barely.score(), True)
    wrong = speaking.Heard("hǎo hǎo hǎo hǎo", [said(1.0, 1.0, 1.0)] * 3 + [said(1.0, 1.0, 0.0, (True, True, False))], True)
    assert not wrong.right() and wrong.score() == pytest.approx(0.74) and not right(wrong.score(), True)


def test_a_word_heard_wrong_and_accepted_scores_as_one_heard_right():
    wrong = speaking.Heard("hǎo", [said(0.9, 0.9, 0.05, (True, True, False))], True)
    assert wrong.score() == pytest.approx(0.575)
    assert wrong.score(accepted=True) == pytest.approx(1 - 0.25 * (1 - (0.27 + 0.27 + 0.025) / 1.1))
    assert 0.75 < wrong.score(accepted=True) < 0.9


def test_a_sound_the_model_is_less_sure_of_scores_lower():
    crisp, _ = say("ma1")
    vague = np.concatenate([frames([(ph.SIL, 20), ("m", 8)]), frames([("a1", 32)], sure=0.55), frames([(ph.SIL, 20)])])
    quiet = np.zeros(80 * pitch.FOLLOW_HOP)
    a, b = speaking.assess(crisp, quiet, "mā"), speaking.assess(vague, quiet, "mā")
    assert a.right() and b.right() and b.score() < a.score() - 0.03
    assert b.syllables[0].final_p == pytest.approx(0.55, abs=0.01) and a.syllables[0].final_p == pytest.approx(0.99, abs=0.01)
    assert b.least_sure()[1] in ("final", "tone") and a.syllables[0].initial_p == pytest.approx(0.99, abs=0.01)
    assert heard("ǎo", "ao3").syllables[0].initial_p is None


def test_another_word_altogether_scores_nothing_much():
    assert heard("nǐ hǎo", "xie4 xie4").score() < 0.5


def test_more_speech_than_the_word_is_no_try_at_it():
    talk = "ta1 men5 shuo1 zhe4 ge5 dong1 xi5 hen3 hao3"  # a video talking in the room
    assert not heard("gè", talk).found and not heard("péngyou", talk).found
    assert heard("wǒmen dōu hěn hǎo", "wo3 men5 dou1 hen3 hao3").found  # as long as the word is
    # one syllable drawn out for two seconds is no word either
    logp = frames([(ph.SIL, 10), ("g", 8), ("e4", 200), (ph.SIL, 10)])
    assert not speaking.assess(logp, np.zeros(228 * pitch.FOLLOW_HOP), "gè").found
    assert heard("gè", "ge4 ge4 ge4").found  # said twice or thrice it is still a try


def test_nothing_said_is_nothing_heard():
    quiet = speaking.assess(frames([(ph.SIL, 80)]), np.zeros(80 * pitch.FOLLOW_HOP), "nǐ hǎo")
    assert not quiet.found and quiet.score() == 0 and quiet.numbered() == ""
    assert not speaking.assess(*say("ni3"), "hm").found  # a word the model can't hear


def test_what_was_heard_is_set_against_the_word_like_typed_pinyin():
    check = heard("mà", "ma1").check()
    assert check.readable and check.sounds_ok and not check.all_ok
    assert check.syllables[0].typed.marked() == "mā"
    assert heard("mà", "ma1").check(tones=False).all_ok
    assert not speaking.Heard.nothing("mǎ").check().readable


def test_what_was_heard_survives_being_written_down():
    h = heard("nǐ hǎo", "ni2 hao4")
    back = speaking.Heard.from_json(json.loads(json.dumps(h.to_json())))
    assert back == h and back.score() == h.score()


def test_a_voice_learns_its_range_from_what_it_says():
    voice = speaking.Voice()
    for _ in range(speaking.VOICE_KNOWN):
        assert not voice.known
        speaking.assess(*say("ma4"), "mà", voice)
    assert voice.known and 150 < voice.low < 190 and 230 < voice.high < 270
    h = speaking.assess(*say("ma1"), "mā", voice)
    assert h.high - h.low >= speaking.LEAST_SPAN and min(h.syllables[0].pitch) > 0  # high in the voice


def test_a_voice_is_kept_in_a_file(tmp_path):
    voice = speaking.Voice(120.0, 210.0, 9)
    voice.save(tmp_path / "voice.json")
    assert speaking.Voice.load(tmp_path / "voice.json") == voice
    assert speaking.Voice.load(tmp_path / "none.json") == speaking.Voice()


# ---------------------------------------------------------------- how sounds are made
def test_every_sound_the_model_hears_has_a_note_on_how_it_is_made():
    from chinese_daily import sounds

    notes = sounds.notes()
    for kind, labels in (("initial", [x for x in ph.INITIALS if x != "rr"]), ("final", ph.FINALS)):
        for label in labels:
            sound = notes.sound(kind, label)
            assert sound is not None and sound.name and len(sound.made) > 10, (kind, label)
    for tone in "12345":
        assert notes.sound("tone", tone).name.endswith("tone") and len(notes.sound("tone", tone).made) > 40
    assert len(notes.sounds) == 63
    for kind in sounds.KINDS:  # the list's order has every sound once
        assert sorted(sounds.ORDER[kind]) == sorted(label for k, label in notes.sounds if k == kind)
    for pair, differ in notes.pairs.items():
        assert len(pair) == 2 and len(differ) > 20, pair
        kinds = {kind for label in pair for kind in sounds.KINDS if notes.sound(kind, label)}
        assert len(kinds) == 1, pair  # two initials, two finals or two tones, both with a note
    assert notes.differ("2", "3") and {"x", "s", "ch"} <= {o.label for o, _ in notes.taken_for("initial", "sh")}
    assert {o.label for o, _ in notes.taken_for("tone", "3")} == {"2", "4", "1", "5"}
    assert notes.differ("sh", "x") == notes.differ("x", "sh") != "" and notes.differ("sh", "m") == ""
    assert notes.sound("final", "v").name == "ü" and notes.sound("final", "iii").name.startswith("i after zh")


def test_a_words_sounds_are_found_for_the_examples():
    from chinese_daily import sounds

    assert sounds.has("shì", "initial", "sh") and sounds.has("shì", "final", "iii")
    assert not sounds.has("shì", "final", "i") and not sounds.has("xī", "final", "iii")
    assert sounds.has("xuéxí", "final", "ve") and sounds.has("nǚ'ér", "final", "v") and sounds.has("wēng", "final", "eng")
    assert not sounds.has("not pinyin!", "initial", "n")
    assert sounds.has("nǐ hǎo", "tone", "3") and not sounds.has("nǐ hǎo", "tone", "4")
    assert sounds.has("wǒmen", "tone", "5")


def test_each_sounds_record_is_tallied_from_what_was_said(tmp_path):
    from datetime import date

    from chinese_daily import sounds

    log = tmp_path / "speech.jsonl"

    def line(day: str, h: speaking.Heard) -> str:
        return json.dumps({"at": f"{day}T10:00:00", "word": "w", "pinyin": h.pinyin, "wav": "", "heard": h.to_json()})

    old = heard("shì", "shi4").to_json()
    for s in old["syllables"]:  # as logged before the judge kept how sure it was
        del s["initial_p"], s["final_p"], s["tone_p"]
    log.write_text("\n".join([
        line("2026-11-30", heard("shì", "xun4")),      # sh heard as x, the i of shi as ün: no tone to judge
        line("2026-12-01", heard("shì", "shi2")),      # the sounds right, the tone a second
        line("2026-12-01", heard("shì", "shi4")),
        line("2026-12-01", heard("nǐ hǎo", "ni2 hao3")),
        line("2026-12-01", speaking.Heard.nothing("shì")),
        json.dumps({"at": "2026-12-01T11:00:00", "word": "w", "pinyin": "shì", "wav": "", "heard": old}),
        "not json",
    ]) + "\n", encoding="utf-8")
    record = sounds.tally(log)
    sh, i, fourth = record[("initial", "sh")], record[("final", "iii")], record[("tone", "4")]
    assert (sh.tries, sh.right, dict(sh.heard)) == (4, 3, {"x": 1})
    assert (i.tries, i.right, dict(i.heard)) == (4, 3, {"vn": 1})
    assert (fourth.tries, fourth.right, dict(fourth.heard)) == (3, 2, {"2": 1})
    assert 0.7 < sh.sureness < 0.76 and record[("tone", "3")].tries == 2 and record[("initial", "n")].right == 1
    later = sounds.tally(log, since=date(2026, 12, 1))
    assert later[("initial", "sh")].tries == 3 and not later[("initial", "sh")].heard
    assert sounds.tally(tmp_path / "none.jsonl") == {}


# ---------------------------------------------------------------- cutting the microphone's sound
def room(seconds: float, level: float = 0.003, seed: int = 0) -> np.ndarray:
    return np.random.default_rng(seed).normal(0, level, int(seconds * RATE))


def word(seconds: float = 0.5) -> np.ndarray:
    return sound([(int(seconds * 100), [200, 220])])


def test_a_word_is_cut_out_of_the_rooms_noise():
    cutter = Utterances()
    stream = np.concatenate([room(1.0), word(0.5) + room(0.5, seed=1), room(1.2, seed=2)])
    found = [u for i in range(0, len(stream), 400) for u in cutter.feed(stream[i: i + 400])]
    assert len(found) == 1
    assert 0.5 + 0.2 < len(found[0]) / RATE < 0.5 + 0.7  # the word, with some of the quiet round it
    assert not cutter.speaking


def test_two_words_with_a_pause_between_are_two_utterances():
    cutter = Utterances()
    stream = np.concatenate([room(0.5), word(), room(1.0, seed=1), word(0.4), room(1.0, seed=2)])
    assert len(cutter.feed(stream)) == 2


def test_a_click_and_silence_are_no_utterance():
    cutter = Utterances()
    click = np.concatenate([room(0.5), sound([(4, [900, 900])]), room(1.5, seed=1)])
    assert cutter.feed(click) == [] and cutter.feed(room(2.0, seed=3)) == []


def test_what_is_being_said_can_be_taken_before_the_pause():
    cutter = Utterances()
    assert cutter.feed(np.concatenate([room(0.5), word(0.4)])) == [] and cutter.speaking
    taken = cutter.flush()
    assert taken is not None and len(taken) >= 0.4 * RATE and not cutter.speaking
    assert cutter.flush() is None


def test_a_louder_room_needs_a_louder_voice():
    cutter = Utterances()
    assert cutter.feed(np.concatenate([room(1.0, 0.05), 0.2 * word() + room(0.5, 0.05, 1), room(1.0, 0.05, 2)])) == []
    assert len(cutter.feed(np.concatenate([word() * 3, room(1.0, 0.05, 3)]))) == 1
    assert len(room(0.01)) == BLOCK


def talk(seconds: float, level: float = 0.02) -> np.ndarray:
    """Someone talking in the room, a video say: syllables with short gaps, at about this level."""
    voice = np.concatenate([sound([(14, [180, 200]), (4, None), (10, [210, 170]), (7, None)])] * int(seconds / 0.35 + 1))
    voice = voice[: int(seconds * RATE)]
    return voice * level / np.sqrt(np.mean(voice ** 2)) + room(seconds, 0.001, 9)


def test_a_video_talking_in_the_room_is_not_cut_out_as_words():
    cutter = Utterances()
    assert cutter.feed(talk(9.0)) == [] and not cutter.speaking
    # once it has stopped, a voice louder than it was is heard, however long the wait
    assert cutter.feed(room(2.5)) == []
    assert len(cutter.feed(np.concatenate([word(), room(1.0, seed=1)]))) == 1


def test_a_video_that_starts_after_the_page_is_taken_for_the_room_grown_louder():
    cutter = Utterances()
    assert cutter.feed(room(1.5)) == []
    assert cutter.feed(talk(12.0)) == []  # too long for a word: dropped, and the room learned again
    assert cutter.room > 0.008 and not cutter.speaking
    assert len(cutter.feed(np.concatenate([room(2.5, seed=2), word(), room(1.0, seed=1)]))) == 1


def test_a_voice_over_the_video_has_to_stand_out_from_it():
    loud, soft = Utterances(), Utterances()
    video = talk(6.0)
    over = video.copy()
    over[3 * RATE: 3 * RATE + len(word())] += word()  # five times as loud as the video
    assert len(loud.feed(np.concatenate([over, room(1.0)]))) == 1
    over = video.copy()
    over[3 * RATE: 3 * RATE + len(word())] += 0.15 * word()  # no louder than it
    assert soft.feed(np.concatenate([over, room(1.0)])) == []


def test_a_word_said_as_soon_as_a_later_page_appears_is_heard():
    cutter = Utterances()
    assert len(cutter.feed(np.concatenate([room(0.5), word(), room(1.0, seed=1)]))) == 1  # the room is known now
    cutter.reset()  # the next page
    assert len(cutter.feed(np.concatenate([room(0.05, seed=2), word(), room(1.0, seed=3)]))) == 1


# ---------------------------------------------------------------- regression tests
def test_omitted_initial_aligned_to_silence_is_never_marked_ok():
    # A frame dominated by [SIL]=0.999 where 'h' happens to have the highest noise among initials
    sil = np.full(len(ph.PHONES), 0.001 / (len(ph.PHONES) - 1))
    sil[ph.SIL_ID] = 0.999
    sil[ph.INDEX["h"]] *= 1.5
    sil /= sil.sum()
    logp = np.concatenate([np.log(np.array([sil] * 15)), frames([("ao3", 30), (ph.SIL, 10)])])
    h = speaking.assess(logp, np.zeros(len(logp) * pitch.FOLLOW_HOP), "hǎo")
    assert h.found and not h.syllables[0].initial_ok and h.syllables[0].initial is None
    assert h.syllables[0].final_ok and h.numbered() == "ao3"


def test_wrong_final_with_tones_false_does_not_charge_tone_cost():
    s = speaking.Said("h", "ou", 3, initial_ok=True, final_ok=False, tone_ok=True)
    assert s.score(tones=True) == pytest.approx(1 - 0.3 - 0.5)
    assert s.score(tones=False) == pytest.approx(1 - 0.3)


def test_voice_learn_recovers_from_nonpositive_state_and_saves_atomically(tmp_path):
    voice = speaking.Voice(low=0.0, high=0.0, said=5)
    voice.learn(np.linspace(150.0, 250.0, 20))
    assert voice.said == 1 and 150 <= voice.low < voice.high <= 250
    path = tmp_path / "voice.json"
    voice.save(path)
    assert speaking.Voice.load(path) == voice


def test_phones_align_handles_empty_inputs_and_keeps_log_emissions_nonpositive():
    assert ph.align(frames([(ph.SIL, 10)]), []) is None
    assert ph.align(np.empty((0, len(ph.PHONES))), ph.word_sounds("mā")) is None
    assert ph.runs(np.empty((0, len(ph.PHONES)))) == []


def test_weng_and_yo_spell_correctly_when_heard_right():
    assert ph.spelt(None, ("u", "eng")) == "weng"
    assert ph.spelt(None, "eng", expected="weng") == "weng"
    assert ph.spelt(None, "eng") == "eng"
    assert ph.spelt(None, "o", expected="yo") == "yo"
    assert ph.spelt(None, "o") == "o"
    h_weng = heard("wēng", "weng1")
    assert h_weng.right() and h_weng.numbered() == "weng1"
    assert h_weng.check().syllables[0].typed.marked() == "wēng"
    h_yo = heard("yō", "yo1")
    assert h_yo.right() and h_yo.numbered() == "yo1"
    assert h_yo.check().syllables[0].typed.marked() == "yō"


def test_sounds_tally_uses_study_day_boundary(tmp_path):
    from datetime import date, datetime, timezone

    from chinese_daily import sounds

    log = tmp_path / "speech.jsonl"
    h = heard("shì", "shi4").to_json()
    # 02:30 local is before 04:00 -> belongs to study day 2026-11-30
    early = json.dumps({"at": "2026-12-01T02:30:00", "word": "w", "pinyin": "shì", "wav": "", "heard": h})
    # Aware timestamp corresponding to 2026-12-01 10:00 local -> belongs to study day 2026-12-01
    aware_dt = datetime(2026, 12, 1, 10, 0).astimezone().astimezone(timezone.utc)
    aware = json.dumps({"at": aware_dt.isoformat(), "word": "w", "pinyin": "shì", "wav": "", "heard": h})
    log.write_text(early + "\n" + aware + "\n", encoding="utf-8")
    dec1 = sounds.tally(log, since=date(2026, 12, 1))
    assert dec1[("initial", "sh")].tries == 1
    nov30 = sounds.tally(log, since=date(2026, 11, 30))
    assert nov30[("initial", "sh")].tries == 2


def test_utterances_flush_clears_preroll_and_decode_pcm_buffers_remainder():
    from PySide6.QtMultimedia import QAudioFormat

    from chinese_daily.microphone import _decode_pcm

    cutter = Utterances()
    assert cutter.feed(np.concatenate([room(0.5), word(0.4)])) == [] and cutter.speaking
    assert cutter.flush() is not None
    assert cutter.blocks == []

    fmt = QAudioFormat()
    fmt.setSampleRate(RATE)
    fmt.setChannelCount(1)
    fmt.setSampleFormat(QAudioFormat.SampleFormat.Int16)
    pcm = np.array([1000, -2000, 3000], dtype="<i2").tobytes()
    s1, rem1 = _decode_pcm(pcm[:3], fmt)  # 1 sample + 1 stray byte
    assert len(s1) == 1 and len(rem1) == 1
    s2, rem2 = _decode_pcm(rem1 + pcm[3:], fmt)
    assert len(s2) == 2 and rem2 == b""
    assert np.allclose(np.concatenate([s1, s2]) * 32768.0, [1000, -2000, 3000])

    # Stereo 48 kHz Float32 fallback resamples cleanly to 16 kHz mono
    fmt48 = QAudioFormat()
    fmt48.setSampleRate(48000)
    fmt48.setChannelCount(2)
    fmt48.setSampleFormat(QAudioFormat.SampleFormat.Float)
    stereo = np.repeat(np.linspace(-0.5, 0.5, 480, dtype="<f4")[:, None], 2, axis=1)
    out, rem = _decode_pcm(stereo.tobytes(), fmt48)
    assert rem == b"" and abs(len(out) - 160) <= 2


def test_listen_truncated_wav_and_short_resample(tmp_path):
    import wave

    from chinese_daily import listen

    # Short resample (< 97 samples) must not inflate length
    short = np.ones(20, dtype=np.float64)
    down = listen.resample(short, 48000, 16000)
    assert len(down) <= 10

    # Truncated stereo 16-bit WAV (odd trailing byte) does not crash reshape
    wav_path = tmp_path / "trunc.wav"
    with wave.open(str(wav_path), "wb") as f:
        f.setnchannels(2)
        f.setsampwidth(2)
        f.setframerate(16000)
        f.writeframes(np.zeros(20, dtype="<i2").tobytes())
    raw = wav_path.read_bytes()
    wav_path.write_bytes(raw[:-1])  # drop 1 byte
    data, rate = listen.read_wav(wav_path)
    assert rate == 16000 and len(data) == 9


def test_tts_forced_words_cleans_up_single_char_and_jieba_prefixes():
    import logging

    import jieba
    from pypinyin import Style, lazy_pinyin, load_phrases_dict
    from pypinyin.constants import PHRASES_DICT

    from chinese_daily.tts import Speaker

    jieba.setLogLevel(logging.WARNING)
    speaker = Speaker.__new__(Speaker)
    speaker.jieba, speaker.load_phrases_dict = jieba, load_phrases_dict
    jieba.dt.check_initialized()

    before_huan = lazy_pinyin("还", style=Style.TONE3)
    rare = "测试生造词甲"
    assert rare not in jieba.dt.FREQ and rare not in PHRASES_DICT
    with speaker._forced_words([("还", ["huán"]), (rare, ["cè", "shì", "shēng", "zào", "cí", "jiǎ"])]):
        assert lazy_pinyin("还", style=Style.TONE3) == ["huan2"]
    assert lazy_pinyin("还", style=Style.TONE3) == before_huan
    assert rare not in jieba.dt.FREQ and rare not in PHRASES_DICT


def test_audio_missing_file_never_spawns_tts_and_hearing_timeout_and_reset(monkeypatch):
    import os
    import time

    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication

    from chinese_daily import audio, microphone

    QApplication.instance() or QApplication([])
    speech = audio.Speech("zf_001")
    spawned = []
    monkeypatch.setattr(speech, "_ensure_proc", lambda: spawned.append(True) or None)
    assert speech.play("file", "/nonexistent/clip.wav") is False
    assert spawned == [] and speech.waiting_to_play is None
    speech.stop()
    assert speech.player.source().isEmpty()

    ear = microphone.Hearing()
    failed = []
    ear.failed.connect(lambda n, msg: failed.append((n, msg)))
    ear.is_ready = True
    ear.asked = {1: {"sent": time.monotonic() - microphone.HEAR_TIMEOUT - 1, "pinyin": "mā"}}
    ear._check_timeouts()
    assert len(failed) == 1 and ear.asked == {}
    ear.unlogged[2] = ({}, {})
    ear.reset()
    assert ear.unlogged == {}


def test_assess_uses_hanzi_for_yi_and_bu_sandhi():
    # 一月 (January): 一 stays tone 1 before 月, so saying yíyuè is rejected when hanzi is passed
    h_date_wrong = speaking.assess(*say("yi2 yue4"), "yīyuè", hanzi="一月")
    assert h_date_wrong.found and not h_date_wrong.syllables[0].tone_ok and not h_date_wrong.right()
    assert speaking.assess(*say("yi1 yue4"), "yīyuè", hanzi="一月").right()
    # 衣裤 (clothes): 衣 is not 一, so tone 2 is not accepted as sandhi
    assert not speaking.assess(*say("yi2 ku4"), "yīkù", hanzi="衣裤").right()
    assert speaking.assess(*say("yi1 ku4"), "yīkù", hanzi="衣裤").right()
    # 布袋 (cloth bag): 布 is not 不, whereas 不要 (don't) still accepts búyào
    assert not speaking.assess(*say("bu2 dai4"), "bùdài", hanzi="布袋").right()
    assert speaking.assess(*say("bu2 yao4"), "bùyào", hanzi="不要").right()
    assert speaking.assess(*say("yi4 qi3"), "yīqǐ", hanzi="一起").right()


def test_phones_spelt_disambiguates_confused_finals():
    for ini in ("zh", "ch", "sh", "r", "z", "c", "s"):
        assert ph.spelt(ini, "i") == f"{ini}i"
        assert ph.spelt(ini, "i", disambiguate=True) == f"{ini}-i"
    assert ph.spelt("sh", "iii", disambiguate=True) == "shi"
    assert ph.spelt("z", "ii", disambiguate=True) == "zi"
    for ini in ("j", "q", "x"):
        for fin in ("u", "uan", "un"):
            assert ph.spelt(ini, fin) == f"{ini}{fin}"
            assert ph.spelt(ini, fin, disambiguate=True) == f"{ini}-{fin}"
        assert ph.spelt(ini, "v", disambiguate=True) == f"{ini}u"
        assert ph.spelt(ini, "van", disambiguate=True) == f"{ini}uan"
        assert ph.spelt(ini, "vn", disambiguate=True) == f"{ini}un"


def test_heard_disambiguates_wrong_final_that_would_look_like_expected():
    # shì expects sh + iii4; saying sh + i4 must render as sh-ì instead of identical-looking shì
    logp = frames([(ph.SIL, 15), ("sh", 8), ("i4", 30), (ph.SIL, 15)])
    h = speaking.assess(logp, np.zeros(len(logp) * pitch.FOLLOW_HOP), "shì")
    assert h.found and h.syllables[0].initial_ok and not h.syllables[0].final_ok
    assert h.numbered() == "sh-i4"
    assert h.check().syllables[0].typed.marked() == "sh-ì"
    assert "sh-ì*" in h.describe()

    # jù expects j + v4; saying j + u4 renders as j-ù
    logp_ju = frames([(ph.SIL, 15), ("j", 8), ("u4", 30), (ph.SIL, 15)])
    h_ju = speaking.assess(logp_ju, np.zeros(len(logp_ju) * pitch.FOLLOW_HOP), "jù")
    assert h_ju.found and h_ju.syllables[0].initial_ok and not h_ju.syllables[0].final_ok
    assert h_ju.numbered() == "j-u4"
    assert h_ju.check().syllables[0].typed.marked() == "j-ù"
    assert "j-ù*" in h_ju.describe()

    # zì expects z + ii4; saying z + i4 renders as z-ì
    logp_zi = frames([(ph.SIL, 15), ("z", 8), ("i4", 30), (ph.SIL, 15)])
    h_zi = speaking.assess(logp_zi, np.zeros(len(logp_zi) * pitch.FOLLOW_HOP), "zì")
    assert h_zi.numbered() == "z-i4" and h_zi.check().syllables[0].typed.marked() == "z-ì"

    # Saying shì right stays normal shì
    h_ok = heard("shì", "shi4")
    assert h_ok.right() and h_ok.numbered() == "shi4" and h_ok.check().syllables[0].typed.marked() == "shì"


def test_assess_evaluates_erhua_rr_and_preserves_json_compatibility():
    from chinese_daily.memory import SPEAK_RIGHT

    # Said with erhua rr: passes and spells with r
    with_rr = frames([(ph.SIL, 15), ("d", 8), ("ian3", 28), ("rr", 8), (ph.SIL, 15)])
    h_ok = speaking.assess(with_rr, np.zeros(len(with_rr) * pitch.FOLLOW_HOP), "diǎnr")
    assert h_ok.found and h_ok.right() and h_ok.syllables[0].erhua_ok
    assert h_ok.numbered() == "dian3r"
    assert h_ok.check().syllables[0].typed.marked() == "diǎnr"
    assert "diǎnr" in h_ok.describe() and "*" not in h_ok.describe()

    # Said without erhua rr: erhua_ok is False, sound_ok is False, and no r is shown
    no_rr = frames([(ph.SIL, 15), ("d", 8), ("ian3", 30), (ph.SIL, 15)])
    h_miss = speaking.assess(no_rr, np.zeros(len(no_rr) * pitch.FOLLOW_HOP), "diǎnr")
    assert h_miss.found and h_miss.syllables[0].final_ok and not h_miss.syllables[0].erhua_ok
    assert not h_miss.syllables[0].sound_ok and not h_miss.right() and h_miss.score() < SPEAK_RIGHT
    assert h_miss.numbered() == "dian3"
    assert h_miss.check().syllables[0].typed.marked() == "diǎn"
    assert "diǎn*" in h_miss.describe()

    # Mostly-silence frames where rr happens to be slightly >= SOUND_LEAST still fail non-silence mass
    sil_rr = np.full(len(ph.PHONES), 0.02 / (len(ph.PHONES) - 2))
    sil_rr[ph.SIL_ID] = 0.95
    sil_rr[ph.INDEX["rr"]] = 0.03
    logp_sil = np.concatenate([frames([(ph.SIL, 15), ("d", 8), ("ian3", 28)]),
                               np.log(np.array([sil_rr] * 8)), frames([(ph.SIL, 15)])])
    h_sil = speaking.assess(logp_sil, np.zeros(len(logp_sil) * pitch.FOLLOW_HOP), "diǎnr")
    assert h_sil.found and not h_sil.syllables[0].erhua_ok

    # JSON round-trip and backwards compatibility when erhua_ok is absent
    back = speaking.Heard.from_json(json.loads(json.dumps(h_miss.to_json())))
    assert back == h_miss and not back.syllables[0].erhua_ok
    legacy = h_ok.to_json()
    del legacy["syllables"][0]["erhua_ok"]
    assert speaking.Heard.from_json(legacy).syllables[0].erhua_ok is True


def test_utterances_quiet_dynamic_mic_no_self_poisoning_and_immediate_resume():
    from chinese_daily.microphone import _meter_level

    # 1. Quiet dynamic-mic voice (rms ~ 0.008 over 0.0005 room) is detected reliably
    quiet_room = lambda s, seed=0: room(s, level=0.0005, seed=seed)
    quiet_voice = word(0.35) * 0.032  # RMS ~ 0.0082
    cutter = Utterances()
    got = cutter.feed(np.concatenate([quiet_room(0.5), quiet_voice + quiet_room(0.35, 1), quiet_room(1.0, 2)]))
    assert len(got) == 1

    # 2. A brief mid-level onset / breath ramp (0.25 s) does not poison the room floor and drop the word
    cutter = Utterances()
    cutter.feed(quiet_room(1.0))
    ramp = room(0.25, level=0.005, seed=5)
    got = cutter.feed(np.concatenate([ramp, quiet_voice, quiet_room(1.0, 6)]))
    assert len(got) >= 1

    # 3. Speaking immediately after reset() (e.g. next page or after Listen resumes) is caught with no blind window
    cutter = Utterances()
    cutter.feed(quiet_room(0.5))
    cutter.reset()
    got = cutter.feed(np.concatenate([quiet_voice, quiet_room(1.0, 7)]))
    assert len(got) == 1

    # 4. Recovering from a temporarily elevated room level does not deadlock when the user retries
    cutter = Utterances()
    cutter.feed(room(1.0, level=0.014, seed=8))
    normal_voice = word(0.45) * 0.11  # RMS ~ 0.028, typical ATR2100x voice
    got = cutter.feed(np.concatenate([quiet_room(0.8, 9), normal_voice, quiet_room(1.0, 10)]))
    assert len(got) == 1

    # 5. Low-frequency (< 40 Hz) desk rumble / DC offset is attenuated by the high-pass detector
    t = np.arange(int(1.0 * RATE)) / RATE
    rumble = 0.015 * np.sin(2 * np.pi * 25 * t) + 0.05  # DC + 25 Hz rumble
    cutter = Utterances()
    cutter.feed(quiet_room(0.5))
    assert cutter.feed(np.concatenate([rumble, quiet_room(1.0, 11)])) == []

    # 6. Perceptual meter curve maps normal dynamic-mic RMS (~0.025) to a clearly visible reading
    assert 0.4 <= _meter_level(0.025) <= 0.65 and _meter_level(0.0005) < 0.08

