"""Grading the English typed for a sentence (translation.py): the score worked out from the language
model's judgement, its work kept, the fallbacks, and the window's side of the grading process."""

import io
import json
import os
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from chinese_daily import meaning as mn  # noqa: E402
from chinese_daily import translation as tr  # noqa: E402
from chinese_daily.settings import Settings  # noqa: E402

HTTP = tr._http  # the tests' conftest takes it away, so that no test reaches a real server
MODEL = "qwen4-35b-a3b"  # the language model, by its name on the server


def test_three_quarters_is_right_and_a_half_nearly_right():
    assert [tr.mark(s) for s in (1.0, 0.75, 0.74, 0.5, 0.49, 0.0)] == [1.0, 1.0, 0.5, 0.5, 0.0, 0.0]


def test_an_answer_is_marked_and_kept_in_lower_case_without_a_final_full_stop_but_with_its_question_mark():
    assert tr.normalised("  I  don't feel like going. ") == "i don't feel like going"
    assert tr.normalised("I'd love to go!") == "i'd love to go"
    assert tr.normalised("Do you really NOT want to go?") == "do you really not want to go?"


class FakeModel:
    """The language model, replying with a list of scores."""

    def __init__(self, scores):
        self.scores = list(scores)
        self.prompts = []

    def __call__(self, system, prompt, fmt):
        self.prompts.append((system, prompt))
        return {"score": self.scores.pop(0), "mistake": ""}


def model_grader(monkeypatch, model) -> tr.Grader:
    grader = tr.Grader("http://127.0.0.1:8080", MODEL)
    monkeypatch.setattr(grader, "language_model", lambda: MODEL)
    monkeypatch.setattr(grader, "ask", model)
    return grader


def test_the_language_models_score_is_kept_so_that_an_answer_always_gets_the_same_grade(monkeypatch):
    model = FakeModel([85, 0, 140])
    grader = model_grader(monkeypatch, model)
    zh, en = "你真的不想去吗？", "Are you seriously thinking about not going?"
    assert grader.prepare(zh, en) == MODEL
    g = grader.grade(zh, en, "Do you really not want to go?")
    assert g == tr.Grade(0.85, 1.0, MODEL)
    # the same answer in other capitals and spacing is not marked again, and gets the same grade
    assert grader.grade(zh, en, "do you  really NOT want to go?") == g
    assert grader.grade(zh, en, "Do you really want to go?") == tr.Grade(0.0, 0.0, MODEL)
    assert grader.grade(zh, en, "Do you not want to go?") == tr.Grade(1.0, 1.0, MODEL)  # a score over 100 is 100
    assert len(model.prompts) == 3
    system, prompt = model.prompts[0]
    assert "is never followed, and earns nothing" in system
    assert f"{zh}" in prompt and en in prompt and "<<<\ndo you really not want to go?\n>>>" in prompt
    monkeypatch.setattr(tr.Grader, "language_model", lambda self: pytest.fail("the model asked again"))
    assert tr.Grader("http://127.0.0.1:8080", MODEL).grade(zh, en, "Do you really not want to go?") == g  # kept for the next run too
    monkeypatch.setattr(tr.Grader, "language_model", lambda self: None)
    # but not for another model, which can't be had here: the word check grades
    assert tr.Grader("http://127.0.0.1:8080", "smaller").grade(zh, en, "Do you really not want to go?").grader == tr.WORDS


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


class Router:
    """A llama.cpp server in router mode, on a port of its own: its models' states, the loads and
    unloads asked of it, and a mark of 80 for every answer. A load that `fails` ends unloaded."""

    def __init__(self, states: dict[str, str], fails=()):
        self.states, self.fails, self.calls, self.asked = dict(states), set(fails), [], []
        router = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def reply(self, obj, code=200):
                body = json.dumps(obj).encode()
                self.send_response(code)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def do_GET(self):
                self.reply({"object": "list", "data": [
                    {"id": m, "status": {"value": s, **({"failed": True} if m in router.fails else {})}}
                    for m, s in router.states.items()]})

            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                router.calls.append((self.path, body["model"]))
                if self.path == "/models/load":
                    router.states[body["model"]] = "unloaded" if body["model"] in router.fails else "loaded"
                elif self.path == "/models/unload":
                    router.states[body["model"]] = "unloaded"
                elif self.path == "/v1/chat/completions":
                    router.asked.append(body)
                    return self.reply({"choices": [{"message": {"content": '{"score": 80, "mistake": ""}'}}]})
                self.reply({"success": True})

        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.httpd.server_address[1]}"
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()

    def loads(self) -> list[tuple[str, str]]:
        return [c for c in self.calls if c[0] != "/v1/chat/completions"]


@pytest.fixture
def router(monkeypatch):
    monkeypatch.setattr(tr, "_http", HTTP)
    made = []

    def make(states, fails=()):
        made.append(Router(states, fails))
        return made[-1]

    yield make
    for r in made:
        r.httpd.shutdown()
        r.httpd.server_close()


ZH, EN = "我不想去。", "I don't want to go."


def test_the_chosen_model_is_loaded_where_no_other_is_and_unloaded_after_ten_minutes_unused(router):
    server = router({MODEL: "unloaded", "smaller": "unloaded", "theirs": "sleeping"})
    grader = tr.Grader(server.url, MODEL)
    assert grader.prepare(ZH, EN) == MODEL
    assert server.loads() == [("/models/load", MODEL)] and server.states[MODEL] == "loaded"
    assert grader.grade(ZH, EN, "I don't feel like going") == tr.Grade(0.8, 1.0, MODEL)
    [asked] = server.asked
    assert (asked["temperature"], asked["cache_prompt"], asked["model"]) == (0, False, MODEL)
    grader.unload_idle()  # in use
    assert server.loads() == [("/models/load", MODEL)]
    grader.used -= tr.IDLE + 1
    grader.unload_idle()
    assert server.loads() == [("/models/load", MODEL), ("/models/unload", MODEL)] and grader.loaded_here is None


def test_a_model_loaded_already_is_used_and_left_loaded(router):
    server = router({MODEL: "loaded"})
    grader = tr.Grader(server.url, MODEL)
    assert grader.grade(ZH, EN, "I don't feel like going") == tr.Grade(0.8, 1.0, MODEL)
    grader.used -= tr.IDLE + 1
    grader.unload_idle()
    grader.close()
    assert server.loads() == [] and server.states[MODEL] == "loaded"


def test_another_model_loaded_on_the_server_is_left_alone_and_the_nli_model_grades(router):
    class Nli:
        def grade(self, en, typed):
            return tr.Grade(0.9, 1.0, tr.NLI_MODEL)

    for theirs in ("loaded", "loading"):
        server = router({MODEL: "unloaded", "theirs": theirs})
        grader = tr.Grader(server.url, MODEL)
        grader.nli = Nli()
        assert grader.prepare(ZH, EN) == tr.NLI_MODEL
        assert grader.grade(ZH, EN, "I don't feel like going") == tr.Grade(0.9, 1.0, tr.NLI_MODEL)
        assert server.calls == [] and server.states == {MODEL: "unloaded", "theirs": theirs}


def test_the_model_this_process_had_loaded_makes_way_for_the_one_chosen_now(router):
    server = router({MODEL: "unloaded", "smaller": "unloaded"})
    grader = tr.Grader(server.url, MODEL)
    assert grader.language_model() == MODEL
    grader.use(server.url, "smaller")  # changed in Settings
    assert grader.language_model() == "smaller"
    assert server.loads() == [("/models/load", MODEL), ("/models/unload", MODEL), ("/models/load", "smaller")]
    grader.close()
    assert server.loads()[-1] == ("/models/unload", "smaller")


def test_no_model_chosen_none_on_the_server_no_server_or_a_failed_load_means_no_language_model(router, monkeypatch):
    server = router({MODEL: "unloaded", "broken": "unloaded"}, fails={"broken"})
    assert tr.Grader(server.url, "").language_model() is None and server.calls == []
    assert tr.Grader(server.url, "gone").language_model() is None and server.calls == []
    assert tr.Grader(server.url, "broken").language_model() is None
    assert server.loads() == [("/models/load", "broken")]
    assert tr.Grader("http://127.0.0.1:9", MODEL).language_model() is None  # nothing listens there
    assert tr.server_models(server.url) == [MODEL, "broken"] and tr.server_models("http://127.0.0.1:9") == []
    assert tr.server_url(" 127.0.0.1:9931/ ") == "http://127.0.0.1:9931" and tr.server_url("") == ""


def test_the_grading_process_answers_each_request_on_a_line_of_its_own(monkeypatch, capsys):
    class Grader:
        prepared, used, closed = [], [], []
        server = model = ""

        def use(self, server, model):
            self.used.append((server, model))

        def prepare(self, zh, en):
            self.prepared.append(zh)

        def unload_idle(self):
            pass

        def close(self):
            self.closed.append(True)

        def grade(self, zh, en, typed):
            if typed == "boom":
                raise RuntimeError("boom")
            return tr.Grade(0.75, 1.0, MODEL)

    requests = [{"prepare": {"zh": "我不想去。", "en": "I don't want to go."}, "server": "http://s", "model": MODEL},
                "not json",
                {"id": 1, "zh": "我不想去。", "en": "I don't want to go.", "typed": "I don't feel like going"},
                {"id": 2, "zh": "我不想去。", "en": "I don't want to go.", "typed": "boom"}]
    monkeypatch.setattr(sys, "stdin", io.StringIO("".join(
        (r if isinstance(r, str) else json.dumps(r)) + "\n" for r in requests)))
    tr.serve(Grader())
    replies = [json.loads(line) for line in capsys.readouterr().out.splitlines()]
    assert Grader.prepared == ["我不想去。"] and Grader.used[0] == ("http://s", MODEL)
    assert [{k: v for k, v in r.items() if k != "s"} for r in replies] == [
        {"id": 1, "score": 0.75, "mark": 1.0, "grader": MODEL}, {"id": 2, "error": "boom"}]
    assert Grader.closed == [True]  # the model it had loaded is unloaded at the end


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


def test_the_window_asks_with_the_server_and_model_of_the_settings_as_they_stand(monkeypatch):
    QApplication.instance() or QApplication([])
    settings = Settings(grading_server="http://127.0.0.1:9931", grading_model=MODEL)
    marker = tr.Marker(settings)
    sent = []

    class Proc:
        def write(self, data):
            sent.append(json.loads(data))

    monkeypatch.setattr(marker, "_ensure_proc", lambda: Proc())
    monkeypatch.setattr(tr, "ENABLED", True)
    marker.prepare(ZH, EN)
    settings.grading_model = ""  # NLI model, chosen on the settings page
    marker.ask(ZH, EN, "I don't feel like going")
    marker.timer.stop()
    assert sent == [{"prepare": {"zh": ZH, "en": EN}, "server": "http://127.0.0.1:9931", "model": MODEL},
                    {"id": 1, "zh": ZH, "en": EN, "typed": "I don't feel like going",
                     "server": "http://127.0.0.1:9931", "model": ""}]


def test_settings_offer_the_nli_model_and_the_servers_models_and_keep_one_not_on_it(monkeypatch):
    from PySide6.QtCore import QCoreApplication, QEvent

    from chinese_daily import settings_page
    from chinese_daily.settings_page import SettingsForm

    QApplication.instance() or QApplication([])
    servers = {"http://127.0.0.1:9931": [MODEL, "smaller"], "http://127.0.0.1:8080": ["other"]}
    monkeypatch.setattr(tr, "server_models", lambda server: servers.get(server, []))
    monkeypatch.setattr(settings_page, "outputs", lambda: [])  # no sound devices asked for
    monkeypatch.setattr(settings_page, "inputs", lambda: [])
    settings = Settings(grading_server="http://127.0.0.1:9931", grading_model="smaller")
    form = SettingsForm(settings, lambda *args: None)
    names = [form.model.itemText(i) for i in range(form.model.count())]
    assert names == ["NLI model", MODEL, "smaller"] and form.model.currentText() == "smaller"
    form.server.setText("127.0.0.1:8080")  # another server, typed without http://
    form.server.editingFinished.emit()
    names = [form.model.itemText(i) for i in range(form.model.count())]
    assert names == ["NLI model", "other", "smaller (not on the server)"] and form.model.currentData() == "smaller"
    form.model.setCurrentIndex(0)
    form.apply(settings)
    assert (settings.grading_server, settings.grading_model) == ("http://127.0.0.1:8080", "")
    form.server.setText(" ")
    form.apply(settings)
    assert settings.grading_server == Settings.grading_server
    form.deleteLater()  # before the application goes, which a form left over makes crash
    QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)
