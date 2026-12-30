"""Fast, offline unit tests for audio.py, listen.py, microphone.py, and tts.py IPC and edge cases."""

from __future__ import annotations

import io
import json
import logging
import os
import time
import wave
from datetime import datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import numpy as np
import pytest
from PySide6.QtCore import QObject, QProcess, QUrl, Signal
from PySide6.QtMultimedia import QAudioFormat, QMediaDevices, QMediaPlayer
from PySide6.QtWidgets import QApplication

from chinese_daily import audio, listen, microphone, speaking, tts


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


class FakeProcess(QObject):
    """Lightweight QProcess stand-in with real Qt signals for offline IPC tests."""

    readyReadStandardOutput = Signal()
    readyReadStandardError = Signal()
    errorOccurred = Signal(object)
    finished = Signal(int, object)

    def __init__(self, running: bool = True, finish_ok: bool = True):
        super().__init__()
        self._running = running
        self._finish_ok = finish_ok
        self.written: list[bytes] = []
        self.stdout_buf = b""
        self.stderr_buf = b""
        self.closed_write = False
        self.killed = False
        self.deleted = False
        self.waits: list[int] = []

    def state(self):
        return QProcess.Running if self._running else QProcess.NotRunning

    def write(self, data: bytes) -> int:
        self.written.append(bytes(data))
        return len(data)

    def readAllStandardOutput(self) -> bytes:
        out, self.stdout_buf = self.stdout_buf, b""
        return out

    def readAllStandardError(self) -> bytes:
        out, self.stderr_buf = self.stderr_buf, b""
        return out

    def closeWriteChannel(self) -> None:
        self.closed_write = True

    def waitForFinished(self, ms: int) -> bool:
        self.waits.append(ms)
        if self._finish_ok:
            self._running = False
            return True
        return False

    def kill(self) -> None:
        self.killed = True
        self._running = False

    def deleteLater(self) -> None:
        self.deleted = True


def _write_wav(path: Path, samples: np.ndarray, rate: int = 16000, channels: int = 1, width: int = 2) -> Path:
    with wave.open(str(path), "wb") as f:
        f.setnchannels(channels)
        f.setsampwidth(width)
        f.setframerate(rate)
        if width == 2:
            pcm = (np.clip(samples, -1.0, 1.0) * 32767).astype("<i2")
        elif width == 4:
            pcm = (np.clip(samples, -1.0, 1.0) * 2147483647).astype("<i4")
        else:
            raise ValueError(width)
        f.writeframes(pcm.tobytes())
    return path


# ======================================================================== audio.py (Speech)
def test_speech_missing_file_never_spawns_tts_and_advances_sequence(app, tmp_path, monkeypatch):
    speech = audio.Speech("zf_001")
    spawned = []
    monkeypatch.setattr(speech, "_ensure_proc", lambda: spawned.append(True) or None)
    played: list[str] = []
    monkeypatch.setattr(speech.player, "play", lambda: played.append(str(Path(speech.player.source().toLocalFile()))))

    missing = str(tmp_path / "missing.wav")
    real = str(_write_wav(tmp_path / "ok.wav", np.zeros(160, dtype=np.float64)))

    assert speech.play("file", missing) is False
    assert spawned == [] and speech.waiting_to_play is None and ("file", missing) in speech.failed

    # Sequence skips missing/failed file and plays the next existing file without spawning TTS
    missing2 = str(tmp_path / "missing2.wav")
    speech.play_all([("file", missing2), ("file", real)])
    assert spawned == [] and played == [real] and speech.sequence == []


def test_speech_sequence_advances_on_end_of_media_and_invalid_media(app, tmp_path, monkeypatch):
    speech = audio.Speech("zf_001")
    a = str(_write_wav(tmp_path / "a.wav", np.zeros(160)))
    b = str(_write_wav(tmp_path / "b.wav", np.zeros(160)))
    c = str(_write_wav(tmp_path / "c.wav", np.zeros(160)))

    played: list[str] = []
    monkeypatch.setattr(speech.player, "play", lambda: played.append(str(Path(speech.player.source().toLocalFile()))))

    speech.play_all([("file", a), ("file", b), ("file", c)])
    assert played == [a] and speech.sequence == [("file", b), ("file", c)]

    # EndOfMedia starts the pause timer, whose timeout plays the next clip
    speech._status(QMediaPlayer.MediaStatus.EndOfMedia)
    assert speech.pause.isActive()
    speech.pause.stop()
    speech._play_next()
    assert played == [a, b] and speech.sequence == [("file", c)]

    # InvalidMedia advances immediately to the next clip
    speech._status(QMediaPlayer.MediaStatus.InvalidMedia)
    assert played == [a, b, c] and speech.sequence == []

    # Final EndOfMedia with no remaining sequence emits finished
    done = []
    speech.finished.connect(lambda: done.append(True))
    speech._status(QMediaPlayer.MediaStatus.EndOfMedia)
    assert done == [True]


def test_speech_clears_waiting_on_already_failed_item(app, tmp_path, monkeypatch):
    speech = audio.Speech("zf_001")
    ok = str(_write_wav(tmp_path / "ok.wav", np.zeros(160)))
    played: list[str] = []
    monkeypatch.setattr(speech.player, "play", lambda: played.append(str(Path(speech.player.source().toLocalFile()))))

    speech.failed.add(("word", "L1-0001"))
    speech.waiting_to_play = ("word", "L1-0001")
    speech.sequence = [("file", ok)]
    assert speech._play("word", "L1-0001") is False
    assert speech.waiting_to_play is None and played == [ok]


def test_speech_set_voice_detaches_signals_and_read_safe_when_proc_none(app):
    speech = audio.Speech("zf_001")
    proc = FakeProcess(running=True, finish_ok=True)
    proc.readyReadStandardOutput.connect(speech._read)
    proc.readyReadStandardError.connect(speech._read_errors)
    proc.errorOccurred.connect(speech._proc_error)
    proc.finished.connect(speech._proc_finished)
    speech.proc = proc
    speech.failed.add(("word", "L1-0001"))
    speech.waiting_to_play = ("word", "L1-0001")

    ready_events = []
    speech.ready.connect(lambda k, r: ready_events.append((k, r)))

    speech.set_voice("zm_009")
    assert speech.voice == "zm_009" and speech.proc is None
    assert speech.failed == set() and speech.waiting_to_play is None
    assert proc.closed_write and proc.deleted and not proc.killed

    # Old process emitting after detachment must not trigger _read or crash
    proc.stdout_buf = b'{"done": "word/L1-0001"}\n'
    proc.readyReadStandardOutput.emit()
    proc.readyReadStandardError.emit()
    assert ready_events == []

    # Direct _read / _read_errors calls when proc is None are safe no-ops
    speech._read()
    speech._read_errors()


def test_speech_proc_error_finished_and_read_json_recovery(app, tmp_path, monkeypatch):
    speech = audio.Speech("zf_001")
    ok = str(_write_wav(tmp_path / "ok.wav", np.zeros(160)))
    played: list[str] = []
    monkeypatch.setattr(speech.player, "play", lambda: played.append(str(Path(speech.player.source().toLocalFile()))))

    # FailedToStart clears pending item and advances sequence
    speech.waiting_to_play = ("word", "L1-0001")
    speech.sequence = [("file", ok)]
    speech._proc_error(QProcess.ProcessError.FailedToStart)
    assert speech.waiting_to_play is None and played == [ok]

    # Unexpected process exit recovers and advances sequence
    played.clear()
    speech.waiting_to_play = ("word", "L1-0002")
    speech.sequence = [("file", ok)]
    speech._proc_finished(1)
    assert speech.waiting_to_play is None and played == [ok]

    # _read ignores malformed / non-dict JSON, handles done and error lines cleanly
    proc = FakeProcess()
    speech.proc = proc
    ready_events = []
    speech.ready.connect(lambda k, r: ready_events.append((k, r)))
    played.clear()
    speech.waiting_to_play = ("word", "L1-0003")
    speech.sequence = [("file", ok)]
    proc.stdout_buf = (
        b"not json\n123\nnull\n"
        b'{"error": "word/L1-0003", "message": "synth failed"}\n'
        b'{"done": "word/L1-0004"}\n'
    )
    speech._read()
    assert ("word", "L1-0003") in speech.failed and speech.waiting_to_play is None
    assert played == [ok] and ready_events == [("word", "L1-0004")]


def test_speech_stop_clears_source_and_shutdown_kills_stuck_proc(app, tmp_path, monkeypatch):
    speech = audio.Speech("zf_001")
    wav = str(_write_wav(tmp_path / "clip.wav", np.zeros(160)))
    monkeypatch.setattr(speech.player, "play", lambda: None)

    assert speech.play("file", wav) is True
    assert not speech.player.source().isEmpty()
    speech.sequence = [("file", wav)]
    speech.pause.start()
    speech.stop()
    assert speech.player.source() == QUrl() and speech.player.source().isEmpty()
    assert speech.waiting_to_play is None and speech.sequence == [] and not speech.pause.isActive()

    # Stuck process gets killed during shutdown
    stuck = FakeProcess(running=True, finish_ok=False)
    stuck.readyReadStandardOutput.connect(speech._read)
    stuck.readyReadStandardError.connect(speech._read_errors)
    stuck.errorOccurred.connect(speech._proc_error)
    stuck.finished.connect(speech._proc_finished)
    speech.proc = stuck
    speech.waiting_to_play = ("word", "L1-0001")
    speech.shutdown()
    assert speech.proc is None and speech.waiting_to_play is None
    assert stuck.closed_write and stuck.killed and stuck.deleted and stuck.waits == [3000, 1000]


def test_speech_audio_outputs_changed_hotplug(app, monkeypatch):
    speech = audio.Speech("zf_001")
    set_devices = []
    monkeypatch.setattr(speech.output, "setDevice", lambda d: set_devices.append(d))

    dev_default = SimpleNamespace(id=lambda: b"sink-default", description=lambda: "Default")
    dev_alt = SimpleNamespace(id=lambda: b"sink-usb", description=lambda: "USB DAC")
    monkeypatch.setattr(QMediaDevices, "defaultAudioOutput", staticmethod(lambda: dev_default))
    monkeypatch.setattr(QMediaDevices, "audioOutputs", staticmethod(lambda: [dev_default, dev_alt]))

    # Default output follows defaultAudioOutput on hotplug
    speech._output_name = ""
    speech._on_outputs_changed()
    assert set_devices[-1] is dev_default

    # Explicit output re-binds when matching sink appears, ignores if absent
    speech._output_name = "sink-usb"
    speech._on_outputs_changed()
    assert set_devices[-1] is dev_alt

    count = len(set_devices)
    speech._output_name = "sink-missing"
    speech._on_outputs_changed()
    assert len(set_devices) == count


# ======================================================================== listen.py
def test_listen_read_wav_mono_stereo_32bit_and_truncated(tmp_path):
    # Valid 16-bit mono
    mono_src = np.array([0.0, 0.5, -0.5, 0.25], dtype=np.float64)
    mono_wav = _write_wav(tmp_path / "mono.wav", mono_src, rate=16000, channels=1, width=2)
    data, rate = listen.read_wav(mono_wav)
    assert rate == 16000 and np.allclose(data, mono_src, atol=1e-4)

    # Valid 16-bit stereo averaged to mono
    stereo = np.column_stack([np.full(10, 0.6), np.full(10, -0.2)])
    stereo_wav = _write_wav(tmp_path / "stereo.wav", stereo, rate=24000, channels=2, width=2)
    sdata, srate = listen.read_wav(stereo_wav)
    assert srate == 24000 and len(sdata) == 10 and np.allclose(sdata, 0.2, atol=1e-4)

    # Valid 32-bit mono
    w32 = _write_wav(tmp_path / "w32.wav", np.array([0.5, -0.25]), rate=16000, channels=1, width=4)
    d32, r32 = listen.read_wav(w32)
    assert r32 == 16000 and np.allclose(d32, [0.5, -0.25], atol=1e-5)

    # Truncated stereo 16-bit WAV drops incomplete trailing frame without crashing
    trunc = _write_wav(tmp_path / "trunc.wav", np.zeros((10, 2)), rate=16000, channels=2, width=2)
    trunc.write_bytes(trunc.read_bytes()[:-1])
    tdata, trate = listen.read_wav(trunc)
    assert trate == 16000 and len(tdata) == 9

    # Header-only (0 complete frames) returns empty array
    empty = _write_wav(tmp_path / "empty.wav", np.zeros(0), rate=16000, channels=1, width=2)
    edata, erate = listen.read_wav(empty)
    assert erate == 16000 and len(edata) == 0


def test_listen_resample_edge_cases():
    x = np.linspace(-0.5, 0.5, 200, dtype=np.float64)
    assert listen.resample(x, 16000, 16000) is x
    assert len(listen.resample(np.zeros(0), 48000, 16000)) == 0

    # Short audio (< 97 samples) must downsample cleanly without inflating length
    for n in (1, 5, 20, 60):
        out = listen.resample(np.ones(n, dtype=np.float64) * 0.4, 48000, 16000)
        assert len(out) <= max(1, (n + 2) // 3) and np.all(np.isfinite(out))

    # Normal downsampling and upsampling
    down = listen.resample(np.ones(480, dtype=np.float64) * 0.3, 48000, 16000)
    assert abs(len(down) - 160) <= 1 and np.allclose(down[10:-10], 0.3, atol=1e-2)
    up = listen.resample(np.linspace(0.0, 1.0, 80), 8000, 16000)
    assert len(up) == 160


def test_listen_serve_json_protocol_hanzi_and_errors(tmp_path, monkeypatch, capsys):
    wav = _write_wav(tmp_path / "clip.wav", np.ones(3200, dtype=np.float64) * 0.2, rate=16000)
    calls = []

    class FakeListener:
        device = "cpu"

        def hear(self, audio_arr, rate, pinyin, hanzi=""):
            calls.append((len(audio_arr), rate, pinyin, hanzi))
            return speaking.Heard(pinyin, [], True)

    requests = "\n".join([
        "{malformed json",
        "123",
        "null",
        json.dumps({"id": 1, "wav": str(wav), "pinyin": "yīyuè", "hanzi": "一月"}),
        json.dumps({"id": 2, "wav": str(tmp_path / "missing.wav"), "pinyin": "nǐ"}),
        json.dumps({"id": 3, "wav": str(wav), "pinyin": "hǎo"}),
    ]) + "\n"

    monkeypatch.setattr(listen.sys, "stdin", io.StringIO(requests))
    listen.serve(FakeListener)

    lines = [json.loads(line) for line in capsys.readouterr().out.splitlines()]
    assert lines[0] == {"ready": True, "device": "cpu"}
    assert lines[1]["id"] == 1 and lines[1]["heard"]["pinyin"] == "yīyuè"
    assert lines[2]["id"] == 2 and "error" in lines[2]
    assert lines[3]["id"] == 3 and lines[3]["heard"]["pinyin"] == "hǎo"
    assert calls == [(3200, 16000, "yīyuè", "一月"), (3200, 16000, "hǎo", "")]


# ======================================================================== microphone.py
def test_hearing_ipc_hanzi_deferred_logging_reset_timeouts_and_errors(app, tmp_path, monkeypatch):
    monkeypatch.setattr(microphone, "SPEECH_DIR", tmp_path / "speech")
    monkeypatch.setattr(microphone, "SPEECH_LOG", tmp_path / "speech.jsonl")

    proc = FakeProcess()
    ear = microphone.Hearing()
    monkeypatch.setattr(ear, "_ensure_proc", lambda: proc)
    ear.proc = proc

    ready_hits, heard_hits, failed_hits = [], [], []
    ear.ready.connect(lambda: ready_hits.append(True))
    ear.heard.connect(lambda n, h: heard_hits.append((n, h)))
    ear.failed.connect(lambda n, msg: failed_hits.append((n, msg)))

    samples = np.ones(1600, dtype=np.float64) * 0.1
    n1 = ear.ask(samples, "yīyuè", word_id="L1-0001", hanzi="一月")
    assert ear.asked[n1]["hanzi"] == "一月"
    sent1 = json.loads(proc.written[-1])
    assert sent1["id"] == n1 and sent1["pinyin"] == "yīyuè" and sent1["hanzi"] == "一月"
    assert Path(sent1["wav"]).exists()

    # Split stdout reply across two chunks (tests line buffering + ready signal + immediate logging)
    payload = (
        json.dumps({"ready": True}) + "\n"
        + "not json\n123\n"
        + json.dumps({"id": n1, "heard": speaking.Heard("yīyuè", [], True).to_json()}) + "\n"
    ).encode()
    proc.stdout_buf = payload[:8]
    ear._read()
    assert not ear.is_ready and heard_hits == []
    proc.stdout_buf = payload[8:]
    ear._read()
    assert ear.is_ready and ready_hits == [True]
    assert len(heard_hits) == 1 and heard_hits[0][0] == n1 and heard_hits[0][1].pinyin == "yīyuè"
    assert len((tmp_path / "speech.jsonl").read_text(encoding="utf-8").splitlines()) == 1

    # Deferred logging (log=False) with same_as shares WAV; log_answer logs chosen & drops others
    a = ear.ask(samples, "dǎo", word_id="W1", log=False, hanzi="倒")
    b = ear.ask(samples, "dào", word_id="W2", same_as=a, log=False, hanzi="倒")
    assert ear.asked[a]["wav"] == ear.asked[b]["wav"]
    proc.stdout_buf = (
        json.dumps({"id": a, "heard": speaking.Heard("dǎo", [], True).to_json()}) + "\n"
        + json.dumps({"id": b, "heard": speaking.Heard("dào", [], True).to_json()}) + "\n"
    ).encode()
    ear._read()
    assert set(ear.unlogged) == {a, b}
    assert len((tmp_path / "speech.jsonl").read_text(encoding="utf-8").splitlines()) == 1
    ear.log_answer(b, [a])
    assert ear.unlogged == {}
    entries = [json.loads(ln) for ln in (tmp_path / "speech.jsonl").read_text(encoding="utf-8").splitlines()]
    assert len(entries) == 2 and entries[-1]["word"] == "W2" and entries[-1]["pinyin"] == "dào"

    # reset() clears any unlogged entries
    c = ear.ask(samples, "mā", word_id="W3", log=False)
    proc.stdout_buf = (json.dumps({"id": c, "heard": speaking.Heard("mā", [], True).to_json()}) + "\n").encode()
    ear._read()
    assert c in ear.unlogged
    ear.reset()
    assert ear.unlogged == {}

    # Request timeout emits failed and clears asked
    t_req = ear.ask(samples, "mǎ", word_id="W4")
    ear.asked[t_req]["sent"] = time.monotonic() - microphone.HEAR_TIMEOUT - 1
    ear._check_timeouts()
    assert failed_hits[-1][0] == t_req and not ear.asked and not ear.timer.isActive()

    # errorOccurred (FailedToStart) emits failed and resets readiness
    e_req = ear.ask(samples, "mà", word_id="W5")
    ear._error(QProcess.ProcessError.FailedToStart)
    assert failed_hits[-1][0] == e_req and not ear.is_ready and not ear.asked

    # _finished emits failed for pending requests
    f_req = ear.ask(samples, "má", word_id="W6")
    ear._finished()
    assert failed_hits[-1][0] == f_req and not ear.asked


def test_save_wav_atomic_and_prune(tmp_path):
    target = tmp_path / "nested" / "clip.wav"
    microphone.save_wav(target, np.array([-2.0, -0.5, 0.0, 0.5, 2.0]))
    assert target.exists()
    assert list(target.parent.glob(".*.tmp.wav")) == []
    data, rate = listen.read_wav(target)
    assert rate == microphone.RATE and len(data) == 5
    assert data[0] < -0.99 and data[-1] > 0.99

    # Prune deletes old YYYY-MM-DD folders and preserves recent and non-date folders
    folder = tmp_path / "speech_days"
    old_day = (datetime.now() - timedelta(days=40)).strftime("%Y-%m-%d")
    new_day = (datetime.now() - timedelta(days=2)).strftime("%Y-%m-%d")
    for name in (old_day, new_day, "notes"):
        d = folder / name
        d.mkdir(parents=True)
        (d / "a.wav").write_bytes(b"data")
    microphone.prune(folder, days=30)
    assert not (folder / old_day).exists()
    assert (folder / new_day / "a.wav").exists()
    assert (folder / "notes" / "a.wav").exists()


def test_microphone_decode_pcm_formats_and_odd_byte_remainder_buffering(app):
    # Int16, Int32, Float, UInt8, and unknown format
    for sfmt, raw_arr, expected in (
        (QAudioFormat.SampleFormat.Int16, np.array([16384, -16384], dtype="<i2"), [0.5, -0.5]),
        (QAudioFormat.SampleFormat.Int32, np.array([1073741824, -1073741824], dtype="<i4"), [0.5, -0.5]),
        (QAudioFormat.SampleFormat.Float, np.array([0.25, -0.75], dtype="<f4"), [0.25, -0.75]),
        (QAudioFormat.SampleFormat.UInt8, np.array([192, 64], dtype="u1"), [0.5, -0.5]),
    ):
        fmt = QAudioFormat()
        fmt.setSampleRate(microphone.RATE)
        fmt.setChannelCount(1)
        fmt.setSampleFormat(sfmt)
        out, rem = microphone._decode_pcm(raw_arr.tobytes(), fmt)
        assert rem == b"" and np.allclose(out, expected, atol=1e-4)

    bad_fmt = QAudioFormat()
    out_bad, rem_bad = microphone._decode_pcm(b"\x01\x02", bad_fmt)
    assert len(out_bad) == 0 and rem_bad == b""

    # Microphone._read buffers trailing odd bytes across chunks in _remainder
    mic = microphone.Microphone()
    fmt = QAudioFormat()
    fmt.setSampleRate(microphone.RATE)
    fmt.setChannelCount(1)
    fmt.setSampleFormat(QAudioFormat.SampleFormat.Int16)
    mic._fmt = fmt

    full_ints = np.arange(1, 321, dtype="<i2") * 50  # 320 samples = 2 full blocks (640 bytes)
    raw = full_ints.tobytes()
    chunks = [raw[:1], raw[1:3], raw[3:321], raw[321:]]  # intentionally split mid-sample!

    class FakeIO:
        def __init__(self, parts):
            self.parts = list(parts)

        def readAll(self):
            return self.parts.pop(0) if self.parts else b""

    fed = []
    orig_feed = mic.cutter.feed
    mic.cutter.feed = lambda s: (fed.append(s.copy()), orig_feed(s))[1]
    mic.io = FakeIO(chunks)

    mic._read()  # 1 byte -> buffered in _remainder, nothing decoded
    assert mic._remainder == raw[:1] and fed == []
    mic._read()  # +2 bytes = 3 bytes -> 1 sample decoded, 1 byte left in _remainder
    assert len(mic._remainder) == 1 and len(fed[-1]) == 1
    mic._read()  # +318 bytes = 319 bytes -> 159 samples decoded, 1 byte left
    assert len(mic._remainder) == 1 and len(fed[-1]) == 159
    mic._read()  # +319 bytes = 320 bytes -> 160 samples decoded, 0 bytes left
    assert mic._remainder == b"" and len(fed[-1]) == 160
    assert np.allclose(np.concatenate(fed) * 32768.0, full_ints, atol=1e-6)


# ======================================================================== tts.py
def test_tts_forced_words_restores_pypinyin_and_jieba_even_on_error():
    import jieba
    from pypinyin import Style, lazy_pinyin, load_phrases_dict
    from pypinyin.constants import PHRASES_DICT

    jieba.setLogLevel(logging.WARNING)
    speaker = tts.Speaker.__new__(tts.Speaker)
    speaker.jieba = jieba
    speaker.load_phrases_dict = load_phrases_dict
    jieba.dt.check_initialized()

    sentence = "我还没有吃饭"
    before_sentence = lazy_pinyin(sentence, style=Style.TONE3)
    assert before_sentence[1] == "hai2"
    before_huan_phrase = PHRASES_DICT.get("还")
    before_huan_freq = jieba.dt.FREQ.get("还")
    before_total = jieba.dt.total

    # Force 还 -> huán, verify inside block, then verify full restoration afterwards
    with speaker._forced_words([("还", ["huán"])]):
        assert lazy_pinyin("还", style=Style.TONE3) == ["huan2"]

    assert lazy_pinyin(sentence, style=Style.TONE3) == before_sentence
    assert PHRASES_DICT.get("还") == before_huan_phrase
    assert jieba.dt.FREQ.get("还") == before_huan_freq
    assert jieba.dt.total == before_total

    # Restoration also holds when an exception occurs inside the block
    rare = "测试还原词乙"
    with pytest.raises(RuntimeError):
        with speaker._forced_words([("还", ["huán"]), (rare, ["cè", "shì", "huán", "yuán", "cí", "yǐ"])]):
            raise RuntimeError("boom")
    assert lazy_pinyin(sentence, style=Style.TONE3) == before_sentence
    assert rare not in PHRASES_DICT and rare not in jieba.dt.FREQ and jieba.dt.total == before_total


def test_tts_speak_word_empty_and_degenerate_guards(monkeypatch):
    speaker = tts.Speaker.__new__(tts.Speaker)
    fallback_sentinel = np.array([0.123], dtype=np.float32)
    fallbacks = []
    monkeypatch.setattr(speaker, "_speak", lambda text, speed: (fallbacks.append((text, speed)), fallback_sentinel)[1])

    # 1. Empty results -> fallback
    monkeypatch.setattr(speaker, "_run_pipeline", lambda text, speed: [])
    assert speaker._speak_word("好") is fallback_sentinel

    # 2. audio is None -> fallback
    monkeypatch.setattr(speaker, "_run_pipeline", lambda text, speed: [SimpleNamespace(audio=None, pred_dur=None, phonemes="a:b")])
    assert speaker._speak_word("好") is fallback_sentinel

    # 3. Empty audio array -> fallback
    monkeypatch.setattr(speaker, "_run_pipeline",
                        lambda text, speed: [SimpleNamespace(audio=np.zeros(0), pred_dur=np.ones(4), phonemes="a:b")])
    assert speaker._speak_word("好") is fallback_sentinel

    # 4. Missing colon in phonemes or pred_dur is None -> fallback
    monkeypatch.setattr(speaker, "_run_pipeline",
                        lambda text, speed: [SimpleNamespace(audio=np.ones(1000), pred_dur=None, phonemes="a:b")])
    assert speaker._speak_word("好") is fallback_sentinel
    monkeypatch.setattr(speaker, "_run_pipeline",
                        lambda text, speed: [SimpleNamespace(audio=np.ones(1000), pred_dur=np.ones(4), phonemes="abc")])
    assert speaker._speak_word("好") is fallback_sentinel

    # 5. Non-positive pred_dur sum -> fallback
    monkeypatch.setattr(speaker, "_run_pipeline",
                        lambda text, speed: [SimpleNamespace(audio=np.ones(1000), pred_dur=np.zeros(5), phonemes="ab:cd")])
    assert speaker._speak_word("好") is fallback_sentinel

    # 6. Degenerate slice (a >= b) -> fallback
    monkeypatch.setattr(speaker, "_run_pipeline",
                        lambda text, speed: [SimpleNamespace(audio=np.ones(24000),
                                                             pred_dur=np.array([1.0, 1.0, 100.0, -90.0, 1.0]),
                                                             phonemes="a:b.")])
    assert speaker._speak_word("好") is fallback_sentinel
    assert len(fallbacks) == 7

    # 7. Normal valid carrier cut succeeds without calling fallback
    count_before = len(fallbacks)
    valid_audio = np.arange(24000, dtype=np.float32)
    # phonemes = "ab:cd.", len=6 -> pred_dur has 8 entries (start token + 6 phonemes + end token)
    monkeypatch.setattr(speaker, "_run_pipeline",
                        lambda text, speed: [SimpleNamespace(audio=valid_audio,
                                                             pred_dur=np.array([1, 2, 2, 2, 3, 3, 2, 1], dtype=np.float32),
                                                             phonemes="ab:cd.")])
    sliced = speaker._speak_word("好")
    assert len(fallbacks) == count_before and 0 < len(sliced) < len(valid_audio)


def test_tts_serve_handles_non_dict_and_malformed_json(tmp_path, monkeypatch, capsys):
    closed = []
    made = []

    class FakeSpeaker:
        def make(self, kind, ref):
            made.append((kind, ref))
            if ref == "BAD":
                raise KeyError(ref)
            return tmp_path / f"{kind}-{ref}.ogg"

        def close(self):
            closed.append(True)

    requests = "\n".join([
        "{bad json",
        "123",
        "null",
        '["word", "L1-0001"]',
        '{"kind": "word"}',  # missing ref
        json.dumps({"kind": "word", "ref": "L1-0001"}),
        json.dumps({"kind": "word", "ref": "BAD"}),
        json.dumps({"kind": "tone", "ref": 3, "urgent": True}),
    ]) + "\n"

    monkeypatch.setattr(tts.sys, "stdin", io.StringIO(requests))
    tts.serve(FakeSpeaker)

    lines = [json.loads(line) for line in capsys.readouterr().out.splitlines()]
    assert lines[0] == {"ready": True}
    assert any(m.get("done") == "word/L1-0001" for m in lines)
    assert any(m.get("done") == "tone/3" for m in lines)
    assert any(m.get("error") == "word/BAD" for m in lines)
    assert closed == [True]


def test_listener_and_speaker_fall_back_to_cpu_on_cuda_runtime_oom():
    import contextlib

    class FakeOOM(RuntimeError):
        pass

    class FakeTensor:
        def __init__(self, arr, device="cpu"):
            self.arr = np.asarray(arr, dtype=np.float32)
            self.device = device

        def __getitem__(self, item):
            return FakeTensor(self.arr[item], self.device)

        def float(self):
            return self

        def cpu(self):
            return self

        def numpy(self):
            return self.arr

    class FakeTorch:
        float32 = "float32"

        class cuda:
            OutOfMemoryError = FakeOOM

            @staticmethod
            def is_available():
                return True

            @staticmethod
            def empty_cache():
                raise RuntimeError("CUDA error: out of memory")

        @staticmethod
        def inference_mode():
            return contextlib.nullcontext()

        @staticmethod
        def tensor(arr, dtype=None, device="cpu"):
            return FakeTensor(arr, device)

        @staticmethod
        def log_softmax(t, dim=-1):
            return t

    # Listener: raw CUDA RuntimeError during inference falls back to CPU even when model.to('cpu') fails
    reloaded = []

    class BrokenGpuModel:
        def __call__(self, x):
            raise RuntimeError("CUDA error: out of memory\nSearch for `cudaErrorMemoryAllocation'")

        def to(self, dev):
            raise RuntimeError("CUDA error: out of memory")

    class CpuModel:
        def __call__(self, x):
            assert x.device == "cpu"
            return SimpleNamespace(logits=FakeTensor(np.zeros((1, 4, 3)), "cpu"))

        def to(self, dev):
            return self

        def eval(self):
            return self

    class FakeModelCls:
        @staticmethod
        def from_pretrained(repo_id):
            reloaded.append(repo_id)
            return CpuModel()

    listener = listen.Listener.__new__(listen.Listener)
    listener.torch = FakeTorch
    listener.repo_id = "fake/repo"
    listener._model_cls = FakeModelCls
    listener.device = "cuda"
    listener.model = BrokenGpuModel()
    out = listener.frames(np.ones(320, dtype=np.float64))
    assert listener.device == "cpu" and reloaded == ["fake/repo"] and out.shape == (4, 3)

    # Non-OOM RuntimeError is not swallowed
    assert not listen._is_cuda_oom(RuntimeError("shape mismatch"), FakeTorch)
    assert listen._is_cuda_oom(RuntimeError("CUDA error: out of memory"), FakeTorch)

    # Speaker: raw CUDA RuntimeError during synthesis falls back to CPU and retries
    speaker = tts.Speaker.__new__(tts.Speaker)
    speaker.torch = FakeTorch
    speaker.voice = "zf_001"
    speaker.device = "cuda"
    speaker.model = BrokenGpuModel()
    speaker._kmodel_cls = lambda repo_id: CpuModel()
    speaker._kpipeline_cls = lambda **kw: (lambda text, voice, speed: ["ok"])
    speaker.pipeline = lambda text, voice, speed: (_ for _ in ()).throw(RuntimeError("CUBLAS_STATUS_ALLOC_FAILED"))
    assert speaker._run_pipeline("你好", 1.0) == ["ok"]
    assert speaker.device == "cpu"


def test_speech_player_error_emits_finished_and_advances_sequence(app, tmp_path, monkeypatch):
    from PySide6.QtMultimedia import QMediaPlayer

    s = audio.Speech("zf_001")
    finished = []
    s.finished.connect(lambda: finished.append(True))

    # NoError is ignored
    s._player_error(QMediaPlayer.Error.NoError, "")
    assert finished == []

    # Playback error with empty sequence emits finished so mic resume is not stuck
    s._player_error(QMediaPlayer.Error.ResourceError, "decode failed")
    assert finished == [True]

    # Playback error mid-sequence advances to the next clip instead of stalling
    played = []
    monkeypatch.setattr(s, "_play", lambda kind, ref: played.append((kind, ref)) or True)
    s.sequence = [("word", "L1-0002")]
    s._player_error(QMediaPlayer.Error.FormatError, "bad format")
    assert played == [("word", "L1-0002")] and s.sequence == []


def test_speech_prefers_verified_word_clips_cycles_voices_and_skips_tts(app, tmp_path, monkeypatch):
    from chinese_daily import hearing
    from chinese_daily.settings import Settings
    from chinese_daily.store import Store

    # Write 3 verified clips (1 human + 2 cloned) for L1-0024 (比)
    hearing.FOLDER.mkdir(parents=True, exist_ok=True)
    clips = []
    created = {}
    for voice in ("recorded-CanonNi", "cloned-Jouketou", "cloned-Vickylin77amis"):
        rel = f"{voice}/L1-0024.ogg"
        p = hearing.FOLDER / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        _write_wav(p, np.zeros(160))
        created[voice] = str(p)
        clips.append({"word_id": "L1-0024", "hanzi": "比", "pinyin": "bǐ", "voice": voice, "file": rel})
    hearing.INDEX.write_text(json.dumps({"voices": {}, "clips": clips}), encoding="utf-8")

    # Also write a Kokoro TTS clip at the fallback location to verify prefer_verified=False preview
    monkeypatch.setattr(tts, "AUDIO_DIR", tmp_path / "audio")
    tts_clip = tts.audio_path("word", "L1-0024", "zf_001")
    tts_clip.parent.mkdir(parents=True, exist_ok=True)
    _write_wav(tts_clip, np.zeros(160))

    speech = audio.Speech("zf_001")
    spawned = []
    monkeypatch.setattr(speech, "_ensure_proc", lambda: spawned.append(True) or None)
    played: list[str] = []
    monkeypatch.setattr(speech.player, "play", lambda: played.append(str(Path(speech.player.source().toLocalFile()))))

    assert speech.has("word", "L1-0024") is True
    assert speech.path("word", "L1-0024") == created["recorded-CanonNi"]

    # Repeated plays cycle through human recording first, then cloned voices, then wrap around
    for _ in range(4):
        assert speech.play("word", "L1-0024") is True
    assert played == [
        created["recorded-CanonNi"],
        created["cloned-Jouketou"],
        created["cloned-Vickylin77amis"],
        created["recorded-CanonNi"],
    ]
    assert spawned == []

    # request() does not spawn Kokoro for a word with verified clips
    speech.request("word", "L1-0024")
    assert spawned == []

    # prefer_verified=False (Settings voice preview) plays the Kokoro TTS clip instead
    played.clear()
    assert speech.play("word", "L1-0024", prefer_verified=False) is True
    assert played == [str(tts_clip)]

    # tts.prefetch_list skips words that already have verified clips
    store = Store(progress_path=tmp_path / "p.sqlite")
    store.learn("L1-0024", store.study_day() - timedelta(days=5))
    queued = tts.prefetch_list(Settings(new_per_day=0), upcoming=0, store=store)
    assert ("word", "L1-0024") not in queued

    # human_only=True plays only recorded-* clips and never falls back to cloned or Kokoro TTS
    played.clear()
    finished = []
    speech.finished.connect(lambda: finished.append(True))
    assert speech.has_human("word", "L1-0024") is True
    assert speech.play("word", "L1-0024", human_only=True) is True
    assert played == [created["recorded-CanonNi"]]
    # Word with only a Kokoro TTS file (and no recorded-* clip) is refused under human_only=True
    tts_only = tts.audio_path("word", "L2-0115", "zf_001")
    tts_only.parent.mkdir(parents=True, exist_ok=True)
    _write_wav(tts_only, np.zeros(160))
    played.clear()
    assert speech.has_human("word", "L2-0115") is False
    speech.request("word", "L2-0115", human_only=True)
    assert spawned == []
    assert speech.play("word", "L2-0115", human_only=True) is False
    assert played == [] and spawned == [] and finished == [True]

