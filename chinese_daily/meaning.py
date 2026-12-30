"""Checking typed English meanings against CC-CEDICT glosses and course uses.

Parses dictionary glosses into normalised senses, handles measure-word and numeric glosses, and
marks typed answers as right, nearly right, or wrong. See docs/reading.md for the grading rules."""

from __future__ import annotations

import re
from functools import lru_cache

CJK = re.compile(r"[⺀-鿿豈-﫿\U00020000-\U0002fa1f]+")

# Words that carry no meaning of their own; a sense made only of these keeps them.
STOP = frozenset(
    "a an the to be of sb sth sb's sth's one's oneself someone something somebody etc in on at "
    "for with by as or and it its is are am was were been being that this which who from into "
    "than".split()
)
# Dictionary jargon: an answer must match some other word of the sense.
GENERIC = frozenset(
    "used particle marker word words indicating indicate indicates expressing express expresses "
    "modal form bound grammatical suffix prefix classifier measure variant abbr lit fig literally "
    "figuratively usu usually esp also written literary colloquial informal formal see same "
    "opposed verb noun adjective adverb after before followed only sentence end math sports mw".split()
)
# A measure word's gloss names what it counts ("classifier for vehicles"), and so may an answer
# ("for counting vehicles", "measure word for vehicles", "MW for vehicles"): `words` makes the words
# before what is counted one word, MW. Such a gloss is right only for an answer naming a measure word
# (`_matches`).
# Light modifiers/auxiliaries/function words that are too vague to match a 2-word sense alone via
# the half-content rule (e.g. "right" must not match "right now", "what" must not match "in what way").
LIGHT = frozenset(
    "all right what way how not no have has had do does did go goes went come came "
    "make get take give put set keep let would could should will shall may might can "
    "there here very too so just only about like feel".split()
)
# Word-bounded contractions expanded in words() so "don't have" matches "to not have" and
# "do not" matches "don't", while keeping "'s" (possessive on 的) and "sb's" intact.
WORD_CONTRACTIONS = (
    (re.compile(r"\bcan't\b"), "can not"),
    (re.compile(r"\bcannot\b"), "can not"),
    (re.compile(r"\bwon't\b"), "will not"),
    (re.compile(r"\bshan't\b"), "shall not"),
    (re.compile(r"\blet's\b"), "let us"),
    (re.compile(r"\bthere's\b"), "there is"),
    (re.compile(r"\bit's\b"), "it is"),
    (re.compile(r"\bthat's\b"), "that is"),
    (re.compile(r"\bwhat's\b"), "what is"),
    (re.compile(r"(?<=[a-z])n't\b"), " not"),
    (re.compile(r"(?<=[a-z])'m\b"), " am"),
    (re.compile(r"(?<=[a-z])'re\b"), " are"),
    (re.compile(r"(?<=[a-z])'ve\b"), " have"),
    (re.compile(r"(?<=[a-z])'ll\b"), " will"),
    (re.compile(r"(?<=[a-z])'d\b"), " would"),
)
STRAY_SEMI = re.compile(r"(?<=[a-z])';(?=[a-z])")
MW = "mw"
MW_LEADS = (("classifier", "for"), ("measure", "word", "for"), ("measure", "words", "for"), ("counter", "for"),
            ("mw", "for"), ("for", "counting"), ("counting",))
MW_GENERIC = frozenset("thing things object objects item items".split())
NEGATIONS = frozenset(
    "not no never don't dont doesn't doesnt didn't didnt won't wont haven't havent hasn't hasnt "
    "hadn't hadnt wasn't wasnt weren't werent aren't arent isn't isnt wouldn't wouldnt couldn't "
    "couldnt shouldn't shouldnt cannot can't cant shan't shant mustn't mustnt ain't aint without "
    "non nothing nobody none nowhere neither nor".split()
)
IRREGULAR = {
    **dict.fromkeys("is are am was were been being".split(), "be"),
    **dict.fromkeys("has had".split(), "have"),
    **dict.fromkeys("does did done doing".split(), "do"),
    **dict.fromkeys("goes went gone going".split(), "go"),
    # Unambiguous irregular verb and noun inflections (omitting homographs like left, saw, rose, bit, found, thought).
    **dict.fromkeys("ate eaten".split(), "eat"),
    **dict.fromkeys("gave given".split(), "give"),
    "came": "come",
    **dict.fromkeys("took taken".split(), "take"),
    "made": "make",
    **dict.fromkeys("got gotten".split(), "get"),
    "told": "tell",
    **dict.fromkeys("knew known".split(), "know"),
    "bought": "buy",
    "brought": "bring",
    "built": "build",
    "caught": "catch",
    **dict.fromkeys("chose chosen".split(), "choose"),
    **dict.fromkeys("drank drunk".split(), "drink"),
    **dict.fromkeys("drove driven".split(), "drive"),
    "fallen": "fall",
    **dict.fromkeys("flew flown".split(), "fly"),
    **dict.fromkeys("forgot forgotten".split(), "forget"),
    **dict.fromkeys("grew grown".split(), "grow"),
    "heard": "hear",
    "held": "hold",
    "kept": "keep",
    "lost": "lose",
    "meant": "mean",
    "met": "meet",
    "paid": "pay",
    "ran": "run",
    "said": "say",
    "sold": "sell",
    "sent": "send",
    "slept": "sleep",
    **dict.fromkeys("spoke spoken".split(), "speak"),
    "spent": "spend",
    "stood": "stand",
    **dict.fromkeys("swam swum".split(), "swim"),
    "taught": "teach",
    "understood": "understand",
    **dict.fromkeys("wore worn".split(), "wear"),
    **dict.fromkeys("wrote written".split(), "write"),
    **dict.fromkeys("began begun".split(), "begin"),
    **dict.fromkeys("broke broken".split(), "break"),
    **dict.fromkeys("drew drawn".split(), "draw"),
    **dict.fromkeys("hid hidden".split(), "hide"),
    **dict.fromkeys("rode ridden".split(), "ride"),
    "risen": "rise",
    **dict.fromkeys("sang sung".split(), "sing"),
    **dict.fromkeys("sank sunk".split(), "sink"),
    **dict.fromkeys("shook shaken".split(), "shake"),
    **dict.fromkeys("stole stolen".split(), "steal"),
    **dict.fromkeys("threw thrown".split(), "throw"),
    **dict.fromkeys("woke woken".split(), "wake"),
    "became": "become",
    **dict.fromkeys("blew blown".split(), "blow"),
    "bitten": "bite",
    "burnt": "burn",
    "dealt": "deal",
    "dug": "dig",
    "dreamt": "dream",
    "fed": "feed",
    "fought": "fight",
    **dict.fromkeys("forgave forgiven".split(), "forgive"),
    **dict.fromkeys("froze frozen".split(), "freeze"),
    "hung": "hang",
    "knelt": "kneel",
    "learnt": "learn",
    "lent": "lend",
    **dict.fromkeys("rang rung".split(), "ring"),
    "sought": "seek",
    "shone": "shine",
    "shown": "show",
    **dict.fromkeys("shrank shrunk".split(), "shrink"),
    "smelt": "smell",
    "spelt": "spell",
    "spilt": "spill",
    "spoilt": "spoil",
    "stuck": "stick",
    "struck": "strike",
    **dict.fromkeys("swore sworn".split(), "swear"),
    "swept": "sweep",
    **dict.fromkeys("tore torn".split(), "tear"),
    "children": "child",
    "men": "man",
    "women": "woman",
    "feet": "foot",
    "teeth": "tooth",
    "mice": "mouse",
    "geese": "goose",
    "knives": "knife",
    "wives": "wife",
    "halves": "half",
    "shelves": "shelf",
    "wolves": "wolf",
    "thieves": "thief",
    "loaves": "loaf",
}
UK_US = {
    "storey": "story", "grey": "gray", "colour": "color", "colourful": "colorful",
    "favour": "favor", "favourite": "favorite", "favourable": "favorable", "unfavourable": "unfavorable",
    "honour": "honor", "honourable": "honorable", "humour": "humor", "humorous": "humorous",
    "labour": "labor", "labourer": "laborer", "neighbour": "neighbor", "neighbourhood": "neighborhood",
    "flavour": "flavor", "flavourful": "flavorful", "behaviour": "behavior", "behavioural": "behavioral",
    "harbour": "harbor", "rumour": "rumor", "vapour": "vapor", "odour": "odor", "savour": "savor",
    "valour": "valor", "vigour": "vigor", "parlour": "parlor", "tumour": "tumor", "armour": "armor",
    "centre": "center", "metre": "meter", "kilometre": "kilometer", "centimetre": "centimeter",
    "millimetre": "millimeter", "litre": "liter", "theatre": "theater", "fibre": "fiber",
    "sombre": "somber", "calibre": "caliber", "sabre": "saber", "lustre": "luster", "meagre": "meager",
    "spectre": "specter", "dialogue": "dialog", "catalogue": "catalog", "analogue": "analog",
    "monologue": "monolog", "prologue": "prolog", "epilogue": "epilog",
    "defence": "defense", "offence": "offense", "pretence": "pretense", "licence": "license",
    "practise": "practice", "programme": "program", "cheque": "check", "tyre": "tire",
    "mum": "mom", "mummy": "mommy", "plough": "plow", "doughnut": "donut", "jewellery": "jewelry",
    "pyjamas": "pajamas", "aeroplane": "airplane", "aluminium": "aluminum", "draught": "draft",
    "gaol": "jail", "kerb": "curb", "mould": "mold", "moult": "molt", "sceptic": "skeptic",
    "sceptical": "skeptical", "sulphur": "sulfur", "woollen": "woolen", "ageing": "aging",
    "judgement": "judgment", "acknowledgement": "acknowledgment", "axe": "ax", "cosy": "cozy",
    "foetus": "fetus", "manoeuvre": "maneuver", "paediatric": "pediatric",
    "gramme": "gram", "kilogramme": "kilogram", "tonne": "ton",
    "traveller": "traveler", "counsellor": "counselor", "marvellous": "marvelous",
    "enrol": "enroll", "enrolment": "enrollment", "fulfil": "fulfill", "fulfilment": "fulfillment",
    "skilful": "skillful", "wilful": "willful", "instil": "instill", "distil": "distill",
    "towards": "toward", "afterwards": "afterward", "backwards": "backward", "forwards": "forward",
    "upwards": "upward", "downwards": "downward", "inwards": "inward", "outwards": "outward",
    "amongst": "among", "whilst": "while",
    **dict.fromkeys("travelling travelled".split(), "travel"),
    **dict.fromkeys("cancelling cancelled".split(), "cancel"),
    **dict.fromkeys("modelling modelled".split(), "model"),
    **dict.fromkeys("labelling labelled".split(), "label"),
    **dict.fromkeys("signalling signalled".split(), "signal"),
    **dict.fromkeys("counselling counselled".split(), "counsel"),
}
PINYIN_PAREN = re.compile(r"\([^()]*[āáǎàēéěèīíǐìōóǒòūúǔùǖǘǚǜ][^()]*\)")
EXAMPLE_TAIL = re.compile(r"(?:,\s*|\s+)(?:e\.g\.|(?:as in|such as)\b).*$", re.I)
OBSOLETE_GLOSS = re.compile(
    r"^\s*\((?:old|archaic|dialect|courteous|classical)\)"
    r"|\((?:euph\.?|euphemism)\)"
    r"|\bKangxi radical\b|\bradical in Chinese characters\b"
    r"|^\s*\((?:pattern:|grammatical equivalent of)\b",
    re.I,
)
THOUSANDS = re.compile(r"(?<=\d),(?=\d{3}(?:,\d{3})*\b)")
COMMA = re.compile(r"(?<!\d),|,(?!\d{3}(?:,\d{3})*\b)")


def _top_level_groups(text: str) -> list[tuple[int, int]]:
    """Spans of the outermost (...) groups, parentheses included."""
    spans, depth, start = [], 0, 0
    for i, ch in enumerate(text):
        if ch == "(":
            if depth == 0:
                start = i
            depth += 1
        elif ch == ")" and depth:
            depth -= 1
            if depth == 0:
                spans.append((start, i + 1))
    return spans


def _letters(text: str) -> int:
    return sum(ch.isalpha() for ch in text)


# "classifier for books" (the dictionary), "for counting books" (content/plain_meanings.toml)
CLASSIFIER = re.compile(r"(?:classifier\b|measure words?\b|(?=(?:for\s+)?counting\b))\s*(for\b(?:\s+counting\b)?|counting\b)?\s*(.*)",
                        re.I | re.S)


def _plural(item: str) -> bool:
    """Whether an item of a measure word's gloss names things counted ("coins", "train wagons"),
    not an English word for the measure word ("glass", "bout"): its last word is a plural."""
    ws = re.sub(r"\([^)]*\)|\betc\b\.?", " ", item).split()
    last = ws[-1].lower() if ws else ""
    return last.endswith("s") and not last.endswith(("ss", "us", "is"))


def _classifier_parts(text: str) -> tuple[list[str], list[str]] | None:
    """What a measure word counts and the English words for it, from a gloss on a measure word, or
    None for any other gloss. A list after "classifier for" names things counted ("pieces of cloth,
    cake, soap etc" for 块). After a colon CC-CEDICT gives either English words for the measure word
    ("classifier for certain containers of liquids: glass, cup" for 杯; "classifier: handful, bundle,
    bunch" for 把) or more things counted ("classifier for small objects: coins, badges" for 枚),
    which are told apart by being plurals (`_plural`)."""
    m = CLASSIFIER.fullmatch(text.strip())
    if not m:
        return None
    before, colon, after = m.group(2).partition(":")
    items = [i.split(":")[-1].strip() for i in after.split(",")] if colon else []  # 轮: "disk, or recurring events: round"
    counted = [c.strip() for c in before.split(",") if c.strip()] if m.group(1) else []
    counted += [i for i in items if i and _plural(i)]
    english = [i for i in items if i and not _plural(i)]
    return (counted, english) if counted or english else None


def _classifier_senses(text: str) -> list[str] | None:
    """The senses of a gloss on a measure word (`_classifier_parts`), or None for any other gloss.
    Each thing counted is prefixed with "classifier for ..." (marked MW by `words`) so "cake" alone
    is not accepted for 块 while "for counting cake" is. Plain English equivalents stay as-is."""
    parts = _classifier_parts(text)
    if parts is None:
        return None
    counted, english = parts
    return [f"classifier for {c}" for c in counted] + english


def _classifier_shown(text: str) -> str | None:
    """Format a measure-word gloss for display, or return None for any other gloss: uses English
    equivalents after a colon ("glass, cup" for 杯), or replaces "classifier for" with
    "for counting" to avoid grammar jargon ("for counting pieces of cloth, cake, soap etc")."""
    text = re.sub(r"^\s*\([^)]*\)\s*", "", text)  # "(coll.) classifier for money and currency units"
    parts = _classifier_parts(text)
    if parts is None:
        return None
    counted, english = parts
    m = CLASSIFIER.fullmatch(text.strip())
    if english and not any(_plural(i) for i in m.group(2).partition(":")[2].split(",")):
        return ", ".join(english)
    return f"for counting {m.group(2).strip()}" if m.group(1) else ", ".join(english)


def _part_senses(part: str, affixes: bool = True) -> list[str]:
    part = PINYIN_PAREN.sub(" ", part)
    part = CJK.sub(" ", part).strip()
    # Skip cross-reference notes naming a classifier or antonym (e.g. "opposite: new 新" on 旧).
    if not part or part.startswith(("CL:", "opposite:")):
        return []
    # Keep affixes ("-ing" for 在, "-est" for 最), except in bound-form glosses ("(bound form) ... -ful; -ed").
    if not affixes and (part.startswith("-") or part.endswith("-")):
        return []
    groups = _top_level_groups(part)
    outside, unwrapped, notes, pos = [], [], [], 0
    for a, b in groups:
        outside.append(part[pos:a])
        unwrapped.append(part[pos:a])
        inner = part[a + 1 : b - 1]
        notes.append(inner)
        if _letters(part[:a]) and _letters(part[b:]):  # a group inside the text is part of it: "to be (located) at"
            unwrapped.append(inner)
        pos = b
    outside.append(part[pos:])
    unwrapped.append(part[pos:])
    plain = EXAMPLE_TAIL.sub("", " ".join("".join(outside).split())).strip(" ,;:")
    classifier = _classifier_senses(plain)
    if classifier is not None:
        return classifier
    if groups and _letters(plain) < 3:  # the meaning is in the brackets: "(completed action marker)",
        # and a short word outside them too: "my (sister, uncle etc)", "as (in the capacity of)", "IQ (...)"
        inside = " ".join(" ".join(notes).replace("(", " ").replace(")", " ").split())
        inside = EXAMPLE_TAIL.sub("", inside).strip(" ,;:")
        out = [inside] if inside else []
        if _letters(plain) or plain in ("?", "？"):
            out.append(plain)
        return out
    full = EXAMPLE_TAIL.sub("", " ".join("".join(unwrapped).replace("(", " ").replace(")", " ").split())).strip(" ,;:")
    senses = [s.strip() for s in COMMA.split(plain)]
    if full != plain:
        senses += [s.strip() for s in COMMA.split(full)]
    return [s for s in senses if s]


@lru_cache(maxsize=4096)
def _senses(meanings: tuple[str, ...]) -> tuple[tuple[str, ...], ...]:
    out = []
    for m in meanings:
        bound = m.lstrip().lower().startswith("(bound form)")
        for part in m.split(";"):
            for sense in _part_senses(part, affixes=not bound):
                ws = words(sense)
                if ws and ws not in out:
                    out.append(ws)
    return tuple(out)


def senses(meanings: list[str]) -> list[str]:
    return [" ".join(ws) for ws in _senses(tuple(meanings))]


def split_meaning(text: str) -> list[str]:
    """A meaning's pieces between its semicolons, a semicolon in brackets left in its piece: "to
    like; to be fond of" gives "to like" and "to be fond of" (a label shortened on the pad,
    LessonWindow._pad_label)."""
    inside = _top_level_groups(text)
    cuts = [i for i, ch in enumerate(text) if ch == ";" and not any(a < i < b for a, b in inside)]
    pieces = [text[a + 1:b] for a, b in zip([-1, *cuts], [*cuts, len(text)])]
    return [p.strip() for p in pieces if p.strip()]


def words(text: str) -> tuple[str, ...]:
    stripped = text.strip()
    if stripped in ("?", "？"):
        return ("?",)
    text = THOUSANDS.sub("", stripped.lower().replace("’", "'"))
    text = STRAY_SEMI.sub("'", text)
    for pattern, full in WORD_CONTRACTIONS:
        text = pattern.sub(full, text)
    ws = [w.strip("'") for w in re.findall(r"[0-9]+%|[a-z0-9']+", text)]
    ws = [w for w in ws if w]
    for i in range(len(ws)):
        lead = next((lead for lead in MW_LEADS if tuple(ws[i:i + len(lead)]) == lead), None)
        if lead and i + len(lead) < len(ws):
            ws = [*ws[:i], MW, *ws[i + len(lead):]]
            break
    if len(ws) > 1 and ws[0] in ("to", "a", "an", "the"):
        ws = ws[1:]
    return tuple(ws)


_SIB_OR_O = ("s", "sh", "ch", "x", "z", "o")
_VOWELS = frozenset("aeiouy")


@lru_cache(maxsize=20000)
def forms(w: str) -> frozenset[str]:
    """The word and the base forms it may come from: eats, eating, eaten -> eat; studies -> study."""
    out = {w, IRREGULAR.get(w, w)}
    if w.endswith("'s") and len(w) >= 4:
        out.add(w[:-2])
    if w.endswith("ies") and len(w) >= 4:
        out.add(w[:-1])  # movies -> movie, cookies -> cookie, ties -> tie
        if len(w) >= 5:
            out.add(w[:-3] + "y")  # studies -> study, flies -> fly
    elif w.endswith("ied") and len(w) >= 4:
        out.add(w[:-1])  # tied -> tie, lied -> lie
        if len(w) >= 5:
            out.add(w[:-3] + "y")  # studied -> study, tried -> try
    elif w.endswith("ing") and len(w) >= 5:
        base = w[:-3]
        if any(c in _VOWELS for c in base):  # not thing -> th/the
            if len(base) >= 3:
                out.add(base)
            if not base.endswith("e"):
                out.add(base + "e")  # making -> make, using -> use
            if len(base) >= 3 and base[-1] == base[-2]:
                out.add(base[:-1])  # running -> run
    elif w.endswith("ed") and len(w) >= 4:
        base = w[:-2]
        if any(c in _VOWELS for c in base):
            if len(base) >= 3:
                out.add(base)
            if not base.endswith("e"):  # not seed -> see, need -> nee
                out.add(base + "e")  # used -> use, loved -> love
            if len(base) >= 3 and base[-1] == base[-2]:
                out.add(base[:-1])  # stopped -> stop
    elif w.endswith("es") and len(w) >= 4:
        out.add(w[:-1])  # cares -> care, notes -> note, times -> time, apples -> apple
        base = w[:-2]
        if len(base) >= 3 and base.endswith(_SIB_OR_O):
            out.add(base)  # boxes -> box, watches -> watch, dishes -> dish, buses -> bus
    elif w.endswith("s") and len(w) >= 4 and not w.endswith(("ss", "us", "is")) and w != "news":
        out.add(w[:-1])
    elif w.endswith("ly") and len(w) >= 6:  # not only -> on, early -> ear
        out.add(w[:-2])
    # UK/US spelling variants: normalise every derived stem so inflected forms match across dialects too.
    variants = set()
    for f in out:
        if f in UK_US:
            variants.add(UK_US[f])
        if len(f) >= 6 and f.endswith("ise"):
            variants.add(f[:-3] + "ize")
        elif len(f) >= 7 and f.endswith("lyse"):
            variants.add(f[:-4] + "lyze")
        elif len(f) >= 9 and f.endswith("isation"):
            variants.add(f[:-7] + "ization")
    out |= variants
    return frozenset(out)


def _distance(a: str, b: str) -> int:
    """Edit distance counting a swap of neighbouring letters as one edit."""
    prev2, prev = None, list(range(len(b) + 1))
    for i in range(1, len(a) + 1):
        cur = [i] + [0] * len(b)
        for j in range(1, len(b) + 1):
            cur[j] = min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (a[i - 1] != b[j - 1]))
            if prev2 is not None and i > 1 and j > 1 and a[i - 1] == b[j - 2] and a[i - 2] == b[j - 1]:
                cur[j] = min(cur[j], prev2[j - 2] + 1)
        prev2, prev = prev, cur
    return prev[-1]


def same_word(a: str, b: str) -> bool:
    """Same word, another form of it, or a typo: one edit in a long word, or two letters swapped."""
    if a == b or forms(a) & forms(b):
        return True
    if not (a.isalpha() and b.isalpha()):
        return False
    shorter = min(len(a), len(b))
    if shorter >= 5 and len(a) == len(b) and sorted(a) == sorted(b) and _distance(a, b) == 1:
        return True
    return shorter >= 7 and _distance(a, b) <= 1


def _content(ws: tuple[str, ...]) -> list[str]:
    meaningful = [w for w in ws if w not in STOP] or list(ws)
    return [w for w in meaningful if w not in GENERIC] or meaningful


# Numbers in words, for meanings such as 万 "ten thousand" and 亿 "100 million". "one" is left out:
# the dictionary uses it as a pronoun ("as one wishes"), so it stays an ordinary word.
SMALL_NUMBERS = {
    **{w: n for n, w in enumerate("zero one two three four five six seven eight nine ten eleven twelve thirteen "
                                  "fourteen fifteen sixteen seventeen eighteen nineteen".split()) if w != "one"},
    **{w: 10 * n for n, w in enumerate("twenty thirty forty fifty sixty seventy eighty ninety".split(), start=2)},
}
SCALES = {"hundred": 100, "thousand": 1000, "million": 10**6, "billion": 10**9}


def _is_number(w: str) -> bool:
    return w.isdigit() or w in SMALL_NUMBERS or w in SCALES


def _parse_numbers(ws: tuple[str, ...]) -> tuple[tuple[int, ...], frozenset[int]]:
    """The numbers that words give (in words or figures, sorted) and the token indices that formed
    them. Supports "one" inside compound numbers ("one hundred" -> 100, "twenty one" -> 21,
    "one thousand" -> 1000) without making bare "one" numeric, and does not concatenate adjacent
    Arabic numbers like ("50", "100")."""
    out: list[int] = []
    indices: set[int] = set()
    total = cur = 0
    inside = after_scale = False
    n = len(ws)
    for i, w in enumerate(ws):
        nxt = ws[i + 1] if i + 1 < n else ""
        if w.isdigit():
            if inside:
                out.append(total + cur)
                total = cur = 0
            cur, inside, after_scale = int(w), True, False
            indices.add(i)
        elif w == "one" and (nxt in SCALES or (inside and (after_scale or (cur % 10 == 0 and cur % 100 >= 20)))):
            cur, inside, after_scale = cur + 1, True, False
            indices.add(i)
        elif w in SMALL_NUMBERS:
            cur, inside, after_scale = cur + SMALL_NUMBERS[w], True, False
            indices.add(i)
        elif w in SCALES:
            if SCALES[w] == 100:
                cur = (cur or 1) * 100
            else:
                total, cur = total + (cur or 1) * SCALES[w], 0
            inside, after_scale = True, True
            indices.add(i)
        elif w == "and" and inside and after_scale and (nxt in SMALL_NUMBERS or nxt == "one"):
            indices.add(i)
        else:
            if inside:
                out.append(total + cur)
                total = cur = 0
                inside = after_scale = False
    if inside:
        out.append(total + cur)
    return tuple(sorted(out)), frozenset(indices)


def _numbers(ws: tuple[str, ...]) -> tuple[int, ...]:
    """The numbers that words give, in words or figures: (10000,) for "ten thousand", "10
    thousand" and "10,000"."""
    return _parse_numbers(ws)[0]


def _without_mw(ws: tuple[str, ...]) -> tuple[str, ...]:
    return tuple(w for w in ws if w != MW)


def _matches(sense: tuple[str, ...], typed: tuple[str, ...]) -> bool:
    # Measure-word glosses (MW "vehicles") require an answer naming a measure word ("for counting
    # vehicles", "for vehicles"), and non-measure-word glosses reject one (see _classifier_senses).
    is_mw = MW in sense
    if is_mw or MW in typed:
        if not is_mw or not (MW in typed or typed[:1] == ("for",)):
            return False
        sense, typed = _without_mw(sense), _without_mw(typed)
    # Require matching negation polarity: "have" must not match "to not have", and "not eat" must
    # not match "to eat".
    if any(w in NEGATIONS for w in sense) != any(w in NEGATIONS for w in typed):
        return False
    # Require exact numeric equality (in words or figures) so partial numbers like "ten" or
    # "thousand" cannot pass for "ten thousand", while "hundred million" matches "100 million".
    numbers, s_num = _parse_numbers(sense)
    typed_numbers, t_num = _parse_numbers(typed)
    if (numbers or typed_numbers) and numbers != typed_numbers:
        return False
    s_num_words = {sense[i] for i in s_num}
    t_num_words = {typed[i] for i in t_num}
    content = _content(sense)
    if is_mw:
        content = [w for w in content if w not in MW_GENERIC] or content
    typed_content = [w for w in typed if w not in STOP] or list(typed)
    hit = [c for c in content if (numbers and c in s_num_words) or any(same_word(c, t) for t in typed)]
    if numbers and all(c in s_num_words for c in hit) and not all(c in s_num_words for c in content):
        return False  # "ten" for "ten cents" (毛)
    extra = [t for t in typed_content if not (numbers and t in t_num_words) and not any(same_word(t, s) for s in sense)]
    # A multi-word sense whose only content word is a negation (e.g. "isn't it" -> "is not it")
    # must match another word of the sense too, so bare "not" does not pass it.
    if len(content) == 1 and content[0] in NEGATIONS and len(sense) > 1:
        if not any(same_word(s, t) for s in sense if s != content[0] for t in typed):
            return False
    if not extra and hit and 2 * len(hit) >= len(content):
        if len(hit) < len(content) and all(w in LIGHT for w in hit):
            return False
        return True
    if len(hit) == len(content) and len(extra) <= 1 and not any(t in NEGATIONS for t in extra):
        if len(content) == 1 and content[0] in ("not", "no") and extra:
            return False
        return True
    return False


def _partly(sense: tuple[str, ...], typed: tuple[str, ...]) -> bool:
    """Some of the sense's content words, and at most one word besides that isn't a negation. A
    number typed must be the sense's ("thousand" is not nearly 万, ten thousand), and counts only
    with a word besides ("500 grams" for "weight equal to 500 g", not "ten" for "ten cents"). What a
    measure word counts is nearly right without the measure word named ("cake" for 块)."""
    is_mw = MW in sense
    sense, typed = _without_mw(sense), _without_mw(typed)
    if not typed:
        return False
    numbers, t_num = _parse_numbers(typed)
    s_numbers, s_num = _parse_numbers(sense)
    if numbers and numbers != s_numbers:
        return False
    s_num_words = {sense[i] for i in s_num}
    said = [t for i, t in enumerate(typed) if i not in t_num]
    content = _content(sense)
    if is_mw:
        content = [w for w in content if w not in MW_GENERIC] or content
    if not (any(same_word(c, t) for c in content if c not in s_num_words for t in typed)
            or (numbers and any(t not in STOP for t in said))):
        return False
    typed_content = [w for w in said if w not in STOP] or list(typed)
    extra = [t for t in typed_content if not any(same_word(t, s) for s in sense)]
    return len(extra) <= 1 and not any(t in NEGATIONS for t in extra)


NEARLY = 0.5  # what a nearly right meaning counts for (grading.py)


def grade(meanings: list[str], typed: str, parts: list[list[str]] = ()) -> float:
    """1 for a right meaning, NEARLY for a nearly right one and 0 for any other; `parts` holds
    the answers taken for each of the word's characters."""
    if check(meanings, typed):
        return 1.0
    ws = words(typed)
    if ws and (any(_partly(sense, ws) for sense in _senses(tuple(meanings)))
               or any(check(part, typed) for part in parts)):
        return NEARLY
    return 0.0


def check(meanings: list[str], typed: str) -> bool:
    ws = words(typed)
    if not ws:
        return False
    return any(_matches(sense, ws) for sense in _senses(tuple(meanings)))


# ---------------------------------------------------------------- a sentence's English
# A sentence's test (LessonWindow.render_sentence) asks for its English. A translation can be put
# in many ways, so the check is loose, and the result offers Accept my answer besides: the answer is
# right when it has SENTENCE_RIGHT of the content words of the sentence's own English (word forms
# matched as for a meaning) and says no where that says no; nearly right from SENTENCE_NEARLY.
SENTENCE_RIGHT, SENTENCE_NEARLY = 2 / 3, 1 / 3
CONTRACTIONS = (("can't", "cannot"), ("won't", "will not"), ("shan't", "shall not"), ("let's", "let us"),
                ("n't", " not"), ("'m", " am"), ("'re", " are"), ("'ve", " have"), ("'ll", " will"), ("'d", " would"),
                ("'s", ""))  # 's is "is" or a possessive: neither is a content word
NUMBERS = dict(zip("0 1 2 3 4 5 6 7 8 9 10".split(), "zero one two three four five six seven eight nine ten".split()))


def sentence_words(text: str) -> list[str]:
    """A sentence's words in lower case, contractions written out (don't: do not) and the digits
    up to 10 as words."""
    text = THOUSANDS.sub("", text.lower().replace("’", "'"))
    for short, full in CONTRACTIONS:
        text = text.replace(short, full)
    return [NUMBERS.get(w, w) for w in re.findall(r"[0-9]+%|[a-z0-9]+", text)]


def _same_in_sentence(a: str, b: str) -> bool:
    return (a in NEGATIONS and b in NEGATIONS) or same_word(a, b)


def sentence_share(reference: str, typed: str) -> float:
    """The share of the content words of a sentence's English that a typed translation has too."""
    ref = sentence_words(reference)
    ref = [w for w in ref if w not in STOP] or ref
    got = sentence_words(typed)
    if not ref or not got:
        return 0.0
    return sum(any(_same_in_sentence(r, g) for g in got) for r in ref) / len(ref)


def sentence_grade(reference: str, typed: str) -> float:
    """1 for a right translation of a sentence, NEARLY for a nearly right one and 0 for any other
    (see SENTENCE_RIGHT)."""
    share = sentence_share(reference, typed)
    negated = [any(w in NEGATIONS for w in sentence_words(text)) for text in (reference, typed)]
    if share >= SENTENCE_RIGHT - 1e-9 and negated[0] == negated[1]:
        return 1.0
    return NEARLY if share >= SENTENCE_NEARLY - 1e-9 else 0.0


def shows(meanings: list[str], typed: str) -> bool:
    """Whether a typed translation of a sentence has one of a word's meanings in it: every content
    word of one of its senses, in any place. Skips stop-word-only and classifier senses, and
    checks numbers as parsed numbers."""
    got = sentence_words(typed)
    if not got:
        return False
    got_nums, _ = _parse_numbers(tuple(got))
    for sense in _senses(tuple(meanings)):
        if MW in sense:
            continue
        meaningful = [w for w in sense if w not in STOP and w not in GENERIC]
        if not meaningful:
            continue
        s_nums, s_num_idx = _parse_numbers(sense)
        if s_nums:
            rem = list(got_nums)
            ok = True
            for num in s_nums:
                if num in rem:
                    rem.remove(num)
                else:
                    ok = False
                    break
            if not ok:
                continue
        s_num_words = {sense[i] for i in s_num_idx}
        non_num = [w for w in meaningful if w not in s_num_words]
        if all(any(same_word(c, g) for g in got) for c in non_num):
            return True
    return False


PIECES = re.compile(r";|(?<!\d),|,(?!\d{3}(?:,\d{3})*\b)")


def grade_box(meanings: list[str], typed: str, uses: list[list[str]] = (), parts: list[list[str]] = ()) -> float:
    """The grade of what one meaning box holds (`uses`: the answers each of the word's uses takes;
    `meanings`: all the word's answers). One meaning is graded as it is (`grade`). Several,
    separated by semicolons or commas, are right if they name more uses than there are wrong
    meanings among them, so a list of guesses doesn't pass; with as many wrong as uses named,
    they are nearly right if one of them is at least that."""
    cleaned = STRAY_SEMI.sub("'", typed.replace("’", "'"))
    pieces = [p for p in PIECES.split(cleaned) if words(p)]
    if len(pieces) < 2:
        return grade(meanings, cleaned, parts)
    marks = [grade(meanings, p, parts) for p in pieces]
    named = sum(_own(uses, [p for p, m in zip(pieces, marks) if m >= 1])) - sum(m == 0 for m in marks)
    if named > 0:
        return 1.0
    return NEARLY if named == 0 and any(m > 0 for m in marks) else 0.0


def grade_boxes(meanings: list[str], typed: list[str], uses: list[list[str]] = (),
                parts: list[list[str]] = ()) -> tuple[list[float], set[int]]:
    """The marks of the meanings typed into a test's boxes, one box for each use of the word the
    test asks for (Store.uses_required), and which boxes repeat a use. Each box is graded as a box
    alone (`grade_box`: 1, NEARLY or 0; an empty box 0). Each right box must then name a use of
    its own (`_own`): a box whose meaning is right but belongs to a use another box named ("look"
    and "see" for 看) is marked 0 and listed in the set returned. The order of the boxes is free."""
    marks = [grade_box(meanings, t, uses, parts) for t in typed]
    right = [i for i, m in enumerate(marks) if m >= 1]
    again = {i for i, own in zip(right, _own(uses, [typed[i] for i in right])) if not own}
    return [0.0 if i in again else m for i, m in enumerate(marks)], again


def _own(uses: list[list[str]], right: list[str]) -> list[bool]:
    """Which of the right meanings name a use of their own, via maximum bipartite matching in box
    order so earlier boxes take priority and overlapping multi-fit boxes ({0, 1} + {1, 2}) are both
    matched when distinct uses exist. A box containing several comma/semicolon-separated pieces
    takes the union of the uses its pieces match, so listing synonyms of one use in Box 0 and
    another synonym of that use in Box 1 is caught as a duplicate. At most one box matching no
    listed use (a dictionary sense outside `uses`) counts."""
    if not uses:
        return [i == 0 for i in range(len(right))]
    fits: list[set[int]] = []
    piece_counts: list[int] = []
    for p in right:
        pieces = [q for q in PIECES.split(p) if words(q)] or [p]
        piece_counts.append(len(pieces))
        matched: set[int] = set()
        for q in pieces:
            ws = words(q)
            exact = {u for u, use in enumerate(uses) if ws in _senses(tuple(use))}
            matched |= exact or {u for u, use in enumerate(uses) if check(use, q)}
        fits.append(matched)
    own = [False] * len(right)
    match_use: dict[int, int] = {}

    def augment(box: int, seen: set[int]) -> bool:
        for u in sorted(fits[box]):
            if u in seen:
                continue
            seen.add(u)
            if u not in match_use or augment(match_use[u], seen):
                match_use[u] = box
                return True
        return False

    other_taken = False
    for i, f in enumerate(fits):
        if not f:
            if not other_taken:
                other_taken = True
                own[i] = True
            continue
        if (piece_counts[i] == 1 and len(f) > 1
                and any(own[j] and piece_counts[j] == 1
                        and check([right[j]], right[i]) and check([right[i]], right[j])
                        for j in range(i))):
            continue
        if augment(i, set()):
            own[i] = True
    return own


# ---------------------------------------------------------------- meanings as shown
JARGON = re.compile(
    r"\b(particle|marker|classifier|modal|aspect|suffix|prefix|pronoun|specifier|bound form|coverb|"
    r"used (?:after|before|at|in|to|with|for|as|between|instead)|indicat\w*|interjection|onomatopoeia|"
    r"auxiliary|sentence|clause|verb|noun|adjective|adverb|substantives?|nominal|grammatical|structural|"
    r"emphas\w*|emphatic|preposition|conjunction|measure word|complement|syntactic|discourse)(?:e?s)?\b",
    re.I,
)
NOTE = re.compile(
    r"^(after|before|following|followed|same as|in many|of sb|of sth|as in|e\.g|i\.e|also|usu|esp|coll|"
    r"colloquial|dialect|literary|polite|abbr|commonly|since|in this sense|third-person|respectful|joining|note:)\b",
    re.I,
)
AFFIX = re.compile(r"-?[a-z]+-|-[a-z]+", re.I)
TONE_MARKED = re.compile("[āáǎàēéěèīíǐìōóǒòūúǔùǖǘǚǜ]")
CROSS_REFERENCE = re.compile(r"^(erhua |old |archaic )?variant of\b|^see\b|^abbr\.? for\b|^opposite:", re.I)


def _is_note(text: str) -> bool:
    """A bracketed note about grammar, register or pronunciation rather than meaning."""
    return bool(JARGON.search(text) or NOTE.search(text.strip()) or CJK.search(text)
                or TONE_MARKED.search(text) or "pr." in text or "[" in text)


def _balance(text: str) -> str:
    """Drop closing brackets that close nothing, and close any left open."""
    out, depth = [], 0
    for ch in text:
        if ch == "(":
            depth += 1
        elif ch == ")":
            if not depth:
                continue
            depth -= 1
        out.append(ch)
    return "".join(out) + ")" * depth


def grading_glosses(glosses: list[str], exclude: list[str] = (), keep_all_if_empty: bool = True) -> list[str]:
    """Filter raw CC-CEDICT glosses for answer grading: drops obsolete/dialect/pattern glosses
    (when other glosses or curated meanings exist) and any piece matching `exclude`."""
    ex_low = [e.strip().lower() for e in exclude if e.strip()]
    ex_senses = _senses(tuple(exclude)) if exclude else ()

    def strip_excluded(g: str) -> str:
        if not ex_low:
            return g
        pieces = []
        for piece in split_meaning(g):
            low = piece.lower()
            if any(e in low for e in ex_low):
                continue
            if ex_senses and any(s in ex_senses for s in _senses((piece,))):
                continue
            pieces.append(piece)
        return "; ".join(pieces)

    cleaned = [c for g in glosses if (c := strip_excluded(g))]
    modern = [g for g in cleaned if not OBSOLETE_GLOSS.search(g)]
    if modern or not keep_all_if_empty:
        return modern
    return cleaned


def _strip_notes(part: str) -> str:
    out, pos = [], 0
    for a, b in _top_level_groups(part):
        out.append(part[pos:a])
        if not _is_note(part[a + 1 : b - 1]):
            out.append(part[a:b])
        pos = b
    out.append(part[pos:])
    text = re.sub(r"\{[^}]*\}", "…", "".join(out)).replace("~", "")
    text = PINYIN_PAREN.sub(" ", text)
    text = CJK.sub(" ", text)
    text = re.sub(r"\([^()]*\)", lambda g: g.group(0) if _letters(g.group(0)) else "", text)
    text = re.sub(r"\s+[a-zü]+[1-5](\s+[a-zü]+[1-5])*\]?", "", text)  # stray numbered pinyin
    text = EXAMPLE_TAIL.sub("", text)
    return " ".join(_balance(text).split()).strip(" ,:")


def plain(meanings: list[str]) -> list[str]:
    """Dictionary glosses without grammar jargon: notes like "(bound form)" and "(completed action
    marker)" go, and so do senses that only describe grammar ("plural marker for pronouns").
    Obsolete/dialect/pattern glosses are skipped when modern glosses are present."""
    modern = [m for m in meanings if not OBSOLETE_GLOSS.search(m)]
    source = modern or meanings
    out: list[str] = []
    for m in source:
        parts = [_strip_notes(p) for p in m.split(";")]
        measure = [s for s in map(_classifier_shown, parts) if s]  # "for counting vehicles": shown as it is
        parts = [p for p in parts if _classifier_shown(p) is None]
        # "you, second person pronoun": keep the pieces of a part that aren't grammar talk
        parts = [", ".join(q.strip() for q in p.split(",") if not JARGON.search(q)) if JARGON.search(p) else p
                 for p in parts]
        parts = [p for p in parts if p and _letters(p) and not JARGON.search(p)
                 and not CROSS_REFERENCE.search(p) and not re.search(r"\bpr\.", p)]
        if any(not AFFIX.fullmatch(p) for p in parts):
            parts = [p for p in parts if not AFFIX.fullmatch(p)]
        gloss = "; ".join([*parts, *measure])
        if gloss and gloss not in out:
            out.append(gloss)
    return out

