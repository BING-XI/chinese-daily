"""Shared pytest fixtures and test helpers for Chinese Daily."""

from datetime import datetime, timedelta, timezone
import os
import re

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest  # noqa: E402


class Clock:
    """Controllable clock starting at 10:00 local time on 23 November 2026."""

    def __init__(self):
        self.t = datetime(2026, 11, 23, 10, 0).astimezone().astimezone(timezone.utc)

    def __call__(self):
        return self.t

    def advance(self, **kw):
        self.t += timedelta(**kw)


class SilentSpeech:
    """No-op audio.Speech stub for tests."""

    voice = "zf_001"

    def __getattr__(self, name):
        return lambda *a, **k: False


def page_text(win) -> str:
    """Join all QLabel text inside the window's scroll widget."""
    from PySide6.QtWidgets import QLabel

    return " ".join(w.text() for w in win.scroll.widget().findChildren(QLabel))


def plain_page_text(win) -> str:
    """Join all QLabel text with HTML tags stripped."""
    return re.sub(r"<[^>]+>", "", page_text(win))


def footer_buttons(win) -> list[str]:
    """Visible button labels in the window footer."""
    from PySide6.QtWidgets import QApplication, QPushButton

    QApplication.processEvents()
    return [b.text() for b in win.footer.findChildren(QPushButton) if b.isVisibleTo(win)]


@pytest.fixture
def app():
    """Shared QApplication instance for widget tests."""
    from PySide6.QtWidgets import QApplication

    return QApplication.instance() or QApplication([])


@pytest.fixture
def store(tmp_path):
    """Fresh isolated progress Store backed by data/content.sqlite."""
    from chinese_daily.store import Store

    return Store(progress_path=tmp_path / "p.sqlite")


@pytest.fixture(autouse=True, scope="session")
def glyph_cache(tmp_path_factory):
    """Keep test glyph splits out of the real data/glyphs.sqlite."""
    from chinese_daily import glyphs

    glyphs.CACHE_FILE = tmp_path_factory.mktemp("glyphs") / "glyphs.sqlite"
    yield glyphs.CACHE_FILE


@pytest.fixture(autouse=True)
def no_hearing_clips(tmp_path, monkeypatch):
    """Isolate tests from data/audio/hearing so tests write their own clip index when needed."""
    from chinese_daily import hearing

    folder = tmp_path / "hearing"
    monkeypatch.setattr(hearing, "FOLDER", folder)
    monkeypatch.setattr(hearing, "INDEX", folder / "index.json")
    yield folder


@pytest.fixture(autouse=True)
def no_reader(monkeypatch):
    """Disable the shared PaddleOCR ONNX model in tests unless a test supplies its own Reader."""
    from pathlib import Path

    from chinese_daily import recognise

    monkeypatch.setattr(recognise, "_shared", recognise.Reader(Path("/nonexistent/reader.onnx")))


@pytest.fixture(autouse=True)
def no_family_tests(monkeypatch):
    """Disable daily family tests by default so lesson queue tests remain deterministic."""
    from chinese_daily import families

    monkeypatch.setattr(families, "FAMILIES_A_DAY", 0)


@pytest.fixture(autouse=True)
def no_grading_process(tmp_path, monkeypatch):
    """Disable the external sentence-grading worker, llama-server HTTP, NLI model, and remote news fetch in tests."""
    from chinese_daily import news, translation

    def no_nli():
        raise RuntimeError("no NLI model in the tests")

    monkeypatch.setattr(news, "AUTO_FETCH", False)
    monkeypatch.setattr(translation, "ENABLED", False)
    monkeypatch.setattr(translation, "CACHE_FILE", tmp_path / "translation_grades.sqlite")

    def no_server(*args, **kwargs):
        raise OSError("no llama.cpp server in the tests")

    monkeypatch.setattr(translation, "_http", no_server)
    monkeypatch.setattr(translation, "Nli", no_nli)
