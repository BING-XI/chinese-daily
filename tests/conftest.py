"""Settings shared by all tests."""

import pytest


@pytest.fixture(autouse=True, scope="session")
def glyph_cache(tmp_path_factory):
    """Keep the tests' glyph splits out of the real data/glyphs.sqlite."""
    from chinese_daily import glyphs

    glyphs.CACHE_FILE = tmp_path_factory.mktemp("glyphs") / "glyphs.sqlite"
    yield glyphs.CACHE_FILE


@pytest.fixture(autouse=True)
def no_hearing_clips(tmp_path, monkeypatch):
    """Keep the real clips of questions on hearing (data/audio/hearing) out of the tests: a test
    that needs clips writes its own index (tests/test_hearing.py, write_clips)."""
    from chinese_daily import hearing

    folder = tmp_path / "hearing"
    monkeypatch.setattr(hearing, "FOLDER", folder)
    monkeypatch.setattr(hearing, "INDEX", folder / "index.json")
    yield folder


@pytest.fixture(autouse=True)
def no_reader(monkeypatch):
    """Keep the real reader of characters drawn whole (recognise.py, a model in the shared models
    folder) out of the tests: a test that needs one gives the pad its own."""
    from pathlib import Path

    from chinese_daily import recognise

    monkeypatch.setattr(recognise, "_shared", recognise.Reader(Path("/nonexistent/reader.onnx")))


@pytest.fixture(autouse=True)
def no_family_tests(monkeypatch):
    """Keep family tests (families.py) out of the lessons the tests build, whose queues they check;
    tests/test_families.py lets them in."""
    from chinese_daily import families

    monkeypatch.setattr(families, "FAMILIES_A_DAY", 0)


@pytest.fixture(autouse=True)
def no_grading_process(tmp_path, monkeypatch):
    """Keep the grading process (translation.py), and the llama.cpp server it would ask, out of the
    tests: without it the word check grades a sentence's English, as it did before 2026-12-15. A
    test that needs a grader gives the window its own; the language model's kept work goes to a
    folder of the test's."""
    from chinese_daily import translation

    def no_nli():
        raise RuntimeError("no NLI model in the tests")

    monkeypatch.setattr(translation, "ENABLED", False)
    monkeypatch.setattr(translation, "CACHE_FILE", tmp_path / "translation_grades.sqlite")
    def no_server(*args, **kwargs):
        raise OSError("no llama.cpp server in the tests")

    monkeypatch.setattr(translation, "_http", no_server)  # a Grader made in a test reaches no server
    monkeypatch.setattr(translation, "Nli", no_nli)  # nor the NLI model
