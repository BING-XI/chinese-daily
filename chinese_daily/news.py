"""Chinese news fetching, sentence extraction, CC-CEDICT lookup, and inline word glossing.

Fetches mainland Chinese AI and tech RSS feeds (or pasted Chinese text), extracts clean
translatable sentences, segments them against the learner's known vocabulary, and attaches
concise English glosses to unlearned words (from modern AI terms, course words, CC-CEDICT,
and optional in-context enrichment via the local llama.cpp server)."""

from __future__ import annotations

import gzip
import html
import json
import logging
import re
import sqlite3
import urllib.request
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from pathlib import Path

from . import pinyin as py
from .paths import CONTENT_DB, CONTENT_DIR, SOURCES

log = logging.getLogger("chinese-daily")

AUTO_FETCH = True  # disabled in tests so no test fetches remote feeds
CEDICT_FILE = SOURCES / "cedict" / "cedict.txt.gz"

DEFAULT_FEEDS: list[tuple[str, str]] = [
    ("量子位 (QbitAI · AI)", "https://www.qbitai.com/feed"),
    ("36氪 (36Kr · AI & Tech)", "https://www.36kr.com/feed"),
    ("IT之家 (ITHome · Tech)", "https://www.ithome.com/rss/"),
    ("少数派 (SSPai · Tech)", "https://sspai.com/feed"),
]
DEFAULT_FEED_URLS: list[str] = [url for _label, url in DEFAULT_FEEDS[:3]]

# Modern AI and tech terms that older CC-CEDICT snapshots miss or gloss awkwardly.
AI_GLOSSES: dict[str, tuple[str, str]] = {
    "人工智能": ("réngōng zhìnéng", "artificial intelligence"),
    "大模型": ("dàmóxíng", "large model"),
    "大语言模型": ("dà yǔyán móxíng", "LLM"),
    "语言模型": ("yǔyán móxíng", "language model"),
    "模型": ("móxíng", "model"),
    "开源": ("kāiyuán", "open-source"),
    "闭源": ("bìyuán", "closed-source"),
    "智能体": ("zhìnéngtǐ", "AI agent"),
    "具身智能": ("jùshēn zhìnéng", "embodied AI"),
    "算力": ("suànlì", "compute power"),
    "推理": ("tuīlǐ", "inference"),
    "训练": ("xùnliàn", "training"),
    "预训练": ("yùxùnliàn", "pre-training"),
    "微调": ("wēitiáo", "fine-tune"),
    "强化学习": ("qiánghuà xuéxí", "reinforcement learning"),
    "深度学习": ("shēndù xuéxí", "deep learning"),
    "机器学习": ("jīqì xuéxí", "machine learning"),
    "神经网络": ("shénjīng wǎngluò", "neural network"),
    "多模态": ("duōmótài", "multimodal"),
    "上下文": ("shàngxiàwén", "context"),
    "提示词": ("tíshìcí", "prompt"),
    "幻觉": ("huànjué", "hallucination"),
    "基准": ("jīzhǔn", "benchmark"),
    "评测": ("píngcè", "evaluation"),
    "芯片": ("xīnpiàn", "chip"),
    "半导体": ("bàndǎotǐ", "semiconductor"),
    "显存": ("xiǎncún", "VRAM"),
    "内存": ("nèicún", "RAM"),
    "处理器": ("chǔlǐqì", "processor"),
    "主频": ("zhǔpín", "clock speed"),
    "架构": ("jiàgòu", "architecture"),
    "沙箱": ("shāxiāng", "sandbox"),
    "部署": ("bùshǔ", "deploy"),
    "运行": ("yùnxíng", "run / operate"),
    "端侧": ("duāncè", "on-device"),
    "云端": ("yúnduān", "cloud"),
    "腾讯云": ("Téngxùnyún", "Tencent Cloud"),
    "阿里云": ("Ālǐyún", "Alibaba Cloud"),
    "字节跳动": ("Zìjié Tiàodòng", "ByteDance"),
    "华为": ("Huáwéi", "Huawei"),
    "腾讯": ("Téngxùn", "Tencent"),
    "阿里": ("Ālǐ", "Alibaba"),
    "百度": ("Bǎidù", "Baidu"),
    "小米": ("Xiǎomǐ", "Xiaomi"),
    "英伟达": ("Yīngwěidá", "NVIDIA"),
    "高通": ("Gāotōng", "Qualcomm"),
    "谷歌": ("Gǔgē", "Google"),
    "苹果": ("Píngguǒ", "Apple"),
    "微软": ("Wēiruǎn", "Microsoft"),
    "马斯克": ("Mǎsīkè", "Musk"),
    "机器人": ("jīqìrén", "robot"),
    "自动驾驶": ("zìdòng jiàshǐ", "self-driving"),
    "算法": ("suànfǎ", "algorithm"),
    "数据": ("shùjù", "data"),
    "数据集": ("shùjùjí", "dataset"),
    "参数": ("cānshù", "parameter"),
    "权重": ("quánzhòng", "weights"),
    "量化": ("liànghuà", "quantisation"),
    "蒸馏": ("zhēngliú", "distillation"),
    "接口": ("jiēkǒu", "API / interface"),
    "插件": ("chājiàn", "plugin"),
    "应用": ("yìngyòng", "app / application"),
    "硬件": ("yìngjiàn", "hardware"),
    "软件": ("ruǎnjiàn", "software"),
    "系统": ("xìtǒng", "system"),
    "发布": ("fābù", "release"),
    "曝光": ("bàoguāng", "leaked / revealed"),
    "推出": ("tuīchū", "launch"),
    "升级": ("shēngjí", "upgrade"),
    "优化": ("yōuhuà", "optimise"),
    "提速": ("tísù", "speed up"),
    "突破": ("tūpò", "breakthrough"),
    "研发": ("yánfā", "R&D"),
    "科技": ("kējì", "tech"),
    "产业": ("chǎnyè", "industry"),
    "博文": ("bówén", "blog post"),
    "手机": ("shǒujī", "phone"),
    "参考": ("cānkǎo", "reference"),
    "追踪": ("zhuīzōng", "track"),
    "踪迹": ("zōngjì", "trace"),
    "正在": ("zhèngzài", "currently / -ing"),
    "深度求索": ("Shēndù Qiúsuǒ", "DeepSeek"),
    "通义千问": ("Tōngyì Qiānwèn", "Qwen"),
    "豆包": ("Dòubāo", "Doubao"),
    "智谱": ("Zhìpǔ", "Zhipu AI"),
    "月之暗面": ("Yuèzhī Ànmiàn", "Moonshot AI"),
    "鸿蒙": ("Hóngméng", "HarmonyOS"),
    "昇腾": ("Shēngténg", "Ascend (AI chip)"),
    "寒武纪": ("Hánwǔjì", "Cambricon"),
    "商汤": ("Shāngtāng", "SenseTime"),
    "云服务": ("yún fúwù", "cloud service"),
    "生成式": ("shēngchéngshì", "generative"),
    "思维链": ("sīwéiliàn", "chain-of-thought"),
    "混合专家": ("hùnhé zhuānjiā", "MoE"),
    "长文本": ("cháng wénběn", "long-context"),
    "大幅": ("dàfú", "sharply / greatly"),
    "框架": ("kuàngjià", "framework"),
    "生态": ("shēngtài", "ecosystem"),
    "隐私": ("yǐnsī", "privacy"),
    "支持": ("zhīchí", "support"),
    "提升": ("tíshēng", "improve / boost"),
}

_HAN_RE = re.compile(r"[\u4e00-\u9fff]")
_TAG_RE = re.compile(r"<[^>]+>")
_SCRIPT_STYLE_RE = re.compile(r"<(script|style|noscript)\b[^>]*>.*?</\1>", re.I | re.S)
_BOILERPLATE_RE = re.compile(
    r"(?:IT之家\s*\d+\s*月\s*\d+\s*日消息[，,：:\s]*|"
    r"36氪获悉[，,：:\s]*|"
    r"36氪研究院\s*[|｜]\s*|"
    r"量子位\s*[|｜]\s*|"
    r"机器之心\s*[|｜]\s*|"
    r"广告声明[：:].*$|"
    r"本文来自微信公众号.*$|"
    r"点击查看原文.*$)",
    re.M,
)
_SENT_SPLIT_RE = re.compile(r"(?<=[。！？!?])(?=[”’」』》）\)\]]*\s*[^”’」』》）\)\]])")
_CEDICT_LINE_RE = re.compile(r"^\S+\s+(\S+)\s+\[([^\]]+)\]\s+/(.+)/\s*$")
_NUM_SYLL_RE = re.compile(r"^([a-zA-ZüÜvV:]+)([1-5])$")
_SKIP_GLOSS_RE = re.compile(
    r"^(?:old |archaic |Japanese |Taiwan )?(?:variant of|see |erhua variant of|CL:|surname |abbr\. for )",
    re.I,
)
_LEADING_TAG_RE = re.compile(r"^(?:\([^)]{1,45}\)\s*)+")
_TRAILING_PAREN_RE = re.compile(r"\s*\([^)]*\)\s*$")
_URL_RE = re.compile(r"https?://\S+|www\.\S+", re.I)


@dataclass(frozen=True)
class NewsToken:
    text: str
    known: bool
    pinyin: str = ""
    gloss: str = ""
    word_id: str | None = None


@dataclass(frozen=True)
class NewsSentence:
    id: int
    zh: str
    en: str = ""
    source: str = ""
    title: str = ""
    url: str = ""
    glosses: dict[str, str] = field(default_factory=dict)
    fetched_at: str = ""
    seen_day: str | None = None


def han_count(text: str) -> int:
    return len(_HAN_RE.findall(text))


def has_han(text: str) -> bool:
    return bool(_HAN_RE.search(text))


def _numbered_to_marked(raw: str) -> str:
    """Convert CC-CEDICT numbered pinyin ('ren2 gong1') to tone-marked pinyin ('rén gōng')."""
    out = []
    for part in raw.split():
        m = _NUM_SYLL_RE.match(part)
        if not m:
            out.append(part)
            continue
        base, tone = m.group(1).replace("u:", "ü").replace("v", "ü"), int(m.group(2))
        try:
            marked = py.mark(base.lower(), tone)
            if base[:1].isupper():
                marked = marked[:1].upper() + marked[1:]
            out.append(marked)
        except Exception:
            out.append(part)
    return " ".join(out)


def _clean_cedict_gloss(raw_senses: str) -> str:
    """Pick one short, readable English gloss from a CC-CEDICT '/'-delimited sense list."""
    senses = [s.strip() for s in raw_senses.split("/") if s.strip()]
    usable = [s for s in senses if not _SKIP_GLOSS_RE.match(s)]
    pool = usable or [s for s in senses if not s.startswith("CL:")]
    if not pool:
        return ""
    # Prefer senses that do not start with a domain/usage qualifier like "(of celestial bodies)".
    plain = [s for s in pool if not s.startswith("(")]
    ordered = plain + [s for s in pool if s.startswith("(")]
    for raw in ordered:
        s = _LEADING_TAG_RE.sub("", raw).strip()
        s = _TRAILING_PAREN_RE.sub("", s).strip()
        s = s.split(";")[0].strip()
        if s.lower().startswith("to ") and len(s) > 22:
            s = s[3:].strip()
        if s and len(s) <= 28:
            return s
    # Fallback: trim the first usable sense cleanly at a word boundary.
    s = _LEADING_TAG_RE.sub("", ordered[0]).strip()
    s = _TRAILING_PAREN_RE.sub("", s).strip().split(";")[0].strip()
    if len(s) > 28:
        s = s[:27].rsplit(" ", 1)[0].rstrip(",;:") + "…"
    return s


class Dictionary:
    """Offline simplified-Chinese lookup combining AI_GLOSSES, content.sqlite, and CC-CEDICT."""

    def __init__(self, cedict_path: Path = CEDICT_FILE, content_db: Path = CONTENT_DB):
        self._entries: dict[str, tuple[str, str]] = {}
        self._loaded = False
        self._cedict_path = cedict_path
        self._content_db = content_db

    def _ensure_loaded(self) -> None:
        if self._loaded:
            return
        self._loaded = True
        entries: dict[str, tuple[str, str]] = {}
        if self._cedict_path.exists():
            try:
                with gzip.open(self._cedict_path, "rt", encoding="utf-8", errors="replace") as f:
                    for line in f:
                        if not line or line.startswith("#"):
                            continue
                        m = _CEDICT_LINE_RE.match(line)
                        if not m:
                            continue
                        simp, pin_num, senses = m.group(1), m.group(2), m.group(3)
                        gloss = _clean_cedict_gloss(senses)
                        if not gloss:
                            continue
                        # Prefer lowercase-pinyin common senses over proper-noun / surname entries.
                        if simp not in entries or (entries[simp][0][:1].isupper() and not pin_num[:1].isupper()):
                            entries[simp] = (_numbered_to_marked(pin_num), gloss)
            except OSError as e:
                log.warning("could not read CC-CEDICT (%s)", e)
        if self._content_db.exists():
            plain_first: dict[str, str] = {}
            plain_file = CONTENT_DIR / "plain_meanings.toml"
            if plain_file.exists():
                try:
                    import tomllib

                    with open(plain_file, "rb") as f:
                        for entry in tomllib.load(f).get("meaning", ()):
                            wid, txt = entry.get("id"), entry.get("text")
                            if wid and txt and wid not in plain_first:
                                plain_first[wid] = str(txt)
                except (OSError, ValueError):
                    pass
            try:
                db = sqlite3.connect(self._content_db)
                try:
                    seen_hsk: set[str] = set()
                    for wid, hanzi, pin, meanings_json in db.execute(
                        "SELECT id, hanzi, pinyin, meanings FROM words WHERE source='hsk' ORDER BY level, ord, id"
                    ):
                        if hanzi in seen_hsk:
                            continue
                        raw_first = plain_first.get(wid)
                        if not raw_first:
                            try:
                                ms = json.loads(meanings_json)
                            except ValueError:
                                ms = []
                            raw_first = str(ms[0]) if ms else ""
                        if raw_first:
                            first = _LEADING_TAG_RE.sub("", raw_first.split(";")[0]).strip()
                            first = _TRAILING_PAREN_RE.sub("", first).strip()
                            if len(first) > 24:
                                first = first[:23].rsplit(" ", 1)[0].rstrip(",;:") + "…"
                            if first:
                                entries[hanzi] = (pin, first)
                                seen_hsk.add(hanzi)
                    for ch, pin, meaning in db.execute("SELECT ch, pinyin, definition FROM chars"):
                        if ch not in entries and meaning:
                            first = _LEADING_TAG_RE.sub("", str(meaning).split(";")[0]).strip()
                            first = _TRAILING_PAREN_RE.sub("", first).strip()
                            if len(first) > 24:
                                first = first[:23].rsplit(" ", 1)[0].rstrip(",;:") + "…"
                            if first:
                                entries[ch] = (pin or "", first)
                finally:
                    db.close()
            except sqlite3.Error as e:
                log.warning("could not read content.sqlite for news dictionary (%s)", e)
        entries.update(AI_GLOSSES)
        self._entries = entries

    def lookup(self, word: str) -> tuple[str, str]:
        """Return (marked_pinyin, concise_gloss) for a Chinese word, or ('', '') if unknown."""
        self._ensure_loaded()
        if word in self._entries:
            return self._entries[word]
        # Per-character fallback for unseen compounds.
        if len(word) > 1 and has_han(word):
            pins, glosses = [], []
            for ch in word:
                if has_han(ch) and ch in self._entries:
                    p, g = self._entries[ch]
                    if p:
                        pins.append(p)
                    if g:
                        glosses.append(g.split(",")[0].strip())
            if glosses:
                joined = "·".join(glosses[:3])
                if len(joined) > 28:
                    joined = joined[:27] + "…"
                return " ".join(pins), joined
        return "", ""


_DICT: Dictionary | None = None
_TOKENIZER = None
_TOKENIZER_EXTRA: set[str] = set()


def dictionary() -> Dictionary:
    global _DICT
    if _DICT is None:
        _DICT = Dictionary()
    return _DICT


def _segment(zh: str, extra_words: set[str] | None = None) -> list[str]:
    """Segment Chinese text with a dedicated jieba Tokenizer so news words do not pollute global jieba."""
    global _TOKENIZER
    import jieba

    if _TOKENIZER is None:
        jieba.setLogLevel(logging.WARNING)
        tok = jieba.Tokenizer()
        for term in AI_GLOSSES:
            tok.add_word(term, freq=100_000)
        _TOKENIZER = tok
    if extra_words:
        for w in extra_words:
            if len(w) >= 2 and w not in _TOKENIZER_EXTRA:
                _TOKENIZER.add_word(w, freq=10_000)
                _TOKENIZER_EXTRA.add(w)
    return [tok for tok in _TOKENIZER.cut(zh) if tok]


def _fallback_pinyin(word: str) -> str:
    try:
        from pypinyin import Style, lazy_pinyin

        return "".join(lazy_pinyin(word, style=Style.TONE))
    except Exception:
        return ""


def annotate(
    zh: str,
    learned_words: set[str],
    learned_chars: set[str],
    word_ids: dict[str, str] | None = None,
    lexicon: Dictionary | None = None,
    llm_glosses: dict[str, str] | None = None,
) -> list[NewsToken]:
    """Segment `zh` and attach inline glosses to every unlearned Chinese word."""
    lex = lexicon or dictionary()
    word_ids = word_ids or {}
    llm_glosses = llm_glosses or {}
    tokens: list[NewsToken] = []
    for raw in _segment(zh, learned_words):
        if not has_han(raw):
            tokens.append(NewsToken(raw, known=True))
            continue
        is_known = raw in learned_words or (len(raw) == 1 and raw in learned_chars)
        pin, dict_gloss = lex.lookup(raw)
        if not pin:
            pin = _fallback_pinyin(raw)
        gloss = llm_glosses.get(raw) or dict_gloss
        if gloss and len(gloss) > 30:
            gloss = gloss[:29].rsplit(" ", 1)[0].rstrip(",;:") + "…"
        tokens.append(NewsToken(raw, known=is_known, pinyin=pin, gloss=gloss, word_id=word_ids.get(raw)))
    return tokens


def sentence_known_stats(zh: str, learned_words: set[str], learned_chars: set[str]) -> tuple[int, int, float]:
    """Return (known_han_tokens, total_han_tokens, known_han_char_ratio) for ranking news sentences."""
    known_toks = total_toks = known_chars_n = total_chars_n = 0
    for tok in _segment(zh, learned_words):
        if not has_han(tok):
            continue
        n = han_count(tok)
        total_toks += 1
        total_chars_n += n
        if tok in learned_words or (len(tok) == 1 and tok in learned_chars):
            known_toks += 1
            known_chars_n += n
    ratio = known_chars_n / total_chars_n if total_chars_n else 0.0
    return known_toks, total_toks, ratio


def rank_sentences(
    items: list[NewsSentence],
    learned_words: set[str],
    learned_chars: set[str],
) -> list[NewsSentence]:
    """Order candidate news sentences so those with more known words and comfortable length come first."""
    scored = []
    for item in items:
        known_toks, total_toks, ratio = sentence_known_stats(item.zh, learned_words, learned_chars)
        n = han_count(item.zh)
        # Prefer sentences with at least 2 known tokens, higher known share, and 10-22 Hanzi length.
        has_enough = 1 if known_toks >= 2 else 0
        len_penalty = abs(n - 16) / 30.0
        score = has_enough * 2.0 + ratio * 2.0 + min(known_toks, 6) * 0.15 - len_penalty
        scored.append((score, item))
    scored.sort(key=lambda pair: pair[0], reverse=True)
    return [item for _score, item in scored]


# ---------------------------------------------------------------- HTML / RSS extraction
def clean_html(raw: str) -> str:
    """Strip HTML markup, scripts, URLs, and common Chinese tech-feed boilerplate."""
    text = _SCRIPT_STYLE_RE.sub(" ", raw or "")
    text = re.sub(r"</?(?:p|div|br|li|h[1-6]|blockquote)\b[^>]*>", "\n", text, flags=re.I)
    text = _TAG_RE.sub("", text)
    text = html.unescape(text)
    text = _URL_RE.sub("", text)
    text = _BOILERPLATE_RE.sub("", text)
    lines = [re.sub(r"[ \t\r\f\v]+", " ", ln).strip() for ln in text.splitlines()]
    return "\n".join(ln for ln in lines if ln)


def split_sentences(text: str, min_han: int = 6, max_han: int = 34) -> list[str]:
    """Extract clean, readable Chinese sentences of length `min_han..max_han` Hanzi."""
    cleaned = clean_html(text)
    out: list[str] = []
    seen: set[str] = set()
    for para in cleaned.splitlines():
        parts = _SENT_SPLIT_RE.split(para)
        for part in parts:
            candidates = [part.strip()]
            # Split overly long sentences on semicolons so clauses stay translatable.
            if han_count(part) > max_han and "；" in part:
                candidates = [c.strip() for c in part.split("；") if c.strip()]
            for sent in candidates:
                sent = sent.strip(" \t\r\n·|｜-—•…")
                if not sent:
                    continue
                nh = han_count(sent)
                if nh < min_han or nh > max_han:
                    continue
                # Skip strings that are mostly ASCII/code or captions.
                non_space = len(re.sub(r"\s+", "", sent))
                if non_space and nh / non_space < 0.45:
                    continue
                if sent in seen:
                    continue
                seen.add(sent)
                out.append(sent)
    return out


def _source_label(url: str, channel_title: str = "") -> str:
    for label, preset_url in DEFAULT_FEEDS:
        if preset_url.rstrip("/") == url.rstrip("/"):
            return label.split(" ")[0]
    if channel_title:
        return channel_title.strip()[:24]
    return re.sub(r"^https?://(?:www\.)?", "", url).split("/")[0]


def parse_feed(xml_bytes: bytes, url: str = "") -> list[dict[str, str]]:
    """Parse an RSS 2.0 or Atom feed into candidate sentence dicts."""
    root = ET.fromstring(xml_bytes)
    atom = "{http://www.w3.org/2005/Atom}"
    content_ns = "{http://purl.org/rss/1.0/modules/content/}"
    ch_title_el = root.find("channel/title")
    if ch_title_el is None:
        ch_title_el = root.find(f"{atom}title")
    source = _source_label(url, (ch_title_el.text or "") if ch_title_el is not None else "")

    items = root.findall(".//item")
    is_atom = False
    if not items:
        items = root.findall(f".//{atom}entry")
        is_atom = True

    out: list[dict[str, str]] = []
    seen: set[str] = set()
    for item in items:
        if is_atom:
            t_el = item.find(f"{atom}title")
            d_el = item.find(f"{atom}content")
            if d_el is None:
                d_el = item.find(f"{atom}summary")
            l_el = item.find(f"{atom}link")
            link = (l_el.attrib.get("href", "") if l_el is not None else "").strip()
        else:
            t_el = item.find("title")
            d_el = item.find(f"{content_ns}encoded")
            if d_el is None or not (d_el.text or "").strip():
                d_el = item.find("description")
            l_el = item.find("link")
            link = (l_el.text or "").strip() if l_el is not None else ""

        title = clean_html(t_el.text or "") if t_el is not None else ""
        body = d_el.text or "" if d_el is not None else ""
        # Extract from both title (often crisp AI headlines) and body paragraphs.
        combined = f"{title}\n{body}" if title else body
        for sent in split_sentences(combined):
            if sent in seen:
                continue
            seen.add(sent)
            out.append({"zh": sent, "source": source, "title": title[:80], "url": link})
    return out


def fetch_feeds(urls: list[str], timeout: float = 10.0) -> tuple[list[dict[str, str]], list[str]]:
    """Fetch all RSS/Atom feed URLs, returning (sentences, errors)."""
    all_items: list[dict[str, str]] = []
    errors: list[str] = []
    seen: set[str] = set()
    for raw_url in urls:
        url = raw_url.strip()
        if not url:
            continue
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) ChineseDaily/1.0"})
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                data = resp.read()
            for item in parse_feed(data, url):
                if item["zh"] not in seen:
                    seen.add(item["zh"])
                    all_items.append(item)
        except Exception as e:
            log.warning("news feed failed for %s: %s", url, e)
            errors.append(f"{_source_label(url)}: {e}")
    return all_items, errors


# ---------------------------------------------------------------- optional LLM enrichment
ENRICH_SYSTEM = (
    "You translate Chinese news sentences into clear, natural English and give very short "
    "in-context English glosses (1 to 3 words) for requested Chinese words."
)
ENRICH_PROMPT = """Chinese sentence: {zh}
Words to gloss in context: {words}

Reply with JSON only:
{{"en": "<natural English translation>", "glosses": {{"<word>": "<1-3 word gloss in this sentence's context>"}}}}"""


def enrich_with_llm(zh: str, unknown_words: list[str], server: str, model: str) -> tuple[str, dict[str, str]] | None:
    """Optionally ask the local llama.cpp server for a natural English translation and in-context
    glosses for `unknown_words`. Returns None whenever the model is unavailable or busy."""
    if not model or not server:
        return None
    from . import translation

    grader = translation.Grader(server, model)
    try:
        return grader.enrich(zh, unknown_words)
    except Exception as e:
        log.info("news enrichment skipped (%s)", e)
        return None
    finally:
        grader.close()
