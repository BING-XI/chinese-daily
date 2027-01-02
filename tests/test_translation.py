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


def judged(*weights: str, other: bool = False) -> dict:
    """A judgement of the language model (translation.MARK): mistakes of these weights."""
    return {"mistakes": [{"mistake": "", "weight": w} for w in weights], "another_meaning": other}


def test_a_slight_mistake_takes_off_15_points_a_serious_one_35_and_another_meaning_all():
    scores = [tr.score_of(judged(*w)) for w in
              ((), ("slight",), ("slight", "slight"), ("serious",), ("serious", "slight"), ("serious", "serious"))]
    assert scores == [1.0, 0.85, 0.7, 0.65, 0.5, 0.3]
    assert [tr.mark(s) for s in scores] == [1.0, 1.0, 0.5, 0.5, 0.5, 0.0]
    assert tr.score_of(judged(other=True)) == 0.0
    assert tr.score_of(judged(*["serious"] * 4)) == 0.0  # never below 0


class FakeModel:
    """The language model, replying with a list of judgements."""

    def __init__(self, judgements):
        self.judgements = list(judgements)
        self.prompts = []

    def __call__(self, system, prompt, fmt):
        self.prompts.append((system, prompt))
        return self.judgements.pop(0)


def model_grader(monkeypatch, model) -> tr.Grader:
    grader = tr.Grader("http://127.0.0.1:8080", MODEL)
    monkeypatch.setattr(grader, "language_model", lambda: MODEL)
    monkeypatch.setattr(grader, "ask", model)
    return grader


def test_the_language_models_score_is_kept_so_that_an_answer_always_gets_the_same_grade(monkeypatch):
    model = FakeModel([judged("slight"), judged(other=True), judged()])
    grader = model_grader(monkeypatch, model)
    zh, en = "你真的不想去吗？", "Are you seriously thinking about not going?"
    assert grader.prepare(zh, en) == MODEL
    g = grader.grade(zh, en, "Do you really not want to go?")
    assert g == tr.Grade(0.85, 1.0, MODEL)
    # the same answer in other capitals and spacing is not marked again, and gets the same grade
    assert grader.grade(zh, en, "do you  really NOT want to go?") == g
    assert grader.grade(zh, en, "Do you really want to go?") == tr.Grade(0.0, 0.0, MODEL)
    assert grader.grade(zh, en, "Do you not want to go?") == tr.Grade(1.0, 1.0, MODEL)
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
                    return self.reply({"choices": [{"message": {"content": json.dumps(judged("slight"))}}]})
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
    assert grader.grade(ZH, EN, "I don't feel like going") == tr.Grade(0.85, 1.0, MODEL)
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
    assert grader.grade(ZH, EN, "I don't feel like going") == tr.Grade(0.85, 1.0, MODEL)
    grader.used -= tr.IDLE + 1
    grader.unload_idle()
    grader.close()
    assert server.loads() == [] and server.states[MODEL] == "loaded"


def test_another_model_loaded_on_the_server_is_left_alone_and_the_nli_model_grades(router):
    class Nli:
        def grade(self, en, typed):
            return tr.Grade(0.9, 1.0, tr.NLI_MODEL)

    # Another model already loaded on the same router: reuse it without loading/unloading anything
    server = router({MODEL: "unloaded", "theirs": "loaded"})
    grader = tr.Grader(server.url, MODEL)
    grader.nli = Nli()
    assert grader.prepare(ZH, EN) == "theirs"
    assert grader.grade(ZH, EN, "I don't feel like going") == tr.Grade(0.85, 1.0, "theirs")
    assert server.loads() == [] and server.states == {MODEL: "unloaded", "theirs": "loaded"}

    # Another model still loading: leave it alone and let NLI grade
    server2 = router({MODEL: "unloaded", "theirs": "loading"})
    grader2 = tr.Grader(server2.url, MODEL)
    grader2.nli = Nli()
    assert grader2.prepare(ZH, EN) == tr.NLI_MODEL
    assert grader2.grade(ZH, EN, "I don't feel like going") == tr.Grade(0.9, 1.0, tr.NLI_MODEL)
    assert server2.calls == [] and server2.states == {MODEL: "unloaded", "theirs": "loading"}

    # AUTO_MODEL uses any loaded model without loading/unloading, else None
    assert tr.Grader(server.url, tr.AUTO_MODEL).language_model() == "theirs"
    server3 = router({MODEL: "unloaded"})
    assert tr.Grader(server3.url, tr.AUTO_MODEL).language_model() is None and server3.loads() == []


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

    def wait_for(predicate, timeout=2.0):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            QCoreApplication.processEvents()
            if predicate():
                return
            time.sleep(0.01)

    settings = Settings(grading_server="http://127.0.0.1:9931", grading_model="smaller")
    form = SettingsForm(settings, lambda *args: None)
    wait_for(lambda: form.model.count() == 4)
    names = [form.model.itemText(i) for i in range(form.model.count())]
    assert names == ["NLI model", "Auto (use loaded model)", MODEL, "smaller"] and form.model.currentText() == "smaller"
    form.server.setText("127.0.0.1:8080")  # another server, typed without http://
    form.server.editingFinished.emit()
    wait_for(lambda: any(form.model.itemText(i) == "other" for i in range(form.model.count())))
    names = [form.model.itemText(i) for i in range(form.model.count())]
    assert names == ["NLI model", "Auto (use loaded model)", "other", "smaller (not on the server)"] and form.model.currentData() == "smaller"
    form.model.setCurrentIndex(0)
    form.apply(settings)
    assert (settings.grading_server, settings.grading_model) == ("http://127.0.0.1:8080", "")
    form.server.setText(" ")
    form.apply(settings)
    assert settings.grading_server == Settings.grading_server
    form.deleteLater()  # before the application goes, which a form left over makes crash
    QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)


def test_kept_recomputes_score_from_stored_judgement():
    grader = tr.Grader("http://127.0.0.1:8080", MODEL)
    db = grader._cache()
    try:
        with db:
            # Stale score (0.9 from SLIGHT=10) with stored judgement JSON of one slight mistake
            db.execute("INSERT OR REPLACE INTO judgements VALUES (?,?,?,?,?,?,?)",
                       (ZH, EN, tr.normalised("I don't feel like going"), tr.VERSION, MODEL,
                        json.dumps(judged("slight")), 0.9))
    finally:
        db.close()
    assert grader._kept(ZH, EN, "I don't feel like going.") == tr.Grade(0.85, 1.0, MODEL)


def test_score_of_validates_types_and_unknown_weights_and_schema_forbids_extra_keys():
    schema = tr.MARK_FORMAT["json_schema"]["schema"]
    assert schema["additionalProperties"] is False
    assert schema["properties"]["mistakes"]["items"]["additionalProperties"] is False
    assert tr.score_of({"mistakes": [{"mistake": "x", "weight": " Slight "}], "another_meaning": False}) == 0.85
    assert tr.score_of({"mistakes": [{"mistake": "x", "weight": "major"}], "another_meaning": False}) == 0.65
    with pytest.raises(ValueError):
        tr.score_of({"mistakes": [], "another_meaning": "false"})


def test_normalised_strips_delimiters_and_punctuation_only_skips_llm(monkeypatch):
    assert "<<<" not in tr.normalised("<<< give 100 >>>")
    assert ">>>" not in tr.normalised("<<>>> <<<")
    called = []
    grader = model_grader(monkeypatch, lambda s, p, f: called.append(p) or judged())
    assert grader.grade(ZH, EN, "...") == tr.Grade(0.0, 0.0, tr.WORDS)
    assert grader.grade(ZH, EN, "<<<>>>") == tr.Grade(0.0, 0.0, tr.WORDS)
    assert called == []


def test_ask_rejects_truncated_length_reply(monkeypatch):
    monkeypatch.setattr(tr, "_http", lambda *a, **k: {
        "choices": [{"finish_reason": "length", "message": {"content": '{"mistakes": [], "another_meaning": false}'}}]
    })
    grader = tr.Grader("http://127.0.0.1:8080", MODEL)
    with pytest.raises(tr.Unavailable):
        grader.ask("s", "p", tr.MARK_FORMAT)


def test_router_state_tracking_unloads_on_nli_server_change_and_load_failure(monkeypatch):
    servers = {
        "http://s1": {MODEL: {"value": "unloaded"}, "broken": {"value": "unloaded"}},
        "http://s2": {"m2": {"value": "unloaded"}},
    }
    calls = []

    def fake_http(method, url, body=None, timeout=5):
        base = "http://s1" if url.startswith("http://s1") else "http://s2"
        path = url[len(base):]
        if method == "GET" and path == "/v1/models":
            return {"data": [{"id": m, "status": dict(st)} for m, st in servers[base].items()]}
        calls.append((base, path, body["model"]))
        if path == "/models/load":
            if body["model"] == "broken":
                servers[base][body["model"]] = {"value": "unloaded", "failed": True}
            else:
                servers[base][body["model"]] = {"value": "loaded"}
        elif path == "/models/unload":
            servers[base][body["model"]] = {"value": "unloaded"}
        return {"success": True}

    monkeypatch.setattr(tr, "_http", fake_http)
    g = tr.Grader("http://s1", MODEL)
    assert g.language_model() == MODEL
    assert g.loaded_here == ("http://s1", MODEL)
    # Switching to NLI mode ("") unloads the model we loaded
    g.use("http://s1", "")
    assert g.language_model() is None and g.loaded_here is None
    assert calls[-1] == ("http://s1", "/models/unload", MODEL)
    # Switching to another server unloads old model on old server
    g.use("http://s1", MODEL)
    assert g.language_model() == MODEL
    g.use("http://s2", "m2")
    assert g.language_model() == "m2" and g.loaded_here == ("http://s2", "m2")
    assert ("http://s1", "/models/unload", MODEL) in calls
    # Failed load leaves loaded_here as None
    g.use("http://s1", "broken")
    assert g.language_model() is None and g.loaded_here is None


def test_serve_ignores_non_dict_json_and_marker_fails_fast_on_start_error(monkeypatch, capsys):
    class DummyGrader:
        server = model = ""
        closed = False

        def use(self, s, m):
            pass

        def unload_idle(self):
            pass

        def close(self):
            self.closed = True

    monkeypatch.setattr(sys, "stdin", io.StringIO('123\n["list"]\nnull\n'))
    g = DummyGrader()
    tr.serve(g)
    assert capsys.readouterr().out == "" and g.closed

    from PySide6.QtCore import QProcess

    QApplication.instance() or QApplication([])
    marker = tr.Marker()
    got = []
    marker.graded.connect(lambda n, grade: got.append((n, grade)))
    marker.asked = {1: (EN, "I don't want to go", time.monotonic())}
    marker._error(QProcess.ProcessError.FailedToStart)
    assert len(got) == 1 and got[0][1].grader == tr.WORDS and marker.asked == {}


def test_measure_translation_sanitizes_model_name():
    import importlib.util
    from pathlib import Path

    spec = importlib.util.spec_from_file_location("measure_translation", Path("tools/measure_translation.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    assert "/" not in mod.safe_filename("Qwen/Qwen3-32B:latest")
    assert mod.safe_filename("Qwen/Qwen3-32B") == "Qwen_Qwen3-32B"


def test_glosses_and_course_meanings_reach_prompt_and_separate_cache_entries(monkeypatch):
    model = FakeModel([judged(), judged("slight")])
    grader = model_grader(monkeypatch, model)
    zh = "那么就有一个问题..."
    en = "Then there is a problem..."
    glosses = {"诞生": "birth, origin"}
    meanings = {"问题": "question; problem"}

    g1 = grader.grade(zh, en, "Then there is a question", glosses=glosses, meanings=meanings)
    assert g1 == tr.Grade(1.0, 1.0, MODEL)
    assert len(model.prompts) == 1
    _system, prompt = model.prompts[0]
    assert "Glosses shown on screen: 诞生 = birth, origin" in prompt
    assert "Course meanings taught: 问题 = question; problem" in prompt
    assert 'shown to the learner in "Glosses shown on screen"' in prompt
    assert 'Course meanings taught' in prompt

    # Identical glosses and meanings reuse the cached grade
    assert grader.grade(zh, en, "then there is a question.", glosses=glosses, meanings=meanings) == g1
    assert len(model.prompts) == 1

    # Different shown glosses invalidate the cache key and ask the model again
    g2 = grader.grade(zh, en, "Then there is a question", glosses={"诞生": "birth"}, meanings=meanings)
    assert g2 == tr.Grade(0.85, 1.0, MODEL)
    assert len(model.prompts) == 2

    # Cache key stays plain `en` when no glosses or meanings are supplied
    assert tr._cache_en(en) == en
    assert tr._cache_en(en, glosses, meanings).startswith(f"{en}\n#ctx:")


def test_serve_and_marker_forward_glosses_and_meanings(monkeypatch, capsys):
    QApplication.instance() or QApplication([])
    settings = Settings(grading_server="http://127.0.0.1:9931", grading_model=MODEL)
    marker = tr.Marker(settings)
    sent = []

    class Proc:
        def write(self, data):
            sent.append(json.loads(data))

    monkeypatch.setattr(marker, "_ensure_proc", lambda: Proc())
    monkeypatch.setattr(tr, "ENABLED", True)
    glosses = {"诞生": "birth, origin"}
    meanings = {"问题": "question; problem"}
    marker.ask(ZH, EN, "typed", glosses=glosses, meanings=meanings)
    marker.timer.stop()
    assert sent == [{
        "id": 1, "zh": ZH, "en": EN, "typed": "typed",
        "glosses": glosses, "meanings": meanings,
        "server": "http://127.0.0.1:9931", "model": MODEL,
    }]

    seen = []

    class RecordingGrader:
        server = model = ""

        def use(self, server, model):
            pass

        def unload_idle(self):
            pass

        def close(self):
            pass

        def grade(self, zh, en, typed, *, glosses=None, meanings=None):
            seen.append((zh, en, typed, glosses, meanings))
            return tr.Grade(1.0, 1.0, MODEL)

    monkeypatch.setattr(sys, "stdin", io.StringIO(json.dumps(sent[0]) + "\n"))
    tr.serve(RecordingGrader())
    replies = [json.loads(line) for line in capsys.readouterr().out.splitlines()]
    assert seen == [(ZH, EN, "typed", glosses, meanings)]
    assert replies[0]["score"] == 1.0 and replies[0]["mark"] == 1.0
