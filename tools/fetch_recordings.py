"""Download recordings of course words said by native speakers, to tune and check the judging
of spoken words (tools/train_tones.py, tools/check_speaking.py).

    venv/bin/python -I tools/fetch_recordings.py --contact you@example.org [--limit 420]

They come from Wikimedia Commons, where the Lingua Libre project keeps its Mandarin recordings
(one word to a file, CC BY-SA or CC0, each by the speaker named in its file name), and go to
data/sources/lingua-libre/ with an index.json of each file's word, pinyin, speaker, licence and
page. Only words the course writes one way are taken (not 还 hái and huán), half of them single
characters, the lower HSK levels first, and at most PER_SPEAKER of each kind from one speaker.

Wikimedia's servers let a script through only slowly unless its requests say who runs it, so
--contact (an email address or a web page of yours) is sent with every request as part of the
User-Agent header, and nowhere else. Files already downloaded are kept.
"""

from __future__ import annotations

import argparse
import collections
import json
import random
import re
import sqlite3
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from chinese_daily.paths import CONTENT_DB, SOURCES  # noqa: E402

OUT = SOURCES / "lingua-libre"
API = "https://commons.wikimedia.org/w/api.php"
CATEGORY = "Category:Lingua Libre pronunciation-cmn"
TITLE = re.compile(r"File:LL-Q\d+ \(cmn\)-(.+?)-([一-鿿]+)\.wav$")
PER_SPEAKER = 70
PAUSE_S = 0.25


def get(url: str, agent: str) -> bytes:
    """The page or file at `url`, waiting as long as the server says when it says to slow down."""
    for attempt in range(8):
        try:
            return urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": agent}), timeout=60).read()
        except urllib.error.HTTPError as e:
            if e.code != 429:
                raise
            wait = int(e.headers.get("Retry-After") or 0) or 20 * (attempt + 1)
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


def choose(all_titles: list[str], limit: int) -> list[dict]:
    """Recordings of course words, as described at the top of this file."""
    db = sqlite3.connect(f"file:{CONTENT_DB}?mode=ro", uri=True)
    course = collections.defaultdict(list)
    for wid, hanzi, pinyin, level in db.execute("SELECT id, hanzi, pinyin, level FROM words WHERE source='hsk'"):
        course[hanzi].append((wid, pinyin, level))
    found = []
    for title in all_titles:
        m = TITLE.match(title)
        if not m:
            continue
        speaker, hanzi = m.groups()
        words = course.get(hanzi, [])
        if len({pinyin for _, pinyin, _ in words}) == 1:
            wid, pinyin, level = words[0]
            found.append({"title": title, "speaker": speaker, "hanzi": hanzi, "pinyin": pinyin, "level": level, "id": wid})
    random.Random(7).shuffle(found)
    found.sort(key=lambda c: c["level"])
    picked, per = [], collections.Counter()
    for single, share in ((True, limit // 2), (False, limit - limit // 2)):
        n = 0
        for c in found:
            key = (c["speaker"], single)
            if n < share and (len(c["hanzi"]) == 1) == single and per[key] < PER_SPEAKER:
                picked.append(c)
                per[key] += 1
                n += 1
    return picked


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--contact", required=True, help="an email address or web page of yours, sent in the User-Agent header")
    ap.add_argument("--limit", type=int, default=420, help="how many recordings to have in all")
    args = ap.parse_args()
    agent = f"ChineseDailyEval/0.1 ({args.contact})"
    picked = choose(titles(agent), args.limit)
    print(f"{len(picked)} recordings chosen, by {len({c['speaker'] for c in picked})} speakers")
    OUT.mkdir(parents=True, exist_ok=True)
    index, size = [], 0
    for i in range(0, len(picked), 40):
        batch = picked[i:i + 40]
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
                path.write_bytes(get(info["url"], agent))
                time.sleep(PAUSE_S)
            size += path.stat().st_size
            index.append({**c, "file": path.name, "url": info["descriptionurl"],
                          "licence": meta.get("LicenseShortName", {}).get("value", ""),
                          "author": re.sub(r"<[^>]+>", "", meta.get("Artist", {}).get("value", ""))})
        (OUT / "index.json").write_text(json.dumps(index, ensure_ascii=False, indent=1), encoding="utf-8")
        print(f"{len(index)} files, {size / 1e6:.1f} MB", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
