"""Colours, the stylesheet and a few drawn widgets shared by the lesson window and the pinyin guide."""

from __future__ import annotations

from collections.abc import Callable

from PySide6.QtCore import QPoint, QPointF, QRect, QRectF, QSize, Qt, Signal
from PySide6.QtGui import (
    QColor,
    QFont,
    QFontMetrics,
    QPainter,
    QPainterPath,
    QPalette,
    QPen,
    QTextBlockFormat,
    QTextCursor,
    QTextDocument,
)
from PySide6.QtWidgets import (
    QComboBox,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLayout,
    QPushButton,
    QSizePolicy,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)

# Warm paper, ink and a seal red.
BG = "#f3eee5"
SURFACE = "#fffdf9"
TINT = "#f6f0e6"
LINE = "#e4dccd"
INK = "#2a2723"
MUTED = "#857d71"
ACCENT = "#b8322a"
ACCENT_HOVER = "#9c2a23"

UNTIDY = "#7a4fa8"  # a messy stroke of a character drawn whole, and an untidy character (drawing.py)
ADDED = "#7a4fa8"  # meanings you added to a word yourself (Add my meaning), apart from the dictionary's
TONE_COLOURS = {1: "#d9302c", 2: "#e07b00", 3: "#2c9a4a", 4: "#1f6fd1", 5: "#7d766b"}
TONE_NAMES = {1: "first", 2: "second", 3: "third", 4: "fourth", 5: "neutral"}

SERIF_CJK = "Noto Serif CJK SC"  # its Latin letters (from Source Serif) suit long English text too
SANS_CJK = "Noto Sans CJK SC"
# Fallback fonts when Noto CJK is not installed: Google Fonts / Adobe aliases first, then
# Windows system CJK fonts (SimSun for book serif, Microsoft YaHei for screen sans).
FONT_STANDINS = {
    SERIF_CJK: ["Noto Serif SC", "Source Han Serif SC", "SimSun"],
    SANS_CJK: ["Noto Sans SC", "Source Han Sans SC", "Microsoft YaHei"],
}


def substitute_fonts() -> None:
    """Let Qt draw FONT_STANDINS where a font of the app is not installed (QFont.insertSubstitutions)."""
    for family, standins in FONT_STANDINS.items():
        QFont.insertSubstitutions(family, standins)

PLAY = 24  # square icon-only play button size (used in the word list)

STYLE = f"""
QMainWindow, QDialog {{ background: {BG}; }}
QWidget#page, QScrollArea, QScrollArea > QWidget > QWidget {{ background: {BG}; }}
QFrame#card {{ background: {SURFACE}; border: 1px solid {LINE}; border-radius: 18px; }}
QFrame#sidebar {{ background: #ede6d9; border-right: 1px solid #ddd3c2; }}
QFrame#sidecard {{ background: {SURFACE}; border: 1px solid {LINE}; border-radius: 12px; }}
QFrame#micbar {{ background: {TINT}; border: 1px solid {LINE}; border-radius: 12px; }}
QFrame#tint {{ background: {TINT}; border-radius: 12px; }}
QPushButton#nav {{
    background: transparent; color: {INK}; border: 1px solid transparent;
    border-radius: 8px; padding: 0; min-height: 0; text-align: left;
}}
QPushButton#nav:hover {{ background: #e4dbc9; }}
QPushButton#nav:disabled {{ color: #b5ac9d; }}
QPushButton#nav[active="true"] {{
    background: {SURFACE}; color: {ACCENT}; border: 1px solid #d7cdbb; font-weight: 600;
}}
QFrame#sidehw {{
    background: transparent; border: none; border-radius: 7px;
}}
QFrame#sidehw:hover {{ background: {TINT}; }}
QPushButton#topbar {{
    background: {SURFACE}; color: {INK}; border: 1px solid {LINE}; border-radius: 8px;
    padding: 3px 10px; min-height: 0;
}}
QPushButton#topbar:hover {{ background: {TINT}; border-color: #cdbfa8; }}
QFrame#tile {{ background: {TINT}; border-radius: 12px; }}
QFrame#row {{ border-radius: 10px; }}
QFrame#row:hover {{ background: {TINT}; }}
QFrame#glossedToken {{ border-radius: 8px; }}
QFrame#glossedToken:hover {{ background: {TINT}; }}
QFrame#rule {{ background: {LINE}; max-height: 1px; min-height: 1px; border: none; }}
QLabel {{ color: {INK}; background: transparent; }}
QLabel#chip {{ background: {TINT}; color: {MUTED}; border-radius: 9px; padding: 2px 10px; }}
QLabel#section {{ color: {MUTED}; font-weight: 600; letter-spacing: 1px; }}
QPushButton#fold {{
    background: {TINT}; color: {INK}; border: none; border-radius: 10px; padding: 8px 14px; min-height: 0;
    font-weight: 600; letter-spacing: 1px; text-align: left;
}}
QPushButton#fold:hover {{ background: #efe4d4; }}
QPushButton {{
    background: {SURFACE}; color: {INK}; border: 1px solid {LINE}; border-radius: 10px;
    padding: 8px 20px; min-height: 22px;
}}
QPushButton:hover {{ background: #fbf6ee; border-color: #cdbfa8; }}
QPushButton#primary {{ background: {ACCENT}; color: white; border: none; font-weight: 600; }}
QPushButton#joinedLeft {{ border-top-right-radius: 0; border-bottom-right-radius: 0; }}
QPushButton#joinedRight {{ border-top-left-radius: 0; border-bottom-left-radius: 0; border-left: none; }}
QPushButton#primary:hover {{ background: {ACCENT_HOVER}; }}
QPushButton#primary:disabled {{ background: #dfa29c; }}
QPushButton#pill {{
    background: {TINT}; color: {ACCENT}; border: none; border-radius: 14px; padding: 5px 16px; font-weight: 600;
}}
QPushButton#pill:hover {{ background: #efe4d4; }}
QPushButton#link {{ background: transparent; color: {ACCENT}; border: none; padding: 2px 4px; }}
QPushButton#choice {{ padding: 6px 16px; }}
QPushButton#choice:checked {{ background: {ACCENT}; color: white; border-color: {ACCENT}; }}
QPushButton#link:hover {{ text-decoration: underline; }}
QPushButton#toggle {{
    background: {SURFACE}; color: {MUTED}; border: 1px solid {LINE}; border-radius: 15px;
    padding: 5px 16px; min-height: 0;
}}
QPushButton#toggle:hover {{ color: {INK}; border-color: #cdbfa8; }}
QPushButton#toggle:checked {{ background: {ACCENT}; color: white; border-color: {ACCENT}; }}
QPushButton#toggle:checked:hover {{ background: {ACCENT_HOVER}; border-color: {ACCENT_HOVER}; }}
QPushButton#toggle:checked:disabled {{ background: #dfa29c; border-color: #dfa29c; }}
QComboBox#field, QLineEdit#field {{
    background: white; color: {INK}; border: 1px solid {LINE}; border-radius: 10px; padding: 6px 12px;
    selection-background-color: {ACCENT};
}}
QComboBox#field:focus, QLineEdit#field:focus {{ border-color: {ACCENT}; }}
QComboBox#field:hover {{ border-color: #cdbfa8; }}
QComboBox#field::drop-down {{ border: none; width: 30px; }}
QComboBox#field::down-arrow {{ image: none; width: 0; height: 0; }}
QPushButton#step {{
    background: {TINT}; color: {INK}; border: none; border-radius: 15px; padding: 0; font-weight: 600;
    min-width: 30px; max-width: 30px; min-height: 30px; max-height: 30px;
}}
QPushButton#step:hover {{ background: #efe4d4; }}
QPushButton#step:disabled {{ color: #cfc6b8; }}
QPushButton#play {{
    background: {TINT}; color: {ACCENT}; border: none; border-radius: {PLAY // 2}px;
    padding: 0 0 0 2px;  /* the triangle 1 px right of the middle, where it looks in the middle */
    min-width: {PLAY - 2}px; max-width: {PLAY - 2}px; min-height: {PLAY}px; max-height: {PLAY}px;
}}
QPushButton#play:hover {{ background: #efe4d4; }}
QComboBox#field QAbstractItemView {{
    background: {SURFACE}; color: {INK}; border: 1px solid {LINE}; outline: none;
    selection-background-color: {TINT}; selection-color: {INK};
}}
QSlider::groove:horizontal {{ background: {LINE}; height: 4px; border-radius: 2px; }}
QSlider::sub-page:horizontal {{ background: {ACCENT}; border-radius: 2px; }}
QSlider::handle:horizontal {{ background: {ACCENT}; width: 16px; margin: -6px 0; border-radius: 8px; }}
QLineEdit#answer {{
    background: white; color: {INK}; border: 2px solid {LINE}; border-radius: 14px; padding: 8px 16px;
    selection-background-color: {ACCENT};
}}
QLineEdit#answer:focus {{ border-color: {ACCENT}; }}
QLineEdit#syllable, QLineEdit#tone {{
    background: white; color: {INK}; border: 2px solid {LINE}; padding: 8px 6px;
    selection-background-color: {ACCENT};
}}
QLineEdit#tone {{ padding: 8px 0; }}
QLineEdit#syllable {{ border-top-left-radius: 14px; border-bottom-left-radius: 14px; }}
QLineEdit#tone {{ background: {TINT}; border-left: none; border-top-right-radius: 14px; border-bottom-right-radius: 14px; }}
QLineEdit#syllable:focus, QLineEdit#tone:focus {{ border-color: {ACCENT}; }}
QLineEdit#tone[unfinished="true"] {{ border-color: {INK}; border-left: 2px solid {INK}; }}
QLineEdit#syllable[unfinished="true"], QLineEdit#answer[unfinished="true"] {{ border-color: {INK}; }}
QLineEdit#syllable[linked="true"], QLineEdit#tone[linked="true"], QLineEdit#answer[linked="true"] {{
    background: {TINT}; color: {MUTED};
}}
QProgressBar#progress {{ background: {LINE}; border: none; border-radius: 2px; }}
QProgressBar#progress::chunk {{ background: {ACCENT}; border-radius: 2px; }}
QScrollBar:vertical {{ background: transparent; width: 10px; margin: 4px 2px; }}
QScrollBar::handle:vertical {{ background: #d6cdbd; border-radius: 3px; min-height: 30px; }}
QScrollBar::handle:vertical:hover {{ background: #bfb4a1; }}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height: 0; }}
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {{ background: transparent; }}
"""


def apply(widget: QWidget) -> None:
    widget.setStyleSheet(STYLE)
    pal = widget.palette()
    pal.setColor(QPalette.PlaceholderText, QColor("#b3aa9c"))
    pal.setColor(QPalette.Window, QColor(BG))
    widget.setPalette(pal)


def font(size: float | None = None, family: str | None = None, bold: bool = False,
         weight: QFont.Weight | None = None) -> QFont:
    f = QFont(family) if family else QFont()
    if size:
        f.setPointSizeF(size)
    if bold:
        f.setWeight(QFont.DemiBold)
    if weight is not None:
        f.setWeight(weight)
    return f


STRONG = "<span style='font-weight:600'>"


def rich(text: str) -> str:
    """Replace <b> with weight 600 to match headings and buttons, since Qt renders Noto Sans at
    weight 700 noticeably heavier than its native Bold face."""
    return text.replace("<b>", STRONG).replace("</b>", "</span>")


class Label(QLabel):
    """A label of rich text whose bold is drawn at 600 (rich), whenever its text is set."""

    def setText(self, text: str) -> None:
        super().setText(rich(text))


def label(text: str = "", size: float | None = None, colour: str | None = None, bold: bool = False,
          family: str | None = None, align=Qt.AlignLeft, wrap: bool = True, selectable: bool = False,
          name: str | None = None) -> QLabel:
    lab = Label()
    lab.setTextFormat(Qt.RichText)
    lab.setText(text)
    lab.setWordWrap(wrap)
    lab.setAlignment(align)
    lab.setFont(font(size, family, bold))
    if name:
        lab.setObjectName(name)
    if colour:
        lab.setStyleSheet(f"color:{colour}")
    if selectable:
        lab.setTextInteractionFlags(Qt.TextSelectableByMouse)
    # Keep the height-for-width flag that setWordWrap set, or wrapped text gets squeezed.
    policy = QSizePolicy(QSizePolicy.Preferred, QSizePolicy.Minimum)
    policy.setHeightForWidth(wrap)
    lab.setSizePolicy(policy)
    return lab


_FIRST_LINE_CACHE: dict[tuple[str, str], tuple[float, float]] = {}


def first_line(lab: QLabel) -> tuple[float, float]:
    """The ascent and height of the first line of a label's rich text, laid out as the label lays it
    out: its largest characters decide them, those of a larger span inside it too. Plain text uses
    QFontMetrics directly and rich-text layouts are cached by (font_key, html)."""
    text = lab.text()
    if "<" not in text:
        fm = QFontMetrics(lab.font())
        return float(fm.ascent()), float(fm.height())
    key = (lab.font().key(), text)
    cached = _FIRST_LINE_CACHE.get(key)
    if cached is not None:
        return cached
    doc = QTextDocument()
    doc.setDocumentMargin(0)
    doc.setDefaultFont(lab.font())
    doc.setHtml(text)
    doc.setTextWidth(4000)
    doc.size()  # lays it out
    line = doc.firstBlock().layout().lineAt(0)
    res = (line.ascent(), line.height())
    if len(_FIRST_LINE_CACHE) > 2048:
        _FIRST_LINE_CACHE.clear()
    _FIRST_LINE_CACHE[key] = res
    return res


def on_baseline(cells: list[QWidget]) -> list[QWidget]:
    """Align a row's cells on a single first-line baseline: lower smaller labels to match the
    tallest label's ascent, and vertically centre non-label widgets (such as score meters) against
    the first line of the label that follows."""
    lines = {i: first_line(c) for i, c in enumerate(cells) if isinstance(c, QLabel)}
    if not lines:
        return cells
    low = max(ascent for ascent, _ in lines.values())
    out: list[QWidget] = []
    for i, cell in enumerate(cells):
        if i in lines:
            m = cell.contentsMargins()
            cell.setContentsMargins(m.left(), m.top() + round(low - lines[i][0]), m.right(), m.bottom())
            out.append(cell)
            continue
        after = next((lines[j] for j in range(i + 1, len(cells)) if j in lines), None)
        if after is None:
            out.append(cell)
            continue
        ascent, height = after
        tall = cell.sizeHint().height() if cell.sizeHint().isValid() else cell.minimumHeight()
        holder = QWidget()
        hl = QVBoxLayout(holder)
        hl.setContentsMargins(0, max(0, round(low - ascent + (height - tall) / 2)), 0, 0)
        hl.addWidget(cell, 0, Qt.AlignLeft | Qt.AlignTop)
        out.append(holder)
    return out


def section(text: str) -> QLabel:
    return label(text.upper(), 8.5, name="section")


def chip(text: str) -> QLabel:
    lab = label(text, 9, wrap=False, name="chip")
    lab.setSizePolicy(QSizePolicy.Maximum, QSizePolicy.Fixed)
    return lab


def toggle(text: str, on: bool, changed: Callable[[bool], None] | None = None) -> QPushButton:
    """A button that switches something on and off: filled in the accent colour while on."""
    b = QPushButton(text)
    b.setObjectName("toggle")
    b.setCheckable(True)
    b.setChecked(on)
    b.setFocusPolicy(Qt.NoFocus)
    b.setCursor(Qt.PointingHandCursor)
    b.setFont(font(10))
    if changed is not None:
        b.toggled.connect(changed)
    return b


class Stepper(QWidget):
    """A whole number from `low` to `high`, set with a − and a + button."""

    changed = Signal(int)

    def __init__(self, low: int, high: int, value: int, size: float = 11):
        super().__init__()
        self.low, self.high = low, high
        self._value = value
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(6)
        self.minus = self._button("−", -1)
        self.number = label("", size, wrap=False, align=Qt.AlignCenter)
        self.number.setFixedWidth(36)
        self.plus = self._button("+", 1)
        for w in (self.minus, self.number, self.plus):
            lay.addWidget(w)
        self.set_value(value)

    def _button(self, text: str, by: int) -> QPushButton:
        b = QPushButton(text)
        b.setObjectName("step")
        b.setFont(font(12))
        b.setFocusPolicy(Qt.NoFocus)
        b.setCursor(Qt.PointingHandCursor)
        b.setAutoRepeat(True)
        b.clicked.connect(lambda: self.set_value(self._value + by))
        return b

    def value(self) -> int:
        return self._value

    def set_value(self, value: int) -> None:
        new = max(self.low, min(self.high, value))
        prev = getattr(self, "_value", None)
        self._value = new
        self.number.setText(str(self._value))
        self.minus.setEnabled(self._value > self.low)
        self.plus.setEnabled(self._value < self.high)
        if prev is not None and new != prev:
            self.changed.emit(self._value)


class Select(QComboBox):
    """A list to pick from, with a chevron drawn by itself (the style sheet hides the style's arrow)."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.setFocusPolicy(Qt.NoFocus)

    def paintEvent(self, event) -> None:
        super().paintEvent(event)
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(QPen(QColor(MUTED), 1.6, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        x, y = self.width() - 17.0, self.height() / 2
        path = QPainterPath(QPointF(x - 4, y - 2))
        path.lineTo(QPointF(x, y + 2))
        path.lineTo(QPointF(x + 4, y - 2))
        p.drawPath(path)
        p.end()


def rule() -> QFrame:
    line = QFrame()
    line.setObjectName("rule")
    return line


def frame(name: str, margins=(16, 12, 16, 12), spacing: int = 6) -> tuple[QFrame, QVBoxLayout]:
    f = QFrame()
    f.setObjectName(name)
    lay = QVBoxLayout(f)
    lay.setContentsMargins(*margins)
    lay.setSpacing(spacing)
    return f, lay


class RangeMeter(QWidget):
    """A score as a neutral-ink bar: filled to the low bound, lighter to the high bound, with a
    tick at the score itself and a notch at the due threshold."""

    def __init__(self, low: float, score: float, high: float, threshold: float, width: int = 60):
        super().__init__()
        self.low, self.score, self.high, self.threshold = low, score, high, threshold
        self.setFixedSize(width, 8)

    def paintEvent(self, event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen)
        w, h = self.width(), 6.0
        top = (self.height() - h) / 2
        colour = QColor(INK)
        p.setBrush(QColor(LINE))
        p.drawRoundedRect(QRectF(0, top, w, h), 3, 3)
        light = QColor(colour)
        light.setAlphaF(0.35)
        p.setBrush(light)
        p.drawRoundedRect(QRectF(0, top, w * min(1.0, self.high), h), 3, 3)
        p.setBrush(colour)
        p.drawRoundedRect(QRectF(0, top, w * min(1.0, self.low), h), 3, 3)
        p.drawRect(QRectF(w * min(1.0, self.score) - 1, 0, 2, self.height()))
        p.setBrush(QColor(SURFACE))  # the notch: a gap in the bar at the threshold
        p.drawRect(QRectF(w * self.threshold - 0.75, top, 1.5, h))
        p.end()


class Fold(QWidget):
    """A section heading that shows or hides the section under it when clicked. With `auto`, the
    window opens it where that costs no height (LessonWindow._open_folds), until it is clicked."""

    def __init__(self, title: str, body: QWidget, folded: bool = True, auto: bool = False):
        super().__init__()
        self.title = title.upper()
        self.auto = auto
        self.clicked = False
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(6)
        self.button = QPushButton()
        self.button.setObjectName("fold")
        self.button.setFont(font(9.5))
        self.button.setFocusPolicy(Qt.NoFocus)
        self.button.setCursor(Qt.PointingHandCursor)
        self.button.clicked.connect(self._click)
        self.body = body
        lay.addWidget(self.button)
        lay.addWidget(body)
        self.set_folded(folded)

    def _click(self) -> None:
        self.clicked = True
        self.set_folded(self.body.isVisible())

    def set_folded(self, folded: bool) -> None:
        self.body.setVisible(not folded)
        self.button.setText(f"{'▶' if folded else '▼'}   {self.title}")


class Flow(QLayout):
    """Widgets in a row that wraps onto more rows where the width runs out."""

    def __init__(self, spacing: int = 8, centre: bool = False):
        super().__init__()
        self.items: list = []
        self.gap = spacing
        self.centre = centre
        self.setContentsMargins(0, 0, 0, 0)

    def addItem(self, item) -> None:
        self.items.append(item)

    def count(self) -> int:
        return len(self.items)

    def itemAt(self, i: int):
        return self.items[i] if 0 <= i < len(self.items) else None

    def takeAt(self, i: int):
        return self.items.pop(i) if 0 <= i < len(self.items) else None

    def expandingDirections(self):
        return Qt.Orientation(0)

    def hasHeightForWidth(self) -> bool:
        return True

    def heightForWidth(self, width: int) -> int:
        return self._place(QRect(0, 0, width, 0), move=False)

    def setGeometry(self, rect: QRect) -> None:
        super().setGeometry(rect)
        self._place(rect, move=True)

    def sizeHint(self) -> QSize:
        return self.minimumSize()

    def minimumSize(self) -> QSize:
        size = QSize()
        for item in self.items:
            size = size.expandedTo(item.minimumSize())
        return size

    def _place(self, rect: QRect, move: bool) -> int:
        """Compute wrapped row height across `rect` and optionally position items, vertically
        centring each widget on its row."""
        lines: list[list] = [[]]
        x = rect.x()
        for item in self.items:
            hint = item.sizeHint()
            if x > rect.x() and x + hint.width() > rect.right() + 1:
                lines.append([])
                x = rect.x()
            lines[-1].append((item, hint))
            x += hint.width() + self.gap
        y = rect.y()
        for n, line in enumerate(lines):
            tall = max((hint.height() for _, hint in line), default=0)
            if move:
                if self.centre and line:
                    line_w = sum(hint.width() for _, hint in line) + self.gap * (len(line) - 1)
                    x = rect.x() + max(0, (rect.width() - line_w) // 2)
                else:
                    x = rect.x()
                for item, hint in line:
                    item.setGeometry(QRect(QPoint(x, y + (tall - hint.height()) // 2), hint))
                    x += hint.width() + self.gap
            y += tall + (self.gap if n < len(lines) - 1 else 0)
        return y - rect.y()


def pane(spacing: int = 10) -> tuple[QWidget, QVBoxLayout]:
    """A plain widget to fill, with no margins."""
    w = QWidget()
    lay = QVBoxLayout(w)
    lay.setContentsMargins(0, 0, 0, 0)
    lay.setSpacing(spacing)
    return w, lay


class _ColumnsGrid(QGridLayout):
    """The grid of a Columns, which measures its height as Columns.heightForWidth does: Qt asks a
    widget's layout, not the widget, how tall it is at a width, so a widget's own heightForWidth
    goes unused while it has a layout (rows that don't wrap then got no height at all)."""

    def hasHeightForWidth(self) -> bool:
        return True

    def heightForWidth(self, width: int) -> int:
        return self.parentWidget().heightForWidth(width)


class Columns(QWidget):
    """Widgets in as many columns as fit, each at least `min_width` wide and at most `most` of
    them. They move between columns as the width changes. They are placed row by row; with `even`
    the widgets in a row are made as tall as each other; with `stack` each column stacks its
    widgets (the first, the n+1th, …) whatever the height of those beside them; `head` makes a
    heading for the top of each column."""

    def __init__(self, widgets: list[QWidget], min_width: int, most: int = 3, spacing: tuple[int, int] = (24, 12),
                 even: bool = False, stack: bool = False,
                 head: Callable[[], QWidget] | None = None):
        super().__init__()
        self.widgets = widgets
        self.min_width = min_width
        self.most = max(1, min(most, len(widgets)))
        self.even = even
        self.stack = stack
        self.stacks: list[QVBoxLayout] = []
        self.head = head
        self.heads: list[QWidget] = []
        self.grid = _ColumnsGrid(self)
        self.grid.setContentsMargins(0, 0, 0, 0)
        self.grid.setHorizontalSpacing(spacing[0])
        self.grid.setVerticalSpacing(spacing[1])
        self.columns = 0
        self.arrange(1)
        # As narrow as one column can be; else the grid would keep the width of the columns it has.
        self.setMinimumWidth(max(1, self.grid.minimumSize().width()))

    def fit(self, width: int) -> int:
        """How many columns fit in `width`."""
        gap = self.grid.horizontalSpacing()
        return max(1, min(self.most, (width + gap) // (self.min_width + gap)))

    def arrange(self, n: int) -> None:
        if n == self.columns:
            return
        for w in self.widgets + self.heads:
            self.grid.removeWidget(w)
        for s in self.stacks:
            for w in self.widgets:
                s.removeWidget(w)
            self.grid.removeItem(s)
            s.deleteLater()
        self.stacks = []
        for h in self.heads:
            h.deleteLater()
        self.heads = [self.head() for _ in range(n)] if self.head else []
        for c, h in enumerate(self.heads):
            self.grid.addWidget(h, 0, c)
        for c in range(max(n, self.columns)):
            self.grid.setColumnStretch(c, 1 if c < n else 0)
        top = 1 if self.heads else 0
        if self.stack:
            for c in range(n):
                s = QVBoxLayout()
                s.setSpacing(self.grid.verticalSpacing())
                for w in self.widgets[c::n]:
                    s.addWidget(w)
                s.addStretch(1)
                self.grid.addLayout(s, top, c)
                self.stacks.append(s)
            self.columns = n
            return
        align = Qt.Alignment() if self.even else Qt.AlignTop
        for i, w in enumerate(self.widgets):
            row, col = i // n, i % n
            self.grid.addWidget(w, top + row, col, align)
        self.columns = n

    def resizeEvent(self, event):
        self.arrange(self.fit(event.size().width()))
        super().resizeEvent(event)

    def hasHeightForWidth(self) -> bool:
        return True

    def heightForWidth(self, width: int) -> int:
        """The height at `width`, as the widgets will be arranged at that width, whichever way
        they are arranged now (which follows the width the widget has)."""
        n = self.fit(width)
        across, down = self.grid.horizontalSpacing(), self.grid.verticalSpacing()
        column = max(1, (width - across * (n - 1)) // n)

        def tall(w: QWidget) -> int:
            if w.isHidden():
                return 0
            h = w.heightForWidth(column)
            if h < 0:
                h = w.sizeHint().height()
            return min(max(h, w.minimumHeight()), w.maximumHeight())

        def stacked(ws: list[QWidget]) -> int:
            shown = [tall(w) for w in ws if not w.isHidden()]
            return sum(shown) + down * max(0, len(shown) - 1)

        top = (max(tall(h) for h in self.heads) + down) if self.heads else 0
        if self.stack:
            return top + max(stacked(self.widgets[c::n]) for c in range(n))
        rows = -(-len(self.widgets) // n)
        lines = [self.widgets[r * n:(r + 1) * n] for r in range(rows)]
        heights = [max((tall(w) for w in line), default=0) for line in lines]
        return top + sum(heights) + down * max(0, len(heights) - 1)


class Prose(QTextBrowser):
    """Auto-sizing rich text block with explicit line spacing (115% by default) and paragraph gaps
    (16 px), which QLabel cannot control directly."""

    def __init__(self, html_text: str, size: float = 13, family: str | None = None, line_height: int = 115,
                 paragraph_gap: int = 16):
        super().__init__()
        self._measure_doc: QTextDocument | None = None
        self._measure_width = -1
        self._measure_height = 0
        self.setFrameShape(QFrame.NoFrame)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setFocusPolicy(Qt.NoFocus)
        self.setOpenLinks(False)
        self.setStyleSheet(f"QTextBrowser {{ background: transparent; color: {INK}; border: none; }}")
        self.setFont(font(size, family))
        self.document().setDocumentMargin(0)
        self.setHtml(rich(html_text))
        cursor = QTextCursor(self.document())
        cursor.select(QTextCursor.Document)
        fmt = QTextBlockFormat()
        fmt.setLineHeight(line_height, QTextBlockFormat.LineHeightTypes.ProportionalHeight.value)
        fmt.setBottomMargin(paragraph_gap)
        cursor.mergeBlockFormat(fmt)
        policy = QSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        policy.setHeightForWidth(True)
        self.setSizePolicy(policy)

    def hasHeightForWidth(self) -> bool:
        return True

    def heightForWidth(self, width: int) -> int:
        if width != self._measure_width:
            if self._measure_doc is None:
                self._measure_doc = self.document().clone(self)
            self._measure_doc.setTextWidth(width)
            self._measure_width = width
            self._measure_height = int(self._measure_doc.size().height()) + 2
        return self._measure_height

    def sizeHint(self) -> QSize:
        return QSize(400, self.heightForWidth(self.width() if self.width() > 50 else 400))

    def minimumSizeHint(self) -> QSize:
        return QSize(100, self.heightForWidth(self.width() if self.width() > 50 else 400))

    def wheelEvent(self, event):  # let the page scroll
        event.ignore()


# Pitch on a 1 (low) to 5 (high) scale, the usual way the four tones are drawn.
TONE_SHAPES = {1: [(0, 5), (1, 5)], 2: [(0, 3), (1, 5)], 3: [(0, 2), (0.45, 1), (1, 4)], 4: [(0, 5), (1, 1)]}


def _draw_pitch(p: QPainter, at, shape: list[tuple[float, float]], colour: str, width: float = 4) -> None:
    """One syllable's pitch, as (place, level) points: a line, or for three points a dip down to
    the low point, level there, then up."""
    path = QPainterPath(at(*shape[0]))
    if len(shape) == 3:
        (x0, l0), (x1, l1), (x2, l2) = shape
        path.cubicTo(at(x0 + 0.3 * (x1 - x0), l1 + 0.2 * (l0 - l1)), at(x1 - 0.25 * (x1 - x0), l1), at(x1, l1))
        path.cubicTo(at(x1 + 0.4 * (x2 - x1), l1), at(x2 - 0.2 * (x2 - x1), l2 - 0.5 * (l2 - l1)), at(x2, l2))
    else:
        path.lineTo(at(*shape[1]))
    p.setPen(QPen(QColor(colour), width, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
    p.setBrush(Qt.NoBrush)
    p.drawPath(path)


def _staff(p: QPainter, r: QRectF) -> None:
    """Five lines, low (1) to high (5)."""
    p.setPen(QPen(QColor(LINE), 1))
    for level in range(1, 6):
        y = r.bottom() - (level - 1) / 4 * r.height()
        p.drawLine(QPointF(r.left(), y), QPointF(r.right(), y))


class ToneLine(QWidget):
    """The pitch of one tone drawn on five lines, low (1) to high (5)."""

    def __init__(self, tone: int, height: int = 70):
        super().__init__()
        self.tone = tone
        self.setMinimumHeight(height)

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(8, 6, self.width() - 16, self.height() - 12)
        _staff(p, r)

        def at(x: float, level: float) -> QPointF:
            return QPointF(r.left() + x * r.width(), r.bottom() - (level - 1) / 4 * r.height())

        _draw_pitch(p, at, TONE_SHAPES[self.tone], TONE_COLOURS[self.tone])
        p.end()


NEUTRAL_AFTER = {1: 2, 2: 3, 3: 4, 4: 1}  # the level of a neutral tone after each tone (Chao)


def pair_shapes(first: int, second: int) -> list[list[tuple[float, float]]]:
    """The pitch of two syllables as they are said together, on Chao's five levels: a third tone
    before another third rises like a second (35), and before any other tone stays low (21, the
    half third); a fourth tone before another fourth falls only halfway (53); a neutral tone is
    short, at a height set by the tone before it (NEUTRAL_AFTER); and a first tone after a fourth
    is level near the middle of the voice (33), matching natural coarticulation in spoken clips
    rather than an isolated high 55 contour."""
    if first == 3:
        a = TONE_SHAPES[2] if second == 3 else [(0, 2), (1, 1)]
    elif first == 4 and second == 4:
        a = [(0, 5), (1, 3)]
    else:
        a = TONE_SHAPES[first]
    if second == 5:
        level = NEUTRAL_AFTER[first]
        b = [(0, level), (0.45, max(1.0, level - 0.4))]
    elif (first, second) == (4, 1):
        b = [(0, 3), (1, 3)]
    else:
        b = TONE_SHAPES[second]
    return [a, b]


class PairLine(QWidget):
    """The pitch of a tone pair as said (pair_shapes), each syllable in its written tone's colour."""

    def __init__(self, first: int, second: int, height: int = 44, wanted: int = 0):
        super().__init__()
        self.tones = (first, second)
        self.wanted = wanted  # the width it takes where there is room; down to its least where there isn't
        self.setMinimumHeight(height)
        self.setMinimumWidth(2 * height)

    def sizeHint(self) -> QSize:
        return QSize(max(self.wanted, self.minimumWidth()), self.minimumHeight())

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(6, 5, self.width() - 12, self.height() - 10)
        _staff(p, r)
        gap = 0.12  # of the width, between the syllables
        half = (1 - gap) / 2
        for k, (tone, shape) in enumerate(zip(self.tones, pair_shapes(*self.tones))):
            left = k * (half + gap)

            def at(x: float, level: float, left=left) -> QPointF:
                return QPointF(r.left() + (left + x * half) * r.width(), r.bottom() - (level - 1) / 4 * r.height())

            _draw_pitch(p, at, shape, TONE_COLOURS[tone], width=3.5)
        p.end()


class ToneCard(QFrame):
    """One tone: its pitch line, the example syllable and character. Click to hear it."""

    clicked = Signal(int)

    def __init__(self, tone: int, syllable: str, hanzi: str, meaning: str, how: str):
        super().__init__()
        self.tone = tone
        self.setObjectName("tile")
        self.setCursor(Qt.PointingHandCursor)
        self.setMinimumWidth(130)
        self.setToolTip("Click to hear it")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(12, 10, 12, 12)
        lay.setSpacing(2)
        colour = TONE_COLOURS[tone]
        lay.addWidget(label(f"{TONE_NAMES[tone].capitalize()} tone  ·  {tone}", 9, MUTED, bold=True,
                            align=Qt.AlignCenter))
        lay.addWidget(ToneLine(tone))
        # Render the pinyin syllable in the default sans font for consistency across the app.
        lay.addWidget(label(f"<span style='color:{colour}'>{syllable}</span>&nbsp; "
                            f"<span style='font-family:\"{SERIF_CJK}\"'>{hanzi}</span>", 20, align=Qt.AlignCenter))
        lay.addWidget(label(meaning, 10, MUTED, align=Qt.AlignCenter))
        lay.addWidget(label(how, 9.5, align=Qt.AlignCenter))
        lay.addStretch(1)
        lay.addWidget(label("▶ listen", 9, ACCENT, bold=True, align=Qt.AlignCenter))

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.LeftButton and self.rect().contains(event.position().toPoint()):
            self.clicked.emit(self.tone)
        super().mouseReleaseEvent(event)
