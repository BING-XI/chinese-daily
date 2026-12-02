"""
Checking a typed English meaning against a word's dictionary glosses (CC-CEDICT style).

A gloss list such as ["to be (followed by substantives only)", "correct; right; true"] is cut into
senses ("be", "correct", "right", "true"). An answer is right when its words all belong to one sense
and cover at least half of that sense's content words ("possessive" for "possessive particle"), or when
it contains a whole sense plus one extra word ("eat food" for "eat") that is not a negation. Word forms
are matched loosely: plurals, -ing and -ed forms, forms of "to be", two swapped letters in words of
five letters or more, and one-letter typos in words of seven letters or more.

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
    "opposed verb noun adjective adverb after before followed only sentence end math sports".split()
)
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


def _part_senses(part: str) -> list[str]:
    part = CJK.sub(" ", part).strip()
    if not part or part.startswith("CL:") or part.startswith("-") or part.endswith("-"):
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
    if groups and _letters(plain) < 3:  # the meaning is in the brackets: "(completed action marker)"
        return [" ".join(" ".join(notes).replace("(", " ").replace(")", " ").split())]
    full = " ".join(" ".join(unwrapped).replace("(", " ").replace(")", " ").split())
    senses = [s.strip() for s in plain.split(",")]
    if full != plain:
        senses += [s.strip() for s in full.split(",")]
    return [s for s in senses if s]


@lru_cache(maxsize=4096)
def _senses(meanings: tuple[str, ...]) -> tuple[tuple[str, ...], ...]:
    out = []
    for m in meanings:
        for part in m.split(";"):
            for sense in _part_senses(part):
                ws = words(sense)
                if ws and ws not in out:
                    out.append(ws)
    return tuple(out)


def senses(meanings: list[str]) -> list[str]:
    return [" ".join(ws) for ws in _senses(tuple(meanings))]


def words(text: str) -> tuple[str, ...]:
    text = text.lower().replace("’", "'")
    ws = [w.strip("'") for w in re.findall(r"[a-z0-9']+", text)]
    ws = [w for w in ws if w]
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


def _matches(sense: tuple[str, ...], typed: tuple[str, ...]) -> bool:
    content = _content(sense)
    typed_content = [w for w in typed if w not in STOP] or list(typed)
    covered = sum(1 for c in content if any(same_word(c, t) for t in typed))
    extra = [t for t in typed_content if not any(same_word(t, s) for s in sense)]
    if not extra and covered and 2 * covered >= len(content):
        return True
    return covered == len(content) and len(extra) <= 1 and not any(t in NEGATIONS for t in extra)


def _partly(sense: tuple[str, ...], typed: tuple[str, ...]) -> bool:
    """Some of the sense's content words, and at most one word besides that isn't a negation."""
    if not any(same_word(c, t) for c in _content(sense) for t in typed):
        return False
    typed_content = [w for w in typed if w not in STOP] or list(typed)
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
CROSS_REFERENCE = re.compile(r"^(erhua |old |archaic )?variant of\b|^see\b|^abbr\.? for\b", re.I)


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
        # "you, second person pronoun": keep the pieces of a part that aren't grammar talk
        parts = [", ".join(q.strip() for q in p.split(",") if not JARGON.search(q)) if JARGON.search(p) else p
                 for p in parts]
        parts = [p for p in parts if p and _letters(p) and not JARGON.search(p)
                 and not CROSS_REFERENCE.search(p) and not re.search(r"\bpr\.", p)]
        if any(not AFFIX.fullmatch(p) for p in parts):
            parts = [p for p in parts if not AFFIX.fullmatch(p)]
        gloss = "; ".join(parts)
        if gloss and gloss not in out:
            out.append(gloss)
    return out

