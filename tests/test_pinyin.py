from chinese_daily import pinyin as py


def bases(p):
    return [(s.base, s.tone) for s in py.split_marked(p)]


def test_split_marked():
    assert bases("àihào") == [("ai", 4), ("hao", 4)]
    assert bases("bàba") == [("ba", 4), ("ba", 5)]
    assert bases("Xī'ān") == [("xi", 1), ("an", 1)]
    assert bases("nǚ'ér") == [("nü", 3), ("er", 2)]
    assert bases("zhǐ shàng tán bīng") == [("zhi", 3), ("shang", 4), ("tan", 2), ("bing", 1)]
    assert bases("yìdiǎnr") == [("yi", 4), ("dianr", 3)]
    assert bases("Nán-Běi Cháo") == [("nan", 2), ("bei", 3), ("chao", 2)]
    assert bases("fāng'àn") == [("fang", 1), ("an", 4)]
    assert bases("zěnme") == [("zen", 3), ("me", 5)]


def test_to_numbered():
    assert py.to_numbered("nǐ hǎo") == "ni3 hao3"
    assert py.to_numbered("àihào") == "ai4hao4"
    assert py.to_numbered("bàba") == "ba4ba5"
    assert py.to_numbered("nǚ'ér") == "nv3er2"
    assert py.to_numbered("lǜ") == "lv4"
    assert py.to_numbered("yìdiǎnr") == "yi4dian3r"
    assert py.to_numbered("Xī'ān") == "Xi1an1"
    assert py.to_numbered("Nán-Běi Cháo") == "Nan2-Bei3 Chao2"
    assert py.to_numbered("zhǐ shàng tán bīng") == "zhi3 shang4 tan2 bing1"


def test_numbered_form_passes_the_checker():
    for marked in ("nǐ hǎo", "bàba", "nǚ'ér", "lǜ", "yìdiǎnr", "zhǐ shàng tán bīng", "zěnme"):
        assert py.check(marked, py.to_numbered(marked)).all_ok, marked


def test_typed_forms():
    for typed in ("ni3 hao3", "ni3hao3", "nǐhǎo", "NI3 HAO3"):
        assert py.check("nǐ hǎo", typed).all_ok, typed
    r = py.check("nǐ hǎo", "nihao")
    assert r.sounds_ok and not r.tones_given and not r.all_ok
    assert py.check("lǜ", "lv4").all_ok
    assert py.check("lǜ", "lu:4").all_ok
    assert py.check("bàba", "ba4ba").all_ok
    assert py.check("bàba", "ba4ba5").all_ok
    assert py.check("yìdiǎnr", "yi4dian3r").all_ok


def test_wrong_answers():
    r = py.check("nǐ hǎo", "ni1 hao3")
    assert r.sounds_ok and not r.all_ok
    assert r.syllables[0].tone_ok is False and r.syllables[1].tone_ok is True
    assert not py.check("nǐ hǎo", "ni3").sounds_ok
    assert not py.check("nǐ hǎo", "xyz").readable


def test_a_misspelt_syllable_with_a_tone_is_checked_with_the_rest():
    from chinese_daily.grading import pinyin_score

    for typed in ("gon1zuo4", "gōnzuò", "gon1 zuo4"):  # gong misspelt: zuo is still right
        r = py.check("gōngzuò", typed)
        assert r.readable, typed
        gon, zuo = r.syllables
        assert (gon.typed.base, gon.typed.known, gon.sound_ok) == ("gon", False, False)
        assert zuo.sound_ok and zuo.tone_ok
        assert pinyin_score(r) == 0.6  # gon keeps its initial, zuo is whole
    assert py.parse_typed("gonzuo4") is None  # gon has no tone: where its syllables split is unclear
    assert [(x.base, x.known) for x in py.parse_typed("tsui4hao3")] == [("tsui", False), ("hao", True)]


def test_a_syllable_typed_keeps_its_place_when_another_is_left_out_or_added():
    from chinese_daily.grading import pinyin_score

    r = py.check("zuìhǎo", "hao3")  # hǎo is right, zuì left out
    assert [(sc.typed and sc.typed.base, sc.sound_ok) for sc in r.syllables] == [(None, False), ("hao", True)]
    assert pinyin_score(r) == 0.5
    r = py.check("xièxie", "xie4")  # one of two alike: the first
    assert r.syllables[0].sound_ok and r.syllables[0].tone_ok and r.syllables[1].typed is None
    r = py.check("zuìhǎo", "zui4ma5hao3")  # one too many, wherever it is, comes after the word's own
    assert [sc.expected.base for sc in r.syllables] == ["zui", "hao", ""] and r.syllables[2].typed.base == "ma"
    assert round(pinyin_score(r), 2) == 0.67
    assert py.parse_typed("hello") is None  # two runs of vowels: no syllable
    # but letters alone between spaces (a syllable's own box) are taken as one syllable, tone or not
    assert [(x.base, x.tone, x.known) for x in py.parse_typed("gon zuo4")] == [("gon", None, False), ("zuo", 4, True)]


def test_tone_sandhi_accepted():
    assert py.check("yīqǐ", "yi4 qi3").all_ok
    assert py.check("bù shì", "bu2 shi4").all_ok
    assert py.check("nǐ hǎo", "ni2 hao3").all_ok  # third tone before third tone is said as second
    assert not py.check("hǎo", "hao2").all_ok
    assert py.check("hěn hǎo", "hen2 hao3").all_ok


def test_numbered_to_marked():
    assert py.numbered_to_marked("ni3 hao3") == "nǐ hǎo"
    assert py.numbered_to_marked("lu:4") == "lǜ"
    assert py.numbered_to_marked("Bei3 jing1") == "Běi jīng"
    assert py.numbered_to_marked("ma5") == "ma"
    assert py.mark("liu", 2) == "liú"
    assert py.mark("gou", 3) == "gǒu"


def test_digits_six_to_nine_are_not_valid_tones():
    for bad in ("ni6", "hao9", "ma7", "wo8", "ni39", "ni6 hao3"):
        parsed = py.parse_typed(bad)
        assert parsed is None or all((s.tone or 0) <= 5 for s in parsed), bad
        assert not py.check("nǐ", bad).all_ok


def test_erhua_r_rules():
    assert not py.check("nǐ hǎo", "ni3r hao3r").all_ok
    assert not py.check("nǐ hǎo", "ni3r hao3r").sounds_ok
    assert py.parse_typed("ni3 r") is None  # r does not attach across whitespace
    parsed = py.parse_typed("gon1r")
    assert parsed is not None and [(s.base, s.tone, s.known) for s in parsed] == [("gonr", 1, False)]


def test_tone_sandhi_respects_hanzi_and_context():
    # Non-一/不 characters must not trigger 一/不 sandhi when hanzi is supplied
    assert not py.check("yīshēng", "yi4sheng1", hanzi="医生").all_ok
    assert not py.check("yīyuàn", "yi2yuan4", hanzi="医院").all_ok
    assert not py.check("yīfu", "yi4fu5", hanzi="衣服").all_ok
    assert not py.check("pǎobù", "pao3bu2", hanzi="跑步").all_ok
    assert not py.check("bùfen", "bu2fen5", hanzi="部分").all_ok
    # Standalone 一 and 不 do not take sandhi
    assert not py.check("yī", "yi4", hanzi="一").all_ok
    assert not py.check("yī", "yi2", hanzi="一").all_ok
    assert not py.check("bù", "bu2", hanzi="不").all_ok
    # Dates and ordinals keep first-tone 一
    assert not py.check("yī yuè", "yi2 yue4", hanzi="一月").all_ok
    assert not py.check("yī hào", "yi2 hao4", hanzi="一号").all_ok
    assert not py.check("dì yī", "di4 yi4", hanzi="第一").all_ok
    assert not py.check("dì yī", "di4 yi2", hanzi="第一").all_ok
    # Genuine sandhi with hanzi passes
    assert py.check("yīqǐ", "yi4qi3", hanzi="一起").all_ok
    assert py.check("yīyàng", "yi2yang4", hanzi="一样").all_ok
    assert py.check("yīge", "yi2ge5", hanzi="一个").all_ok
    assert py.check("yīge", "yi4ge5", hanzi="一个").all_ok
    assert py.check("bù shì", "bu2 shi4", hanzi="不是").all_ok
    assert py.check("nǐ hǎo", "ni2 hao3", hanzi="你好").all_ok


def test_single_syllable_neutral_tone_passes_without_digit():
    res = py.check("de", "de")
    assert res.readable and res.tones_given and res.all_ok
    assert py.check("ma", "ma").all_ok
