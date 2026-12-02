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
