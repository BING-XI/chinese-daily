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
    found = tool.audit(Store(progress_path=tmp_path / "p.sqlite"))
    assert [r for r in found if r[0] not in tool.KNOWN] == []
