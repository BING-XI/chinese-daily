"""Every meaning the app shows is one its tests take (tools/audit_meanings.py)."""

import importlib.util
from pathlib import Path

import pytest

from chinese_daily.paths import CONTENT_DB
from chinese_daily.store import Store

pytestmark = pytest.mark.skipif(not CONTENT_DB.exists(), reason="run tools/build_content.py first")

TOOL = Path(__file__).resolve().parent.parent / "tools" / "audit_meanings.py"


def test_every_meaning_shown_is_taken(tmp_path):
    spec = importlib.util.spec_from_file_location("audit_meanings", TOOL)
    tool = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(tool)
    store = Store(progress_path=tmp_path / "p.sqlite")
    assert tool.KNOWN == set()
    assert tool.audit(store) == []
    assert tool.audit_duplicate_words(store) == []
    assert tool.audit_dropped_senses(store) == []


def test_no_empty_hsk_meanings_and_clean_char_entries_and_hints(tmp_path):
    store = Store(progress_path=tmp_path / "p.sqlite")
    empty_hsk = store.db.execute("SELECT id FROM c.words WHERE source='hsk' AND meanings='[]'").fetchall()
    assert empty_hsk == []
    tw_pr = store.db.execute(
        "SELECT id FROM c.words WHERE source IN ('hsk', 'char') AND meanings LIKE '%Taiwan pr.%'"
    ).fetchall()
    assert tw_pr == []
    huan = store.char("还")
    assert huan is not None and huan.etym_hint and "\xa0" not in huan.etym_hint and "不moving" not in huan.etym_hint
