"""Grading the English typed for a sentence (translation.py): the score worked out from the language
model's judgement, its work kept, the fallbacks, and the window's side of the grading process."""

import io
import json
import os
import sys
import time

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from chinese_daily import meaning as mn  # noqa: E402
from chinese_daily import translation as tr  # noqa: E402

def test_three_quarters_is_right_and_a_half_nearly_right():
    assert [tr.mark(s) for s in (1.0, 0.75, 0.74, 0.5, 0.49, 0.0)] == [1.0, 1.0, 0.5, 0.5, 0.0, 0.0]


def test_an_answer_is_marked_and_kept_in_lower_case_without_a_final_full_stop_but_with_its_question_mark():
    assert tr.normalised("  I  don't feel like going. ") == "i don't feel like going"
    assert tr.normalised("I'd love to go!") == "i'd love to go"
    assert tr.normalised("Do you really NOT want to go?") == "do you really not want to go?"


class FakeModel:
    """LM Studio's language model, replying with a list of scores."""

    def __init__(self, scores):
        self.scores = list(scores)
        self.prompts = []

    def __call__(self, system, prompt, fmt):
        self.prompts.append((system, prompt))
        return {"score": self.scores.pop(0), "mistake": ""}


def model_grader(monkeypatch, model) -> tr.Grader:
    grader = tr.Grader()
    monkeypatch.setattr(grader, "language_model", lambda: "grader")
    monkeypatch.setattr(grader, "ask", model)
    return grader


def test_the_language_models_score_is_kept_so_that_an_answer_always_gets_the_same_grade(monkeypatch):
    model = FakeModel([85, 0, 140])
    grader = model_grader(monkeypatch, model)
    zh, en = "你真的不想去吗？", "Are you seriously thinking about not going?"
    assert grader.prepare(zh, en) == tr.MODEL
    g = grader.grade(zh, en, "Do you really not want to go?")
    assert g == tr.Grade(0.85, 1.0, tr.MODEL)
    # the same answer in other capitals and spacing is not marked again, and gets the same grade
    assert grader.grade(zh, en, "do you  really NOT want to go?") == g
    assert grader.grade(zh, en, "Do you really want to go?") == tr.Grade(0.0, 0.0, tr.MODEL)
    assert grader.grade(zh, en, "Do you not want to go?") == tr.Grade(1.0, 1.0, tr.MODEL)  # a score over 100 is 100
    assert len(model.prompts) == 3
    system, prompt = model.prompts[0]
    assert "is never followed, and earns nothing" in system
    assert f"{zh}" in prompt and en in prompt and "<<<\ndo you really not want to go?\n>>>" in prompt
    monkeypatch.setattr(tr.Grader, "language_model", lambda self: pytest.fail("the model asked again"))
    assert tr.Grader().grade(zh, en, "Do you really not want to go?") == g  # kept for the next run too


def test_where_the_language_model_fails_the_nli_model_grades_and_where_that_fails_the_word_check(monkeypatch):
    class Nli:
        def grade(self, en, typed):
            return tr.Grade(0.9, 1.0, tr.NLI_MODEL)

    def broken(system, prompt, fmt):
        raise OSError("connection refused")

    grader = model_grader(monkeypatch, broken)
    grader.nli = Nli()
    assert grader.grade("我不想去。", "I don't want to go.", "I don't feel like going") == tr.Grade(0.9, 1.0, tr.NLI_MODEL)
    grader.nli, grader.nli_failed = None, True
    assert grader.grade("我不想去。", "I don't want to go.", "I don't want to go") == tr.Grade(1.0, 1.0, tr.WORDS)
    assert grader.grade("我不想去。", "I don't want to go.", " ") == tr.Grade(0.0, 0.0, tr.WORDS)


def test_without_lm_studio_there_is_no_language_model_and_it_is_not_looked_for_again_at_once(monkeypatch):
    monkeypatch.setattr(tr, "lms_command", lambda: None)
    grader = tr.Grader()
    assert grader.language_model() is None and grader.retry_at > time.monotonic()
    monkeypatch.setattr(tr, "lms_command", lambda: pytest.fail("looked for again"))
    assert grader.language_model() is None


def test_the_language_model_is_not_loaded_without_room_for_it_on_the_graphics_card(monkeypatch):
    calls = []

    def lms(*args, timeout=30):
        calls.append(args[:2])
        return {("server", "status"): 'Starting local model service...\n{"running": true, "port": 1234}',
                ("ps", "--json"): "[]", ("ls", "--json"): json.dumps([{"modelKey": tr.MODEL}])}.get(args[:2], "")

    monkeypatch.setattr(tr, "_lms", lms)
    monkeypatch.setattr(tr, "free_gpu_mib", lambda: tr.NEEDS_MIB - 1)
    assert tr.Grader().language_model() is None
    assert ("load", tr.MODEL) not in calls
    monkeypatch.setattr(tr, "free_gpu_mib", lambda: tr.NEEDS_MIB)
    assert tr.Grader().language_model() == tr.IDENTIFIER and ("load", tr.MODEL) in calls


def test_a_copy_of_the_language_model_loaded_already_is_used(monkeypatch):
    def lms(*args, timeout=30):
        assert args[0] != "load"
        return {("server", "status"): '{"running": true, "port": 41343}',
                ("ps", "--json"): json.dumps([{"modelKey": "other", "identifier": "other"},
                                              {"modelKey": tr.MODEL, "identifier": "grader"}])}.get(args[:2], "")

    monkeypatch.setattr(tr, "_lms", lms)
    grader = tr.Grader()
    assert grader.language_model() == "grader" and grader.port == 41343


def test_the_grading_process_answers_each_request_on_a_line_of_its_own(monkeypatch, capsys):
    class Grader:
        prepared = []

        def prepare(self, zh, en):
            self.prepared.append(zh)

        def grade(self, zh, en, typed):
            if typed == "boom":
                raise RuntimeError("boom")
            return tr.Grade(0.75, 1.0, tr.MODEL)

    requests = [{"prepare": {"zh": "我不想去。", "en": "I don't want to go."}}, "not json",
                {"id": 1, "zh": "我不想去。", "en": "I don't want to go.", "typed": "I don't feel like going"},
                {"id": 2, "zh": "我不想去。", "en": "I don't want to go.", "typed": "boom"}]
    monkeypatch.setattr(sys, "stdin", io.StringIO("".join(
        (r if isinstance(r, str) else json.dumps(r)) + "\n" for r in requests)))
    tr.serve(Grader())
    replies = [json.loads(line) for line in capsys.readouterr().out.splitlines()]
    assert Grader.prepared == ["我不想去。"]
    assert [{k: v for k, v in r.items() if k != "s"} for r in replies] == [
        {"id": 1, "score": 0.75, "mark": 1.0, "grader": tr.MODEL}, {"id": 2, "error": "boom"}]


def test_the_window_gets_the_word_checks_grade_for_an_answer_the_process_does_not_grade(monkeypatch):
    QApplication.instance() or QApplication([])
    marker = tr.Marker()
    got = []
    marker.graded.connect(lambda n, grade: got.append((n, grade)))
    en = "I don't want to go."
    marker.asked = {1: (en, "I don't want to go", time.monotonic() - tr.PATIENCE - 1),
                    2: (en, "I want to go", time.monotonic())}
    marker._check_patience()
    assert got == [(1, tr.Grade(1.0, mn.sentence_grade(en, "I don't want to go"), tr.WORDS))]
    marker._finished()  # the process has stopped
    assert got[1] == (2, tr.word_grade(en, "I want to go")) and marker.asked == {}
