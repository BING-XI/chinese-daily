"""Download native Mandarin Lingua Libre recordings from Wikimedia Commons into data/sources/lingua-libre/.

    venv/bin/python -I tools/fetch_recordings.py --contact you@example.org [--limit 420]

Selects unambiguous course words balanced across speakers for tools/train_tones.py and
tools/check_speaking.py. See docs/development.md and docs/licences.md."""

from __future__ import annotations

import argparse
import collections
import email.utils
import json
import os
import random
import re
import sqlite3
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from chinese_daily.paths import CONTENT_DB, SOURCES  # noqa: E402

OUT = SOURCES / "lingua-libre"
API = "https://commons.wikimedia.org/w/api.php"
CATEGORY = "Category:Lingua Libre pronunciation-cmn"
TITLE = re.compile(r"File:LL-Q\d+ \(cmn\)-(.+?)-([一-鿿]+)\.wav$")
PER_SPEAKER = 70
PAUSE_S = 0.25


def _retry_after(header: str | None, fallback: int) -> int:
    if not header:
        return fallback
    try:
        return max(1, int(header.strip()))
    except ValueError:
        pass
    try:
        dt = email.utils.parsedate_to_datetime(header.strip())
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return max(1, int((dt - datetime.now(timezone.utc)).total_seconds()))
    except (TypeError, ValueError):
        return fallback


def _atomic_write_bytes(path: Path, data: bytes) -> None:
    tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    try:
        tmp.write_bytes(data)
        os.replace(tmp, path)
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise


def get(url: str, agent: str) -> bytes:
    """The page or file at `url`, waiting as long as the server says when it says to slow down."""
    for attempt in range(8):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": agent})
            with urllib.request.urlopen(req, timeout=60) as resp:
                return resp.read()
        except urllib.error.HTTPError as e:
            if e.code != 429:
                raise
            wait = _retry_after(e.headers.get("Retry-After"), 20 * (attempt + 1))
            print(f"asked to slow down: waiting {wait} s", flush=True)
            time.sleep(wait)
    raise SystemExit("The server keeps asking to slow down.")


def api(agent: str, **query) -> dict:
    return json.loads(get(API + "?" + urllib.parse.urlencode({"format": "json", **query}), agent))


def titles(agent: str) -> list[str]:
    """The file page of every Mandarin recording."""
    out, more = [], {}
    while True:
        data = api(agent, action="query", list="categorymembers", cmtitle=CATEGORY, cmtype="file", cmlimit="500", **more)
        out += [m["title"] for m in data["query"]["categorymembers"]]
        more = data.get("continue", {})
        if not more:
            return out
        time.sleep(PAUSE_S)


def choose(all_titles: list[str], limit: int, *, most_level: int = 0, per_speaker: int = PER_SPEAKER,
           per_word: int = 0, speakers: set[str] | None = None,
           exclude_speakers: set[str] | None = None) -> list[dict]:
    """Select unambiguous course-word recordings balanced across single/multi-character words and speakers."""
    db = sqlite3.connect(f"file:{CONTENT_DB}?mode=ro", uri=True)
    try:
        course = collections.defaultdict(list)
        for wid, hanzi, pinyin, level in db.execute("SELECT id, hanzi, pinyin, level FROM words WHERE source='hsk'"):
            if most_level and level > most_level:
                continue
            course[hanzi].append((wid, pinyin, level))
    finally:
        db.close()
    found = []
    for title in all_titles:
        m = TITLE.match(title)
        if not m:
            continue
        speaker, hanzi = m.groups()
        if speakers and speaker not in speakers:
            continue
        if exclude_speakers and speaker in exclude_speakers:
            continue
        words = course.get(hanzi, [])
        if len({pinyin for _, pinyin, _ in words}) == 1:
            wid, pinyin, level = words[0]
            found.append({"title": title, "speaker": speaker, "hanzi": hanzi, "pinyin": pinyin, "level": level, "id": wid})
    random.Random(7).shuffle(found)
    found.sort(key=lambda c: c["level"])
    picked, per, by_word = [], collections.Counter(), collections.Counter()
    if limit <= 0:
        for c in found:
            if per_speaker and per[c["speaker"]] >= per_speaker:
                continue
            if per_word and by_word[c["id"]] >= per_word:
                continue
            picked.append(c)
            per[c["speaker"]] += 1
            by_word[c["id"]] += 1
        return picked
    for single, share in ((True, limit // 2), (False, limit - limit // 2)):
        n = 0
        for c in found:
            key = (c["speaker"], single)
            if (n < share and (len(c["hanzi"]) == 1) == single
                    and (not per_speaker or per[key] < per_speaker)
                    and (not per_word or by_word[c["id"]] < per_word)):
                picked.append(c)
                per[key] += 1
                by_word[c["id"]] += 1
                n += 1
    return picked


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--contact", required=True, help="an email address or web page of yours, sent in the User-Agent header")
    ap.add_argument("--limit", type=int, default=420, help="how many recordings to fetch (0 for no cap)")
    ap.add_argument("--most-level", type=int, default=0, help="restrict to HSK levels <= N (0 for all)")
    ap.add_argument("--per-speaker", type=int, default=PER_SPEAKER, help="max recordings per speaker (0 for no cap)")
    ap.add_argument("--per-word", type=int, default=0, help="max recordings per word (0 for no cap)")
    ap.add_argument("--speakers", default="", help="comma-separated speaker names to include")
    ap.add_argument("--exclude-speakers", default="", help="comma-separated speaker names to skip")
    ap.add_argument("--merge", action="store_true", help="keep existing entries in index.json alongside new downloads")
    ap.add_argument("--list-speakers", action="store_true", help="print matching speaker counts without downloading")
    args = ap.parse_args()
    agent = f"ChineseDailyEval/0.1 ({args.contact})"
    speakers = {s.strip() for s in args.speakers.split(",") if s.strip()} or None
    exclude = {s.strip() for s in args.exclude_speakers.split(",") if s.strip()} or None
    picked = choose(
        titles(agent), args.limit, most_level=args.most_level, per_speaker=args.per_speaker,
        per_word=args.per_word, speakers=speakers, exclude_speakers=exclude,
    )
    print(f"{len(picked)} recordings chosen, by {len({c['speaker'] for c in picked})} speakers")
    if args.list_speakers:
        counts = collections.Counter(c["speaker"] for c in picked)
        for spk, cnt in counts.most_common():
            print(f"  {cnt:5d}  {spk}")
        return 0
    OUT.mkdir(parents=True, exist_ok=True)
    existing: dict[str, dict] = {}
    if args.merge and (OUT / "index.json").exists():
        for row in json.loads((OUT / "index.json").read_text(encoding="utf-8")):
            existing[row["title"]] = row
    index_by_title = dict(existing)
    size = 0
    todo = [c for c in picked if c["title"] not in index_by_title or not (OUT / index_by_title[c["title"]]["file"]).exists()]
    for i in range(0, len(todo), 40):
        batch = todo[i:i + 40]
        data = api(agent, action="query", prop="imageinfo", iiprop="url|extmetadata", titles="|".join(c["title"] for c in batch))
        pages = {p["title"]: p for p in data["query"]["pages"].values()}
        renamed = {n["from"]: n["to"] for n in data["query"].get("normalized", [])}
        for c in batch:
            page = pages.get(renamed.get(c["title"], c["title"]))
            if not page or "imageinfo" not in page:
                continue
            info = page["imageinfo"][0]
            meta = info.get("extmetadata", {})
            path = OUT / (re.sub(r"[^\w一-鿿()-]+", "_", c["title"][5:-4]) + ".wav")
            if not path.exists():
                _atomic_write_bytes(path, get(info["url"], agent))
                time.sleep(PAUSE_S)
            size += path.stat().st_size
            index_by_title[c["title"]] = {
                **c, "file": path.name, "url": info["descriptionurl"],
                "licence": meta.get("LicenseShortName", {}).get("value", ""),
                "author": re.sub(r"<[^>]+>", "", meta.get("Artist", {}).get("value", "")),
            }
        _atomic_write_bytes(
            OUT / "index.json",
            json.dumps(list(index_by_title.values()), ensure_ascii=False, indent=1).encode("utf-8"),
        )
        print(f"{len(index_by_title)} files total (+{size / 1e6:.1f} MB)", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
