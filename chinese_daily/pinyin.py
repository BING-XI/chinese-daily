"""Pinyin helpers: tone marks, syllable splitting and checking typed answers."""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from functools import lru_cache

# Standard Mandarin syllables, taken from CC-CEDICT (without tones).
SYLLABLES = frozenset(
    """
    a ai an ang ao ba bai ban bang bao bei ben beng bi bia bian biang biao bie bin bing
    bo bu ca cai can cang cao ce cen ceng cha chai chan chang chao che chen cheng chi
    chong chou chu chua chuai chuan chuang chui chun chuo ci cong cou cu cuan cui cun
    cuo da dai dan dang dao de dei den deng di dia dian diao die ding diu dong dou du
    duan dui dun duo e ei en eng er fa fan fang fei fen feng fiao fo fou fu ga gai gan
    gang gao ge gei gen geng gong gou gu gua guai guan guang gui gun guo ha hai han hang
    hao he hei hen heng hm hng hong hou hu hua huai huan huang hui hun huo ji jia jian
    jiang jiao jie jin jing jiong jiu ju juan jue jun ka kai kan kang kao ke kei ken keng
    kong kou ku kua kuai kuan kuang kui kun kuo la lai lan lang lao le lei leng li lia
    lian liang liao lie lin ling liu lo long lou lu luan lun luo lü lüe m ma mai man mang
    mao me mei men meng mi mian miao mie min ming miu mo mou mu n na nai nan nang nao ne
    nei nen neng ng ni nian niang niao nie nin ning niu nong nou nu nuan nun nuo nü nüe o
    ou pa pai pan pang pao pei pen peng pi pian piao pie pin ping po pou pu pua qi qia
    qian qiang qiao qie qin qing qiong qiu qu quan que qun ran rang rao re ren reng ri
    rong rou ru rua ruan rui run ruo sa sai san sang sao se sei sen seng sha shai shan
    shang shao she shei shen sheng shi shou shu shua shuai shuan shuang shui shun shuo si
    song sou su suan sui sun suo ta tai tan tang tao te tei teng ti tian tiao tie ting
    tong tou tu tuan tui tun tuo wa wai wan wang wei wen weng wo wu xi xia xian xiang xiao
    xie xin xing xiong xiu xu xuan xue xun ya yan yang yao ye yi yin ying yo yong you yu
    yuan yue yun za zai zan zang zao ze zei zen zeng zha zhai zhan zhang zhao zhe zhei
    zhen zheng zhi zhong zhou zhu zhua zhuai zhuan zhuang zhui zhun zhuo zi zong zou zu
    zuan zui zun zuo
    """.split()
)

_TONE_MARKS = {
    "a": "āáǎà",
    "e": "ēéěè",
    "i": "īíǐì",
    "o": "ōóǒò",
    "u": "ūúǔù",
    "ü": "ǖǘǚǜ",
}
# marked vowel -> (plain vowel, tone)
_MARKED: dict[str, tuple[str, int]] = {}
for _base, _marks in _TONE_MARKS.items():
    for _i, _m in enumerate(_marks):
        _MARKED[_m] = (_base, _i + 1)
        _MARKED[_m.upper()] = (_base, _i + 1)

NEUTRAL = 5


@dataclass(frozen=True)
class Syllable:
    base: str  # toneless, lower case, "ü" spelt out, may end in erhua "r"
    tone: int | None  # 1-4, 5 = neutral, None = not given
    known: bool = True  # False for a misspelt syllable typed (parse_typed): no syllable of Mandarin

    def marked(self) -> str:
        return mark(self.base, self.tone)

    @property
    def plain(self) -> str:
        """Base without the erhua r, for comparisons."""
        if self.base.endswith("r") and self.base != "er" and self.base[:-1] in SYLLABLES:
            return self.base[:-1]
        return self.base


def mark(base: str, tone: int | None) -> str:
    """Put the tone mark on the right vowel: a/e first, then the o of ou, else the last vowel."""
    if not tone or tone == NEUTRAL:
        return base
    if "a" in base:
        idx = base.index("a")
    elif "e" in base:
        idx = base.index("e")
    elif "ou" in base:
        idx = base.index("o")
    else:
        vowels = [i for i, c in enumerate(base) if c in "iouü"]
        if not vowels:
            return base
        idx = vowels[-1]
    return base[:idx] + _TONE_MARKS[base[idx]][tone - 1] + base[idx + 1 :]


@lru_cache(maxsize=20000)
def segment(base: str) -> tuple[str, ...] | None:
    """Split toneless letters into the fewest valid syllables.

    A syllable starting with a, e or o may only start a chunk, because pinyin
    writes an apostrophe before it (xī'ān, nǚ'ér). A final syllable may carry an
    erhua r (yìdiǎnr).
    """
    n = len(base)
    best: list[tuple[str, ...] | None] = [None] * (n + 1)
    best[0] = ()
    for i in range(n):
        if best[i] is None:
            continue
        for j in range(i + 1, min(n, i + 7) + 1):
            s = base[i:j]
            ok = s in SYLLABLES or (
                j == n and s.endswith("r") and len(s) > 1 and s[:-1] in SYLLABLES and s != "er"
            )
            if not ok or (i > 0 and s[0] in "aeo"):
                continue
            cand = best[i] + (s,)
            if best[j] is None or len(cand) < len(best[j]):
                best[j] = cand
    return best[n]


# A misspelt syllable: up to six letters, one run of vowels among them ("gon", "tsui", "zwei")
SHAPE = re.compile(r"(?=[a-zü]{1,6}$)[^aeiouü]{0,3}[aeiouü]{1,3}[^aeiouü]{0,3}")
INITIALS = ("zh", "ch", "sh", "b", "p", "m", "f", "d", "t", "n", "l", "g", "k", "h", "j", "q", "x",
            "r", "z", "c", "s", "y", "w")


def split_initial(plain: str) -> tuple[str, str]:
    """A toneless syllable as (initial, final): "zhong" -> ("zh", "ong"), "an" -> ("", "an")."""
    for initial in INITIALS:
        if plain.startswith(initial) and len(plain) > len(initial):
            return initial, plain[len(initial):]
    return "", plain


def _segment_misspelt(base: str, marked: list[bool], numbered: bool, alone: bool = False) -> list[tuple[str, bool]] | None:
    """Letters that `segment` can't split, split into syllables some of which are misspelt, each
    with whether it is a syllable of Mandarin. A misspelt one has up to six letters with one run of
    vowels among them (SHAPE) and a tone of its own, a tone mark in it or, at the end of the letters, the
    tone number after them, so that it can only be meant as a syllable ("gon1" for gong1); or,
    `alone`, the letters are all there is between spaces (a syllable's own box, pinyin_boxes.py),
    and they are taken as one syllable with or without a tone. The fewest misspelt syllables
    first, then the fewest syllables; None if there is no such split."""
    n = len(base)
    best: list[tuple[int, int, tuple[tuple[str, bool], ...]] | None] = [None] * (n + 1)
    best[0] = (0, 0, ())
    for i in range(n):
        if best[i] is None:
            continue
        for j in range(i + 1, min(n, i + 7) + 1):
            s = base[i:j]
            if s in SYLLABLES and not (i > 0 and s[0] in "aeo"):
                misspelt = 0
            elif SHAPE.fullmatch(s) and (any(marked[i:j]) or (j == n and numbered) or (alone and i == 0 and j == n)):
                misspelt = 1
            else:
                continue
            m, k, split = best[i]
            cand = (m + misspelt, k + 1, split + ((s, not misspelt),))
            if best[j] is None or cand[:2] < best[j][:2]:
                best[j] = cand
    return list(best[n][2]) if best[n] else None


def _letters_and_tones(chunk: str) -> tuple[str, list[int]]:
    base_chars: list[str] = []
    tones: list[int] = []
    for ch in chunk:
        if ch in _MARKED:
            b, t = _MARKED[ch]
            base_chars.append(b)
            tones.append(t)
        else:
            base_chars.append(ch.lower())
            tones.append(0)
    return "".join(base_chars), tones


def _normalise(text: str) -> str:
    text = unicodedata.normalize("NFC", text.strip())
    return text.replace("u:", "ü").replace("U:", "ü").replace("v", "ü").replace("V", "ü")


def split_marked(pinyin: str) -> list[Syllable]:
    """Split dictionary pinyin with tone marks ("àihào", "zhǐ shàng tán bīng") into syllables.

    Unmarked syllables are neutral tone. Raises ValueError if it isn't pinyin.
    """
    out: list[Syllable] = []
    for chunk in re.split(r"[\s'’\-·,，]+", _normalise(pinyin)):
        if not chunk:
            continue
        base, tones = _letters_and_tones(chunk)
        seg = segment(base)
        if seg is None:
            raise ValueError(f"not pinyin: {pinyin!r}")
        pos = 0
        for s in seg:
            t = max(tones[pos : pos + len(s)]) or NEUTRAL
            out.append(Syllable(s, t))
            pos += len(s)
    return out


def parse_typed(text: str) -> list[Syllable] | None:
    """Parse what the learner typed: "ni3 hao3", "ni3hao3", "nǐhǎo", "nihao" or "nü3er2".

    A misspelt syllable that has a tone of its own ("gon1zuo4") is read as a syllable all the same,
    not `known` (_segment_misspelt), so that the rest is checked. Returns None if it can't be read
    as pinyin. Tones the learner didn't give are None; a typed 0 or 5 means neutral tone.
    """
    text = _normalise(text).lower()
    if not text:
        return None
    out: list[Syllable] = []
    for chunk in re.split(r"[\s'’\-·,，]+", text):
        if not chunk:
            continue
        runs = re.findall(r"([^\d\s]+)([0-5]?)", chunk)
        if "".join(a + b for a, b in runs) != chunk:
            return None
        for r_idx, (letters, digit) in enumerate(runs):
            base, tones = _letters_and_tones(letters)
            if base == "r":  # "dian3r": erhua typed after the tone number, within the same chunk
                if r_idx > 0 and not digit and out and out[-1].base != "er" and not out[-1].base.endswith("r"):
                    prev = out[-1]
                    out[-1] = Syllable(prev.base + "r", prev.tone, prev.known)
                    continue
                return None
            seg = segment(base)
            pieces = ([(s, True) for s in seg] if seg is not None
                      else _segment_misspelt(base, [t > 0 for t in tones], bool(digit), alone=len(runs) == 1))
            if pieces is None:
                return None
            pos = 0
            for k, (s, known) in enumerate(pieces):
                t: int | None = max(tones[pos : pos + len(s)]) or None
                if k == len(pieces) - 1 and digit:
                    d = int(digit)
                    t = NEUTRAL if d in (0, 5) else d
                out.append(Syllable(s, t, known))
                pos += len(s)
    return out


@dataclass
class SyllableCheck:
    expected: Syllable
    typed: Syllable | None
    sound_ok: bool
    tone_ok: bool | None  # None when no tone was typed


@dataclass
class CheckResult:
    readable: bool
    syllables: list[SyllableCheck] = field(default_factory=list)
    tones_given: bool = False
    tones_tested: bool = True

    @property
    def sounds_ok(self) -> bool:
        return self.readable and all(s.sound_ok for s in self.syllables)

    @property
    def all_ok(self) -> bool:
        return self.sounds_ok and self.tones_given and all(s.tone_ok for s in self.syllables)


_SANDHI_DATES = frozenset("月号")
_SANDHI_NUMERALS = frozenset("零〇一二三四五六七八九十两第")


def tone_accepted(expected: list[Syllable], i: int, typed_tone: int, hanzi: str = "") -> bool:
    """Whether a tone typed for the i-th of the expected syllables counts as right: the tone
    written, or the tone speech changes it to (一 yí/yì, 不 bú, a third tone before a third)."""
    e = expected[i]
    if typed_tone == e.tone:
        return True
    if i + 1 >= len(expected):
        return False
    nxt_tone = expected[i + 1].tone
    chars = "".join(c for c in hanzi if "\u3400" <= c <= "\u9fff") if hanzi else ""
    aligned = bool(chars) and (len(chars) == len(expected) or (len(chars) == len(expected) + 1 and chars.endswith("儿")))
    ch = chars[i] if aligned else ""
    prev_ch = chars[i - 1] if aligned and i > 0 else ""
    next_ch = chars[i + 1] if aligned and i + 1 < len(chars) else ""
    # Tone changes people write as they say them: 3-3 -> 2-3, 不 bú before 4th, 一 yí/yì.
    if e.tone == 3 and typed_tone == 2 and nxt_tone == 3:
        return True
    if e.plain == "bu" and e.tone == 4 and typed_tone == 2 and nxt_tone == 4:
        if not aligned or ch == "不":
            return True
    if e.plain == "yi" and e.tone == 1:
        if aligned and (ch != "一" or prev_ch in _SANDHI_NUMERALS
                        or next_ch in _SANDHI_DATES or next_ch in _SANDHI_NUMERALS):
            return False
        if nxt_tone == 4 and typed_tone == 2:
            return True
        if nxt_tone in (1, 2, 3) and typed_tone == 4:
            return True
        if nxt_tone == NEUTRAL and typed_tone in (2, 4):
            return True
    return False


def _cost(e: Syllable, t: Syllable) -> float:
    """What taking a typed syllable for an expected one costs an alignment: nothing for the same
    sounds, half for the same initial or the same final, else as much as a syllable left out or
    one too many."""
    if t.base == e.base:
        return 0.0
    (ei, ef), (ti, tf) = split_initial(e.base), split_initial(t.base)
    return 0.5 if ei == ti or ef == tf else 1.0


def align(expected: list[Syllable], typed: list[Syllable]) -> list[tuple[int | None, int | None]]:
    """The syllables typed set against the word's: (expected, typed) index pairs in order, None
    for a syllable left out or one too many, by the alignment of least cost (_cost; a syllable
    left out or too many costs 1), so that a right syllable keeps its place when another is left
    out ("hao3" for zuìhǎo is its hǎo, with zuì left out)."""
    n, m = len(expected), len(typed)
    cost = [[0.0] * (m + 1) for _ in range(n + 1)]
    for i in range(n + 1):
        for j in range(m + 1):
            if i == 0 or j == 0:
                cost[i][j] = float(i + j)
                continue
            cost[i][j] = min(cost[i - 1][j - 1] + _cost(expected[i - 1], typed[j - 1]),
                             cost[i - 1][j] + 1, cost[i][j - 1] + 1)
    pairs: list[tuple[int | None, int | None]] = []
    i, j = n, m
    while i or j:  # back from the end, a later syllable left out first where it costs the same,
        # so that a syllable typed once of two alike is the first ("xie4" for xièxie is its xiè)
        if i and cost[i][j] == cost[i - 1][j] + 1:
            pairs.append((i - 1, None))
            i -= 1
        elif i and j and cost[i][j] == cost[i - 1][j - 1] + _cost(expected[i - 1], typed[j - 1]):
            pairs.append((i - 1, j - 1))
            i, j = i - 1, j - 1
        else:
            pairs.append((None, j - 1))
            j -= 1
    return pairs[::-1]


def check(expected_pinyin: str, typed_text: str, tones: bool = True, hanzi: str = "") -> CheckResult:
    """The pinyin typed checked against the word's, syllable by syllable, each syllable typed set
    against the word's by `align`. The result has one check for each of the word's syllables, in
    its order, then one for each syllable too many. With `tones` False (tones not tested), every
    tone counts as right, given or not."""
    try:
        expected = split_marked(expected_pinyin)
    except ValueError:
        return CheckResult(readable=False, tones_tested=tones)
    typed = parse_typed(typed_text)
    if typed is None:
        return CheckResult(readable=False, tones_tested=tones)
    tones_given = any(t.tone is not None for t in typed) or not tones or all(e.tone == NEUTRAL for e in expected)
    result = CheckResult(readable=True, tones_given=tones_given, tones_tested=tones)
    pairs = align(expected, typed)
    matched = {ei: ti for ei, ti in pairs if ei is not None}
    for i, e in enumerate(expected):
        t = typed[matched[i]] if matched[i] is not None else None
        sound_ok = t is not None and t.base == e.base
        tone_ok: bool | None = None
        if t is not None and not tones:
            tone_ok = True
        elif t is not None and tones_given:
            typed_tone = t.tone if t.tone is not None else NEUTRAL
            tone_ok = tone_accepted(expected, i, typed_tone, hanzi)
        result.syllables.append(SyllableCheck(e, t, sound_ok, tone_ok))
    for ei, ti in pairs:
        if ei is None:  # a syllable too many
            result.syllables.append(SyllableCheck(Syllable("", None), typed[ti], sound_ok=False, tone_ok=False))
    return result


def numbered_to_marked(numbered: str) -> str:
    """CC-CEDICT style "ni3 hao3" / "lu:4" -> "nǐ hǎo" / "lǜ"."""
    out = []
    for tok in numbered.split():
        m = re.fullmatch(r"([A-Za-zü:]+)([1-5])?", tok)
        if not m:
            out.append(tok)
            continue
        letters = m.group(1).replace("u:", "ü").replace("U:", "Ü")
        tone = int(m.group(2)) if m.group(2) else NEUTRAL
        cap = letters[:1].isupper()
        marked = mark(letters.lower(), tone)
        out.append(marked[:1].upper() + marked[1:] if cap else marked)
    return " ".join(out)


def numbered_spans(pinyin: str) -> list[tuple[str, int | None]]:
    """Dictionary pinyin as typed with tone numbers, in pieces with each syllable's tone.

    "nǐ hǎo" -> ni3 hao3, "nǚ'ér" -> nv3er2, "yìdiǎnr" -> yi4dian3r, "bàba" -> ba4ba5.
    Neutral syllables get 5, ü is written v, apostrophes are dropped. Raises ValueError
    if it isn't pinyin.
    """
    out: list[tuple[str, int | None]] = []
    for i, word in enumerate(unicodedata.normalize("NFC", pinyin).split()):
        if i:
            out.append((" ", None))
        for piece in re.split(r"(-)", word):
            if piece == "-":
                out.append(("-", None))
                continue
            first = True
            for s in split_marked(piece):
                tone = s.tone or NEUTRAL
                base = s.base.replace("ü", "v")
                text = f"{base[:-1]}{tone}r" if s.plain != s.base else f"{base}{tone}"
                if first and piece[:1].isupper():
                    text = text[:1].upper() + text[1:]
                first = False
                out.append((text, tone))
    return out


def to_numbered(pinyin: str) -> str:
    return "".join(text for text, _tone in numbered_spans(pinyin))


def tone_of(syllable_marked: str) -> int:
    for ch in syllable_marked:
        if ch in _MARKED:
            return _MARKED[ch][1]
    return NEUTRAL
