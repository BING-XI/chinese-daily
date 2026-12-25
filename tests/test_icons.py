"""The icon: which Hare is shown, the launcher's Hare for the next login, and the 学 tile without pictures."""

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")  # drawing needs a GUI application, never a display

import pytest  # noqa: E402
from PySide6.QtGui import QColor, QImage  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from chinese_daily import icons  # noqa: E402


def rgb(image, x, y):
    c = image.pixelColor(x, y)
    return c.red(), c.green(), c.blue()


@pytest.fixture(scope="module")
def gui():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def pictures(tmp_path, monkeypatch, gui):
    """Three Hare pictures in a folder of their own, and the launcher's files beside them."""
    folder = tmp_path / "hare"
    folder.mkdir()
    for name, colour in (("a", "red"), ("b", "lime"), ("c", "blue")):
        img = QImage(16, 16, QImage.Format_RGB32)
        img.fill(QColor(colour))
        assert img.save(str(folder / f"hare-{name}.png"))
    monkeypatch.setattr(icons, "HARE_DIR", folder)
    monkeypatch.setattr(icons, "LAUNCHER_ICON", tmp_path / "launcher.png")
    monkeypatch.setattr(icons, "LAUNCHER_HARE", tmp_path / "launcher-hare.txt")
    monkeypatch.setattr(icons, "IS_MAIN_DATA", True)
    monkeypatch.setattr(icons, "_shown", None)
    monkeypatch.setattr(icons, "_opened", False)
    icons._fitted.clear()
    yield folder
    icons._fitted.clear()


def new_session(monkeypatch):
    monkeypatch.setattr(icons, "_shown", None)
    monkeypatch.setattr(icons, "_opened", False)


def test_a_start_changes_the_hare_everywhere_and_in_the_launcher(pictures, tmp_path, monkeypatch, gui):
    names = [f"hare-{n}.png" for n in "abc"]
    colours = {"hare-a.png": (255, 0, 0), "hare-b.png": (0, 255, 0), "hare-c.png": (0, 0, 255)}
    # a start takes a new Hare and writes it into the launcher's icon and name too
    first = icons.choose()
    assert first.name in names
    assert icons.pinned() == first
    assert (tmp_path / "launcher.png").exists()
    assert (tmp_path / "launcher-hare.txt").read_text(encoding="utf-8").strip() == first.name
    assert rgb(icons.draw(64, dot=False).toImage(), 32, 32) == colours[first.name]
    # the next start does not repeat it: every icon and the launcher move together
    new_session(monkeypatch)
    second = icons.choose()
    assert second is not None and second != first
    assert icons.current() == second
    assert icons.pinned() == second
    assert (tmp_path / "launcher-hare.txt").read_text(encoding="utf-8").strip() == second.name
    assert rgb(icons.draw(64, dot=False).toImage(), 32, 32) == colours[second.name]


def test_the_hourly_hare_is_never_the_one_shown(pictures):
    shown = icons.choose()
    seen = {shown.name}
    for _ in range(60):
        following = icons.choose()
        assert following != shown
        assert icons.current() == following
        shown = following
        seen.add(shown.name)
    assert seen == {"hare-a.png", "hare-b.png", "hare-c.png"}


def test_a_replaced_picture_is_drawn_again(pictures, gui):
    icons.choose()
    hare = pictures / "hare-b.png"

    def middle():
        return rgb(icons.draw(64, dot=False, hare=hare).toImage(), 32, 32)

    before = middle()
    img = QImage(16, 16, QImage.Format_RGB32)
    img.fill(QColor("magenta"))
    assert img.save(str(hare))
    stat = hare.stat()
    os.utime(hare, ns=(stat.st_atime_ns, stat.st_mtime_ns + 2_000_000_000))  # a newer file under the same name
    assert (before, middle()) == ((0, 255, 0), (255, 0, 255))


def test_without_pictures_the_tile_is_still_drawn(tmp_path, monkeypatch, gui):
    monkeypatch.setattr(icons, "HARE_DIR", tmp_path)
    monkeypatch.setattr(icons, "LAUNCHER_ICON", tmp_path / "launcher.png")
    monkeypatch.setattr(icons, "LAUNCHER_HARE", tmp_path / "launcher-hare.txt")
    new_session(monkeypatch)
    icons._fitted.clear()
    assert icons.choose() is None and icons.pinned() is None
    assert icons.pin() is None
    plain, waiting = icons.draw(32, dot=False), icons.draw(32, dot=True)
    assert not plain.isNull() and not waiting.isNull()
    assert rgb(waiting.toImage(), 25, 7) == (229, 57, 53)  # the red dot, top right


def test_the_tile_shows_the_picture_in_its_rounded_frame(pictures, gui):
    icons.choose()
    image = icons.draw(64, dot=False, hare=pictures / "hare-b.png").toImage()
    assert rgb(image, 32, 32) == (0, 255, 0)  # the picture fills the middle of the tile
    assert image.pixelColor(1, 1).alpha() == 0  # the margin around the tile stays transparent
