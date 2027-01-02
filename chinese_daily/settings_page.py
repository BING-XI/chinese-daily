"""The settings page's form (LessonWindow.render_settings), and the names of the tests that the
home and done pages switch on and off (LessonWindow._test_toggles)."""

from __future__ import annotations

import html
import logging
import re
import subprocess
import threading
from typing import Callable

from PySide6.QtCore import QEvent, Qt, Signal
from PySide6.QtGui import QGuiApplication
from PySide6.QtMultimedia import QMediaDevices
from PySide6.QtWidgets import QComboBox, QGridLayout, QHBoxLayout, QLineEdit, QProgressBar, QPushButton, QSlider, QVBoxLayout, QWidget

from . import autostart
from . import hearing as hr
from . import news
from . import theme as t
from . import translation
from .audio import outputs
from .microphone import Microphone, inputs
from .settings import Settings
from .widgets import SingleLineEdit

VOICES = [
    ("zf_001", "Female voice 1"),
    ("zf_002", "Female voice 2"),
    ("zf_003", "Female voice 3"),
    ("zm_009", "Male voice 1"),
    ("zm_010", "Male voice 2"),
    ("zm_011", "Male voice 3"),
]
WORD_ACCENTS = [
    ("human", "Real human recordings"),
    ("northeastern", "Northeastern / Harbin Putonghua"),
    ("", "Mixed Standard Mandarin"),
]

FONTS = [
    ("Noto Serif CJK SC", "Serif"),
    ("Noto Sans CJK SC", "Sans serif"),
]

PAD_STYLES = [  # the writing pad's printed characters (Settings.pad_style)
    ("font", "Same as Font"),
    ("brush", "Brush"),
]

AUTOPLAY = [
    ("play_new_words", "New words"),
    ("play_writing_tests", "Writing tests"),
    ("play_answers", "Answers to tests"),
    ("play_sentences", "Sentences and poems"),
]

TESTED = [
    ("drawing", "Characters"),  # writing them on the pen display
    ("test_pinyin", "Pinyin"),
    ("test_tones", "Tones"),
    ("test_meaning", "Meaning"),
    ("speech", "Speech"),  # saying the words into the microphone
]
READING = ("test_meaning", "test_pinyin")  # what a reading test asks for: at least one stays on

_TIME_RE = re.compile(r"^(\d{1,2}):(\d{2})$")


def parse_reminder_times(text: str) -> tuple[list[str], list[str]]:
    """Parse reminder times as sorted HH:MM strings (00:00–23:59) and list any invalid tokens."""
    tokens = [tok for tok in re.split(r"[\s,;]+", text.strip()) if tok and tok.lower() != "and"]
    valid: list[str] = []
    invalid: list[str] = []
    for tok in tokens:
        m = _TIME_RE.match(tok)
        if m:
            h, minute = int(m.group(1)), int(m.group(2))
            if 0 <= h <= 23 and 0 <= minute <= 59:
                valid.append(f"{h:02d}:{minute:02d}")
                continue
        invalid.append(tok)
    return sorted(set(valid)), invalid


def parse_feed_urls(text: str) -> tuple[list[str], list[str]]:
    """Parse comma-separated RSS feed URLs and return (valid_http_urls, invalid_tokens)."""
    valid: list[str] = []
    invalid: list[str] = []
    for raw in text.split(","):
        tok = raw.strip()
        if not tok:
            continue
        if tok.startswith(("http://", "https://")) and len(tok) > 10 and " " not in tok:
            valid.append(tok)
        else:
            invalid.append(tok)
    return valid, invalid


class SettingsForm(QWidget):
    """Every setting but the tests, changed here and kept by `apply`. `preview(voice, output,
    volume)` plays a sample with the sound settings as they stand on the form."""

    _models_loaded = Signal(int, list)

    def __init__(self, settings: Settings, preview: Callable[[str, str, int], None], font_size: float = 11):
        super().__init__()
        self.preview = preview
        self.font_size = font_size
        self._fetch_seq = 0
        self._test_mic: Microphone | None = None
        self._models_loaded.connect(self._on_models_loaded)
        self.destroyed.connect(self._stop_mic_test)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(10)

        grid = self._section(lay, "Rounds", first=True)
        self.words = t.Stepper(1, 200, settings.words_per_day, font_size)
        self._row(grid, "Words in a round", self.words)
        self.new = t.Stepper(0, 50, settings.new_per_day, font_size)
        self._row(grid, "New words per day", self.new)
        self.sentences = t.Stepper(0, 50, settings.sentences_per_day, font_size)
        self._row(grid, "Sentences to read per day", self.sentences)
        self.day_start = t.Stepper(0, 23, settings.day_starts_hour, font_size)
        self._row(grid, "Study day starts (hour)", self.day_start)
        self.news_in_rounds = t.toggle("Include fetched news in daily sentences", settings.news_in_rounds)
        self._row(grid, "News reading", self.news_in_rounds)
        self.news_feeds = SingleLineEdit(", ".join(settings.news_feeds))
        self.news_feeds.setObjectName("field")
        self.news_feeds.setFont(t.font(font_size))
        self.news_feeds.setPlaceholderText("Comma-separated RSS feed URLs (blank = defaults)")
        self.news_feeds.setMinimumWidth(260)
        self.news_feeds.installEventFilter(self)
        self.news_feeds.textChanged.connect(self._validate_feeds)
        self._row(grid, "News RSS feeds", self.news_feeds)
        self.feeds_warning = t.label("", 9.5, t.ACCENT)
        self.feeds_warning.hide()
        grid.addWidget(self.feeds_warning, grid.rowCount(), 1)

        grid = self._section(lay, "Display")
        self.font = self._combo(FONTS, settings.hanzi_font)
        self._row(grid, "Font", self.font)
        self.pad_style = self._combo(PAD_STYLES, settings.pad_style)
        self._row(grid, "Writing pad", self.pad_style)
        screens = [("", "Auto-detect")]
        for sc in QGuiApplication.screens():
            desc = " ".join(x for x in (sc.manufacturer(), sc.model()) if x).strip()
            label_s = f"{sc.name()} ({desc})" if desc else sc.name()
            screens.append((sc.name(), label_s))
        self.pen_display = self._combo(screens, settings.pen_display, "not connected")
        self._row(grid, "Pen display", self.pen_display)

        grid = self._section(lay, "Sound")
        self.voice = self._combo(VOICES, settings.voice)
        self._row(grid, "Sentence voice (TTS)", self.voice)
        self.word_accent = self._combo(WORD_ACCENTS, settings.word_accent)
        if hr.has_accent_variants():
            self._row(grid, "Word accent", self.word_accent)
        else:
            self.word_accent.hide()
        self.output = self._combo([("", "System default"), *((n, d) for n, d in outputs())],
                                  settings.audio_output)
        self._row(grid, "Output", self.output)
        self.microphone = self._combo([("", "System default"), *((n, d) for n, d in inputs())],
                                      settings.microphone)
        self.microphone.currentIndexChanged.connect(self._restart_mic_test_if_active)
        self._row(grid, "Microphone", self.microphone)
        mic_row = QHBoxLayout()
        mic_row.setSpacing(10)
        self.mic_meter = QProgressBar()
        self.mic_meter.setRange(0, 100)
        self.mic_meter.setValue(0)
        self.mic_meter.setTextVisible(False)
        self.mic_meter.setFixedHeight(8)
        self.mic_meter.setMinimumWidth(140)
        self.mic_test_btn = t.toggle("Test mic", False)
        self.mic_test_btn.clicked.connect(self._toggle_mic_test)
        mic_row.addWidget(self.mic_meter, 1, Qt.AlignVCenter)
        mic_row.addWidget(self.mic_test_btn)
        self._row(grid, "Mic level", mic_row)
        self._media_devices = QMediaDevices(self)
        self._media_devices.audioOutputsChanged.connect(self._refresh_audio_devices)
        self._media_devices.audioInputsChanged.connect(self._refresh_audio_devices)
        volume = QHBoxLayout()
        volume.setSpacing(12)
        self.volume = QSlider(Qt.Horizontal, minimum=0, maximum=100, value=settings.volume)
        self.volume.setCursor(Qt.PointingHandCursor)
        self.volume.setFocusPolicy(Qt.NoFocus)
        self.volume_label = t.label(f"{settings.volume}%", font_size, wrap=False)
        self.volume_label.setMinimumWidth(44)
        self.volume.valueChanged.connect(lambda v: self.volume_label.setText(f"{v}%"))
        volume.addWidget(self.volume, 1)
        volume.addWidget(self.volume_label)
        test = t.toggle("▶  Test sound", False)
        test.setCheckable(False)
        test.clicked.connect(self._preview)
        volume.addWidget(test)
        self._row(grid, "Volume", volume)
        self.autoplay = {key: t.toggle(name, getattr(settings, key)) for key, name in AUTOPLAY}
        self._row(grid, "Play automatically", self._toggles(list(self.autoplay.values())), fill=True)

        # Sentence-translation grading settings (translation.py)
        grid = self._section(lay, "Grading")
        self.server = SingleLineEdit(settings.grading_server)
        self.server.setObjectName("field")
        self.server.setFont(t.font(font_size))
        self.server.setPlaceholderText(Settings.grading_server)
        self.server.setMinimumWidth(260)
        self.server.installEventFilter(self)
        self._row(grid, "llama.cpp server", self.server)
        status_row = QHBoxLayout()
        status_row.setSpacing(10)
        self.server_status = t.label("Checking server…", 9.5, t.MUTED)
        self.refresh_models_btn = QPushButton("Refresh")
        self.refresh_models_btn.setObjectName("link")
        self.refresh_models_btn.setFont(t.font(9.5))
        self.refresh_models_btn.setCursor(Qt.PointingHandCursor)
        self.refresh_models_btn.setFocusPolicy(Qt.NoFocus)
        self.refresh_models_btn.clicked.connect(self._server_changed)
        status_row.addWidget(self.server_status, 1, Qt.AlignVCenter)
        status_row.addWidget(self.refresh_models_btn, 0, Qt.AlignVCenter)
        grid.addLayout(status_row, grid.rowCount(), 1)
        self.model = self._combo(
            [("", "NLI model"), (translation.AUTO_MODEL, "Auto (use loaded model)")],
            settings.grading_model, "not on the server",
        )
        self._row(grid, "Model", self.model)
        self.server.editingFinished.connect(self._server_changed)
        self._refresh_models(settings.grading_server)

        grid = self._section(lay, "Start-up")
        self.login = t.toggle("Start at login", autostart.enabled())
        self._row(grid, "", self.login)
        self.times = SingleLineEdit(", ".join(settings.reminder_times))
        self.times.setObjectName("field")
        self.times.setFont(t.font(font_size))
        self.times.setPlaceholderText("19:00, 21:30")
        self.times.setMinimumWidth(260)
        self.times.installEventFilter(self)
        self.times.textChanged.connect(self._validate_times)
        self._row(grid, "Reminder times", self.times)
        self.times_warning = t.label("", 9.5, t.ACCENT)
        self.times_warning.hide()
        grid.addWidget(self.times_warning, grid.rowCount(), 1)

    # ------------------------------------------------------------ building
    def _section(self, lay: QVBoxLayout, title: str, first: bool = False) -> QGridLayout:
        """A heading and the grid of its rows: each setting's name, then what sets it."""
        if not first:
            lay.addSpacing(14)
        lay.addWidget(t.section(title))
        grid = QGridLayout()
        grid.setHorizontalSpacing(20)
        grid.setVerticalSpacing(10)
        grid.setColumnMinimumWidth(0, 200)
        grid.setColumnStretch(1, 1)
        lay.addLayout(grid)
        return grid

    def _row(self, grid: QGridLayout, name: str, what: QWidget | QHBoxLayout, fill: bool = False) -> None:
        """A setting's name and what sets it, as wide as it needs or (`fill`) as the column. A field (a
        list or a box to type in) is as wide as the column too, so that the fields' right edges meet."""
        row = grid.rowCount()
        lab = t.label(name, self.font_size, t.MUTED, wrap=False)
        if fill:  # level with the first row of what sets it
            lab.setContentsMargins(0, 5, 0, 0)
        grid.addWidget(lab, row, 0, Qt.AlignTop if fill else Qt.AlignVCenter)
        if isinstance(what, QHBoxLayout):
            grid.addLayout(what, row, 1)
        elif fill:
            grid.addWidget(what, row, 1)
        elif what.objectName() == "field":
            grid.addWidget(what, row, 1, Qt.AlignVCenter)
        else:
            grid.addWidget(what, row, 1, Qt.AlignLeft | Qt.AlignVCenter)

    def _combo(self, items: list[tuple[str, str]], current: str, missing: str = "not connected") -> QComboBox:
        """A list to pick from, by (value, name); a current value not among them (a sound device
        not connected now, a model not on the server) stays, named with `missing`, so that saving
        keeps it."""
        box = t.Select()
        box.setObjectName("field")
        box.setFont(t.font(self.font_size))
        box.setCursor(Qt.PointingHandCursor)
        box.setMinimumWidth(260)
        self._fill(box, items, current, missing)
        return box

    @staticmethod
    def _fill(box: QComboBox, items: list[tuple[str, str]], current: str, missing: str) -> None:
        box.clear()
        for value, name in items:
            box.addItem(name, value)
        if current and box.findData(current) < 0:
            box.addItem(f"{current} ({missing})", current)
        box.setCurrentIndex(max(0, box.findData(current)))

    @staticmethod
    def _toggles(buttons: list[QWidget]) -> QWidget:
        """Toggles side by side, onto more rows where the width runs out."""
        holder = QWidget()
        flow = t.Flow(8)
        holder.setLayout(flow)
        for b in buttons:
            flow.addWidget(b)
        return holder

    # ------------------------------------------------------------ use
    def eventFilter(self, watched, event) -> bool:
        """Enter inside the server box refreshes models; Enter in feeds/times clears focus instead of submitting."""
        if event.type() in (QEvent.ShortcutOverride, QEvent.KeyPress):
            targets = (
                getattr(self, "server", None),
                getattr(self, "news_feeds", None),
                getattr(self, "times", None),
            )
            if watched in targets and event.key() in (Qt.Key_Return, Qt.Key_Enter):
                if event.type() == QEvent.ShortcutOverride:
                    event.accept()
                elif watched is getattr(self, "server", None):
                    self._server_changed()
                else:
                    watched.clearFocus()
                return True
        return super().eventFilter(watched, event)

    def hideEvent(self, event) -> None:
        self._stop_mic_test()
        super().hideEvent(event)

    def _refresh_audio_devices(self) -> None:
        self._fill(self.output, [("", "System default"), *((n, d) for n, d in outputs())],
                   self.output.currentData() or "", "not connected")
        self._fill(self.microphone, [("", "System default"), *((n, d) for n, d in inputs())],
                   self.microphone.currentData() or "", "not connected")

    def _toggle_mic_test(self, on: bool) -> None:
        if not on:
            self._stop_mic_test()
            return
        self._stop_mic_test()
        try:
            mic = Microphone(self.microphone.currentData() or "")
            mic.level.connect(self._on_mic_level)
            if mic.start():
                self._test_mic = mic
                self.mic_test_btn.setText("Stop test")
            else:
                self.mic_test_btn.setChecked(False)
                self.mic_meter.setValue(0)
        except Exception:
            self.mic_test_btn.setChecked(False)
            self.mic_meter.setValue(0)

    def _restart_mic_test_if_active(self) -> None:
        if self._test_mic is not None:
            self._toggle_mic_test(True)

    def _on_mic_level(self, level: float, _speaking: bool) -> None:
        try:
            self.mic_meter.setValue(min(100, int(level * 100)))
        except RuntimeError:
            self._stop_mic_test()

    def _stop_mic_test(self) -> None:
        mic, self._test_mic = self._test_mic, None
        if mic is not None:
            try:
                mic.stop()
            except Exception:
                pass
        try:
            self.mic_meter.setValue(0)
            self.mic_test_btn.setChecked(False)
            self.mic_test_btn.setText("Test mic")
        except RuntimeError:
            pass

    def _server(self) -> str:
        return translation.server_url(self.server.text()) or Settings.grading_server

    def _refresh_models(self, server: str) -> None:
        """Fetch models from `server` off the GUI thread so Settings never blocks."""
        self._fetch_seq += 1
        seq = self._fetch_seq
        try:
            self.server_status.setText("Checking server…")
            self.server_status.setStyleSheet(f"color: {t.MUTED};")
        except RuntimeError:
            pass

        def fetch() -> None:
            names = translation.server_models(server)
            try:
                self._models_loaded.emit(seq, names)
            except RuntimeError:
                pass  # form was closed before the request returned

        threading.Thread(target=fetch, daemon=True).start()

    def _on_models_loaded(self, seq: int, names: list[str]) -> None:
        if seq != self._fetch_seq:
            return
        items = [("", "NLI model"), (translation.AUTO_MODEL, "Auto (use loaded model)"), *((name, name) for name in names)]
        self._fill(self.model, items, self.model.currentData(), "not on the server")
        if names:
            self.server_status.setText(f"Connected · {len(names)} model{'s' * (len(names) != 1)} available")
            self.server_status.setStyleSheet("color: #2c9a4a;")
        else:
            self.server_status.setText("Server unreachable or no models listed (NLI fallback active)")
            self.server_status.setStyleSheet(f"color: {t.MUTED};")

    def _server_changed(self) -> None:
        """Another server address typed: refresh the models on that server asynchronously."""
        self._refresh_models(self._server())

    def _validate_feeds(self, text: str | None = None) -> bool:
        _, invalid = parse_feed_urls(self.news_feeds.text() if text is None else text)
        if invalid:
            bad = html.escape(", ".join(invalid[:3]))
            self.feeds_warning.setText(f"Invalid feed URL: {bad} (must start with http:// or https://)")
            self.feeds_warning.show()
            return False
        self.feeds_warning.clear()
        self.feeds_warning.hide()
        return True

    def _validate_times(self, text: str | None = None) -> bool:
        _, invalid = parse_reminder_times(self.times.text() if text is None else text)
        if invalid:
            bad = html.escape(", ".join(invalid))
            self.times_warning.setText(f"Invalid reminder time: {bad} (use HH:MM, 00:00–23:59)")
            self.times_warning.show()
            return False
        self.times_warning.clear()
        self.times_warning.hide()
        return True

    def valid(self) -> bool:
        """Whether all form fields are valid to save."""
        if not self._validate_feeds():
            self.news_feeds.setFocus()
            return False
        if not self._validate_times():
            self.times.setFocus()
            return False
        return True

    def _preview(self) -> None:
        self.preview(self.voice.currentData(), self.output.currentData(), self.volume.value())

    def apply(self, s: Settings) -> None:
        """Put what the form says into the settings `s` (and the autostart entry)."""
        self._stop_mic_test()
        s.words_per_day = self.words.value()
        s.new_per_day = self.new.value()
        s.sentences_per_day = self.sentences.value()
        s.day_starts_hour = self.day_start.value()
        s.news_in_rounds = self.news_in_rounds.isChecked()
        feeds, _ = parse_feed_urls(self.news_feeds.text())
        s.news_feeds = feeds if feeds else list(news.DEFAULT_FEED_URLS)
        valid_times, _ = parse_reminder_times(self.times.text())
        s.reminder_times = valid_times
        s.hanzi_font = self.font.currentData()
        s.pad_style = self.pad_style.currentData()
        s.pen_display = self.pen_display.currentData() or ""
        s.voice = self.voice.currentData()
        s.word_accent = self.word_accent.currentData()
        s.audio_output = self.output.currentData()
        s.microphone = self.microphone.currentData()
        s.volume = self.volume.value()
        s.grading_server = self._server()
        s.grading_model = self.model.currentData()
        for key, b in self.autoplay.items():
            setattr(s, key, b.isChecked())
        if self.login.isChecked() != autostart.enabled():
            try:
                autostart.set_enabled(self.login.isChecked())
            except (OSError, subprocess.SubprocessError):  # on Windows, PowerShell makes the shortcut
                logging.getLogger(__name__).exception("could not change the login entry")
