"""
Checking a typed English meaning against a word's dictionary glosses (CC-CEDICT style).

A gloss list such as ["to be (followed by substantives only)", "correct; right; true"] is cut into
senses ("be", "correct", "right", "true"). An answer is right when its words all belong to one sense
and cover at least half of that sense's content words ("possessive" for "possessive particle"), or when
it contains a whole sense plus one extra word ("eat food" for "eat") that is not a negation. Word forms
are matched loosely: plurals, -ing and -ed forms, forms of "to be", two swapped letters in words of
five letters or more, and one-letter typos in words of seven letters or more. A measure word's gloss
on what it counts ("classifier for vehicles") takes only an answer that names a measure word
("for counting vehicles", "measure word for vehicles", "for vehicles"; `_classifier_senses`).

An answer that is not right is nearly right (`grade`) when it has some of the content words of one
sense and at most one word besides, not a negation ("remain" or "still exist" for "there still
remain(s)"), or when it is a right meaning of one of the word's characters ("to exist" for 有的, from
有; the caller leaves out particles, suffixes and measure words).
"""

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
MW = "mw"
MW_LEADS = (("classifier", "for"), ("measure", "word", "for"), ("measure", "words", "for"), ("counter", "for"),
            ("mw", "for"), ("for", "counting"))
NEGATIONS = frozenset("not no never don't dont doesn't isn't cannot can't without non".split())
IRREGULAR = {
    **dict.fromkeys("is are am was were been being".split(), "be"),
    **dict.fromkeys("has had".split(), "have"),
    **dict.fromkeys("does did done".split(), "do"),
    **dict.fromkeys("goes went gone".split(), "go"),
}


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
CLASSIFIER = re.compile(r"(?:classifier\b|measure words?\b|(?=for counting\b))\s*(for\b(?:\s+counting\b)?)?\s*(.*)",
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
    Each thing counted is a sense with the measure word named, "classifier for cake", which `words`
    makes MW and "cake", so that "cake" alone is not a meaning of 块 but "for counting cake" is
    (since 2026-12-05: until then each thing listed was a sense of its own, and "cake", "soap", "clothes"
    for 件 and "teeth" for 颗 were right). An English word for the measure word is a sense as it is."""
    parts = _classifier_parts(text)
    if parts is None:
        return None
    counted, english = parts
    return [f"classifier for {c}" for c in counted] + english


def _classifier_shown(text: str) -> str | None:
    """A gloss on a measure word as its page shows it, or None for any other gloss: the English words
    for it after a colon ("glass, cup" for 杯), or else the gloss with "for counting" in place of
    "classifier for", since a page shows no grammar terms ("for counting pieces of cloth, cake, soap
    etc" for 块). Until 2026-12-05 the things counted were shown without the rest, as meanings of their
    own ("cake, soap etc")."""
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
    part = CJK.sub(" ", part).strip()
    # a note naming a classifier or the opposite: until 2026-12-05 "opposite: new 新" made "new" a
    # right meaning of 旧 (old), on the page that tests 新 and 旧 together
    if not part or part.startswith(("CL:", "opposite:")):
        return []
    # an affix is a meaning ("-ing" for 在, "-est" for 最), except in a gloss of the character as a
    # bound form ("(bound form) having; with; -ful; -ed" for 有, which "ful" does not translate).
    # Until 2026-12-04 every part starting or ending with a hyphen was dropped, so the "-ing" the
    # meanings list shows for 在 was never taken.
    if not affixes and (part.startswith("-") or part.endswith("-")):
        return []
    groups = _top_level_groups(part)
    outside, unwrapped, notes, pos = [], [], [], 0
    for a, b in groups:
        outside.append(part[pos:a])
        unwrapped.append(part[pos:a])
        inner = part[a + 1 : b - 1]
        notes.append(inner)
        if part[:a].strip() and part[b:].strip():  # a group inside the text is part of it: "to be (located) at"
            unwrapped.append(inner)
        pos = b
    outside.append(part[pos:])
    unwrapped.append(part[pos:])
    plain = " ".join("".join(outside).split())
    classifier = _classifier_senses(plain)
    if classifier is not None:
        return classifier
    if groups and _letters(plain) < 3:  # the meaning is in the brackets: "(completed action marker)",
        # and a short word outside them too: "my (sister, uncle etc)", "as (in the capacity of)", "IQ (...)"
        inside = " ".join(" ".join(notes).replace("(", " ").replace(")", " ").split())
        return [inside] + ([plain] if _letters(plain) else [])
    full = " ".join(" ".join(unwrapped).replace("(", " ").replace(")", " ").split())
    senses = [s.strip() for s in plain.split(",")]
    if full != plain:
        senses += [s.strip() for s in full.split(",")]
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
    text = text.lower().replace("’", "'")
    ws = [w.strip("'") for w in re.findall(r"[a-z0-9']+", text)]
    ws = [w for w in ws if w]
    for i in range(len(ws)):
        lead = next((lead for lead in MW_LEADS if tuple(ws[i:i + len(lead)]) == lead), None)
        if lead and i + len(lead) < len(ws):
            ws = [*ws[:i], MW, *ws[i + len(lead):]]
            break
    if len(ws) > 1 and ws[0] in ("to", "a", "an", "the"):
        ws = ws[1:]
    return tuple(ws)


@lru_cache(maxsize=20000)
def forms(w: str) -> frozenset[str]:
    """The word and the base forms it may come from: eats, eating, eaten -> eat; studies -> study."""
    out = {w, IRREGULAR.get(w, w)}
    if w.endswith("'s"):
        out.add(w[:-2])
    for suffix, repl in (("ies", "y"), ("ied", "y"), ("ing", ""), ("ed", ""), ("es", ""), ("s", ""), ("ly", "")):
        if w.endswith(suffix) and len(w) - len(suffix) >= 2 and not (suffix == "s" and w.endswith("ss")):
            base = w[: len(w) - len(suffix)] + repl
            out.add(base)
            if suffix in ("ing", "ed"):
                out.add(base + "e")  # making -> make
                if len(base) >= 3 and base[-1] == base[-2]:
                    out.add(base[:-1])  # running -> run
            if suffix == "es":
                out.add(w[:-1])  # times -> time, apples -> apple (until 2026-12-04 only tim and appl)
            break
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


def _numbers(ws: tuple[str, ...]) -> tuple[int, ...]:
    """The numbers that words give, in words or figures: (10000,) for "ten thousand", "10
    thousand" and "10,000" (which `words` splits into "10" and "000")."""
    out, total, cur, inside, figures = [], 0, 0, False, False
    for w in (*ws, ""):
        if w.isdigit():
            cur = cur * 1000 + int(w) if figures and len(w) == 3 else cur + int(w)
            inside, figures = True, True
            continue
        figures = False
        if w in SMALL_NUMBERS:
            cur, inside = cur + SMALL_NUMBERS[w], True
        elif w in SCALES:
            if SCALES[w] == 100:
                cur = (cur or 1) * 100
            else:
                total, cur = total + (cur or 1) * SCALES[w], 0
            inside = True
        elif inside:
            out.append(total + cur)
            total, cur, inside = 0, 0, False
    return tuple(sorted(out))


def _without_mw(ws: tuple[str, ...]) -> tuple[str, ...]:
    return tuple(w for w in ws if w != MW)


def _matches(sense: tuple[str, ...], typed: tuple[str, ...]) -> bool:
    # A measure word's gloss on what it counts (MW "vehicles") takes an answer naming a measure word
    # ("for counting vehicles", "for vehicles"), and only such a gloss takes one (since 2026-12-05;
    # see _classifier_senses): "vehicles" alone is nearly right for 辆, "measure word for books" wrong for 书.
    if MW in sense or MW in typed:
        if MW not in sense or not (MW in typed or typed[:1] == ("for",)):
            return False
        sense, typed = _without_mw(sense), _without_mw(typed)
    # Numbers (since 2026-12-05): the numbers typed must be the sense's, in words or figures, and a
    # number alone is never half of a sense with other words. Until then "ten" and "thousand" were
    # each half of 万 (ten thousand), and so right, and "hundred million" was not 亿 (100 million).
    numbers = _numbers(sense)
    if (numbers or _numbers(typed)) and numbers != _numbers(typed):
        return False
    content = _content(sense)
    typed_content = [w for w in typed if w not in STOP] or list(typed)
    hit = [c for c in content if (numbers and _is_number(c)) or any(same_word(c, t) for t in typed)]
    if numbers and all(_is_number(c) for c in hit) and not all(_is_number(c) for c in content):
        return False  # "ten" for "ten cents" (毛)
    extra = [t for t in typed_content if not (numbers and _is_number(t)) and not any(same_word(t, s) for s in sense)]
    if not extra and hit and 2 * len(hit) >= len(content):
        return True
    return len(hit) == len(content) and len(extra) <= 1 and not any(t in NEGATIONS for t in extra)


def _partly(sense: tuple[str, ...], typed: tuple[str, ...]) -> bool:
    """Some of the sense's content words, and at most one word besides that isn't a negation. A
    number typed must be the sense's ("thousand" is not nearly 万, ten thousand), and counts only
    with a word besides ("500 grams" for "weight equal to 500 g", not "ten" for "ten cents"). What a
    measure word counts is nearly right without the measure word named ("cake" for 块)."""
    sense, typed = _without_mw(sense), _without_mw(typed)
    if not typed:
        return False
    numbers = _numbers(typed)
    if numbers and numbers != _numbers(sense):
        return False
    said = [t for t in typed if not _is_number(t)]
    if not (any(same_word(c, t) for c in _content(sense) if not _is_number(c) for t in typed)
            or (numbers and any(t not in STOP for t in said))):
        return False
    typed_content = [w for w in said if w not in STOP] or list(typed)
    extra = [t for t in typed_content if not _is_number(t) and not any(same_word(t, s) for s in sense)]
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
    text = text.lower().replace("’", "'")
    for short, full in CONTRACTIONS:
        text = text.replace(short, full)
    return [NUMBERS.get(w, w) for w in re.findall(r"[a-z0-9]+", text)]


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
    word of one of its senses, in any place."""
    got = sentence_words(typed)
    return any(all(any(same_word(c, g) for g in got) for c in _content(sense))
               for sense in _senses(tuple(meanings)))


PIECES = re.compile(r"[;,]")


def grade_box(meanings: list[str], typed: str, uses: list[list[str]] = (), parts: list[list[str]] = ()) -> float:
    """The grade of what one meaning box holds (`uses`: the answers each of the word's uses takes;
    `meanings`: all the word's answers). One meaning is graded as it is (`grade`). Several,
    separated by semicolons or commas, are right if they name more uses than there are wrong
    meanings among them, so a list of guesses doesn't pass; with as many wrong as uses named,
    they are nearly right if one of them is at least that."""
    pieces = [p for p in PIECES.split(typed) if words(p)]
    if len(pieces) < 2:
        return grade(meanings, typed, parts)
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
    """Which of the right meanings name a use of their own: the first to match each use alone,
    then the first of those matching several uses ("haven't" for 没有: haven't got, haven't done)
    if it matches a use not named yet, and the first matching no use (a dictionary sense left out
    of them). Meanings matching several uses count once at most, since two of them may be synonyms
    ("have not; haven't"). A meaning that a use lists word for word belongs to that use alone,
    since the loose matching of word forms takes "really" for "real" (真的: really; true)."""
    if not uses:
        return [i == 0 for i in range(len(right))]
    fits = []
    for p in right:
        ws = words(p)
        exact = {u for u, use in enumerate(uses) if ws in _senses(tuple(use))}
        fits.append(exact or {u for u, use in enumerate(uses) if check(use, p)})
    own, named = [False] * len(right), set()
    for i, f in enumerate(fits):
        if len(f) == 1 and not f <= named:
            named |= f
            own[i] = True
    for first in (next((i for i, f in enumerate(fits) if len(f) > 1 and f - named), None),
                  next((i for i, f in enumerate(fits) if not f), None)):
        if first is not None:
            own[first] = True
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
    r"colloquial|dialect|literary|polite|abbr|commonly|since|in this sense|third-person|respectful|joining)\b",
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


def _strip_notes(part: str) -> str:
    out, pos = [], 0
    for a, b in _top_level_groups(part):
        out.append(part[pos:a])
        if not _is_note(part[a + 1 : b - 1]):
            out.append(part[a:b])
        pos = b
    out.append(part[pos:])
    text = re.sub(r"\{[^}]*\}", "…", "".join(out)).replace("~", "")
    text = CJK.sub(" ", text)
    text = re.sub(r"\([^()]*\)", lambda g: g.group(0) if _letters(g.group(0)) else "", text)
    text = re.sub(r"\s+[a-zü]+[1-5](\s+[a-zü]+[1-5])*\]?", "", text)  # stray numbered pinyin
    return " ".join(_balance(text).split()).strip(" ,:")


def plain(meanings: list[str]) -> list[str]:
    """Dictionary glosses without grammar jargon: notes like "(bound form)" and "(completed action
    marker)" go, and so do senses that only describe grammar ("plural marker for pronouns").
    Glosses left empty are dropped."""
    out: list[str] = []
    for m in meanings:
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

