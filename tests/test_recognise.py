"""Reading a character drawn whole as a reader would (recognise.py), with the real model if it is
in the shared models folder (tools/make_reader.py)."""

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from chinese_daily import recognise  # noqa: E402
from chinese_daily.paths import CONTENT_DB  # noqa: E402
from chinese_daily.store import Store  # noqa: E402

MODEL = recognise.model_path()


def test_without_its_model_the_reader_reads_nothing(tmp_path):
    reader = recognise.Reader(tmp_path / "none.onnx")
    reader.warm()  # nothing to load
    assert not reader.available() and reader.read([[(0, 0), (100, 100)]], "一") is None


def test_strokes_are_drawn_in_the_box_as_written():
    QApplication.instance() or QApplication([])
    picture = recognise.render([[(100, 512), (924, 512)]])  # a horizontal across the middle
    assert picture.shape == (recognise.HEIGHT, recognise.HEIGHT)
    middle, top = picture[recognise.HEIGHT // 2], picture[4]
    assert middle.min() < 128 and top.min() == 255


@pytest.mark.skipif(not (MODEL and MODEL.exists()) or not CONTENT_DB.exists(),
                    reason="no model: run tools/make_reader.py")
def test_the_model_reads_printed_strokes_and_a_look_alike_as_what_they_are(tmp_path):
    QApplication.instance() or QApplication([])
    store = Store(progress_path=tmp_path / "p.sqlite")
    reader = recognise.Reader()
    wei = reader.read(store.strokes("未").medians, "未")
    assert not wei.misread and wei.read_as == "未"
    mo = reader.read(store.strokes("末").medians, "未")  # passes the stroke checker as 未
    assert mo.misread and mo.read_as == "末"
