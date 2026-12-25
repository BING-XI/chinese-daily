"""Shared reusable widgets and row/header/pill builders for LessonWindow and info dialogs."""

from __future__ import annotations

from collections.abc import Callable

from PySide6.QtCore import QPoint, QRect, QSize, Qt, Signal
from PySide6.QtGui import QColor, QFont, QFontInfo, QFontMetrics, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLayout,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QStyle,
    QStyleOptionButton,
    QStylePainter,
    QVBoxLayout,
    QWidget,
)

from . import theme as t


class AnswerBox(QLineEdit):
    """A box to type an answer in: `width` wide where there is room, and down to `least` where
    there isn't, so that boxes side by side never overlap."""

    def __init__(self, width: int, least: int):
        super().__init__()
        self.wanted = width
        self.setMinimumWidth(least)
        self.setMaximumWidth(width)

    def sizeHint(self) -> QSize:
        return QSize(self.wanted, super().sizeHint().height())


class ClickRow(QFrame):
    """A clickable list row."""

    clicked = Signal()

    def __init__(self):
        super().__init__()
        self.setObjectName("row")
        self.setAttribute(Qt.WA_Hover)
        self.setCursor(Qt.PointingHandCursor)

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.LeftButton and self.rect().contains(event.position().toPoint()):
            self.clicked.emit()


class FittedButton(QPushButton):
    """A button that draws its text smaller where it would not fit its width without altering
    its layout sizeHint."""

    FULL, LEAST, PADDING = 11.0, 8.0, 8

    def _sized(self, size: float) -> QFont:
        f = QFont(self.font())
        f.setPointSizeF(size)
        return f

    def _fits(self) -> float:
        size = self.FULL
        while (size > self.LEAST and QFontMetrics(self._sized(size)).horizontalAdvance(self.text())
               > self.width() - 2 * self.PADDING - 2):
            size -= 0.5
        return size

    def shown_size(self) -> float:
        row = [b for b in self.parent().children() if isinstance(b, FittedButton)] if self.parent() else [self]
        return min(b._fits() for b in row)

    def paintEvent(self, event) -> None:
        option = QStyleOptionButton()
        self.initStyleOption(option)
        option.text = ""
        painter = QStylePainter(self)
        painter.drawControl(QStyle.CE_PushButton, option)
        painter.setFont(self._sized(self.shown_size()))
        painter.setPen(QColor(t.INK if self.isEnabled() else t.MUTED))
        painter.drawText(self.rect(), Qt.AlignCenter, self.text())


class InfoDialog(QDialog):
    """Scrollable card dialog with a primary Close button and keyboard dismissal (Enter/Space/Esc)."""

    def __init__(self, title: str, parent=None, size: tuple[int, int] = (780, 820)):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.resize(*size)
        t.apply(self)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        outer.addWidget(scroll, 1)

        page = QWidget()
        page.setObjectName("page")
        row = QHBoxLayout(page)
        row.setContentsMargins(20, 20, 20, 20)
        card, self.body = t.frame("card", margins=(36, 28, 36, 28), spacing=10)
        card.setMaximumWidth(760)
        row.addStretch(1)
        row.addWidget(card, 100)
        row.addStretch(1)
        scroll.setWidget(page)

        footer = QHBoxLayout()
        footer.setContentsMargins(20, 6, 20, 16)
        footer.addStretch(1)
        close = QPushButton("Close  ⏎")
        close.setObjectName("primary")
        close.setMinimumSize(150, 42)
        close.setFont(t.font(11, bold=True))
        close.setFocusPolicy(Qt.NoFocus)
        close.clicked.connect(self.accept)
        footer.addWidget(close)
        footer.addStretch(1)
        outer.addLayout(footer)

        for key in ("Return", "Enter", "Space", "Escape"):
            QShortcut(QKeySequence(key), self, activated=self.accept)

    def keyPressEvent(self, event) -> None:
        if event.key() == Qt.Key_Space and not event.modifiers():
            self.accept()
            return
        super().keyPressEvent(event)


def mixed_font(size: float, hanzi_font: str, bold: bool = False) -> QFont:
    """Font pairing the UI sans font for Latin text with `hanzi_font` for Chinese characters."""
    f = t.font(size, bold=bold)
    f.setFamilies([QFontInfo(f).family(), hanzi_font])
    return f


def pill_button(text: str, fn: Callable[[], None], *, colour: str | None = None,
                hanzi_font: str | None = None) -> QPushButton:
    """Small rounded action pill button (Listen, My recording, Say it, tone examples)."""
    b = QPushButton(text)
    b.setObjectName("pill")
    b.setFocusPolicy(Qt.NoFocus)
    b.setCursor(Qt.PointingHandCursor)
    b.setFont(mixed_font(9.5, hanzi_font, bold=True) if hanzi_font else t.font(9.5, bold=True))
    if colour:
        b.setStyleSheet(f"color: {colour};")
    b.clicked.connect(lambda _checked=False: fn())
    return b


def column_heading(widths: tuple[int | None, ...], names: tuple[str, ...]) -> QWidget:
    """Column header row aligned to fixed/stretching `widths`."""
    head = QWidget()
    hl = QHBoxLayout(head)
    hl.setContentsMargins(12, 0, 12, 4)
    hl.setSpacing(14)
    for width, name in zip(widths, names):
        lab = t.label(name.upper(), 8.5, t.MUTED, bold=True, wrap=False)
        if width:
            lab.setFixedWidth(width)
        hl.addWidget(lab, 0 if width else 1)
    return head


def list_row(cells: list[QWidget], widths: tuple[int | None, ...], on_click: Callable[[], None], *,
             align=Qt.AlignVCenter, skip_transparent: tuple[int, ...] | set[int] = ()) -> ClickRow:
    """Clickable row aligning `cells` to `widths` (None stretches)."""
    r = ClickRow()
    rl = QHBoxLayout(r)
    rl.setContentsMargins(12, 6, 12, 6)
    rl.setSpacing(14)
    for i, (width, cell) in enumerate(zip(widths, cells)):
        if i not in skip_transparent:
            cell.setAttribute(Qt.WA_TransparentForMouseEvents)
        if width:
            cell.setFixedWidth(width)
        rl.addWidget(cell, 0 if width else 1, align)
    r.clicked.connect(on_click)
    return r


class FlowLayout(QLayout):
    """Horizontal wrapping layout that centres each wrapped row (used for ruby-glossed sentences)."""

    def __init__(self, parent: QWidget | None = None, hspacing: int = 8, vspacing: int = 12):
        super().__init__(parent)
        self._items: list = []
        self._hspacing = hspacing
        self._vspacing = vspacing

    def addItem(self, item) -> None:
        self._items.append(item)

    def count(self) -> int:
        return len(self._items)

    def itemAt(self, index: int):
        return self._items[index] if 0 <= index < len(self._items) else None

    def takeAt(self, index: int):
        return self._items.pop(index) if 0 <= index < len(self._items) else None

    def expandingDirections(self):
        return Qt.Orientations()

    def hasHeightForWidth(self) -> bool:
        return True

    def heightForWidth(self, width: int) -> int:
        return self._do_layout(QRect(0, 0, width, 0), test_only=True)

    def setGeometry(self, rect: QRect) -> None:
        super().setGeometry(rect)
        self._do_layout(rect, test_only=False)

    def sizeHint(self) -> QSize:
        return self.minimumSize()

    def minimumSize(self) -> QSize:
        size = QSize()
        for item in self._items:
            size = size.expandedTo(item.minimumSize())
        m = self.contentsMargins()
        size += QSize(m.left() + m.right(), m.top() + m.bottom())
        return size

    def _do_layout(self, rect: QRect, test_only: bool) -> int:
        m = self.contentsMargins()
        eff = rect.adjusted(m.left(), m.top(), -m.right(), -m.bottom())
        max_w = max(1, eff.width())
        rows: list[list[tuple]] = []
        cur_row: list[tuple] = []
        row_w = 0
        for item in self._items:
            sz = item.sizeHint()
            step = sz.width() if not cur_row else self._hspacing + sz.width()
            if cur_row and row_w + step > max_w:
                rows.append(cur_row)
                cur_row = [(item, sz)]
                row_w = sz.width()
            else:
                cur_row.append((item, sz))
                row_w += step
        if cur_row:
            rows.append(cur_row)

        y = eff.y()
        for row in rows:
            total_w = sum(sz.width() for _it, sz in row) + self._hspacing * max(0, len(row) - 1)
            row_h = max((sz.height() for _it, sz in row), default=0)
            x = eff.x() + max(0, (eff.width() - total_w) // 2)
            for item, sz in row:
                if not test_only:
                    item.setGeometry(QRect(QPoint(x, y), sz))
                x += sz.width() + self._hspacing
            y += row_h + self._vspacing
        if rows:
            y -= self._vspacing
        return y - rect.y() + m.bottom()


_CLOSING_PUNCT = set("。，！？；：、”’」』》）)].,!?;:")


class GlossedSentence(QWidget):
    """Wraps a tokenised Chinese sentence with English glosses centred underneath unlearned words."""

    def __init__(
        self,
        tokens: list,
        hanzi_font: str,
        *,
        show_glosses: bool = True,
        show_pinyin: bool = False,
        hanzi_pt: float = 26,
        parent: QWidget | None = None,
    ):
        super().__init__(parent)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        flow = FlowLayout(self, hspacing=6, vspacing=14)
        flow.setContentsMargins(0, 4, 0, 4)

        from . import news

        han_font = t.font(hanzi_pt, family=hanzi_font)
        latin_font = mixed_font(hanzi_pt * 0.72, hanzi_font)
        gloss_font = t.font(9.5)
        pin_font = t.font(9.5)
        han_fm = QFontMetrics(han_font)
        gloss_fm = QFontMetrics(gloss_font)
        gloss_h = gloss_fm.lineSpacing() + 4
        han_h = han_fm.height() + 6

        def make_cell(tok) -> QWidget:
            cell = QWidget()
            col = QVBoxLayout(cell)
            col.setContentsMargins(3, 0, 3, 0)
            col.setSpacing(3)

            is_han = news.has_han(tok.text)
            han_w = han_fm.horizontalAdvance(tok.text) if is_han else QFontMetrics(latin_font).horizontalAdvance(tok.text)

            if show_pinyin:
                plab = QLabel(tok.pinyin if is_han else "")
                plab.setFont(pin_font)
                plab.setAlignment(Qt.AlignCenter)
                plab.setStyleSheet(f"color: {t.MUTED}; background: transparent;")
                plab.setFixedHeight(gloss_h)
                col.addWidget(plab)

            wlab = QLabel(tok.text)
            wlab.setAlignment(Qt.AlignHCenter | Qt.AlignBottom)
            wlab.setFixedHeight(han_h)
            if not is_han:
                wlab.setFont(latin_font if tok.text.isascii() else han_font)
                wlab.setStyleSheet(f"color: {t.MUTED}; background: transparent;")
            elif tok.known:
                wlab.setFont(han_font)
                wlab.setStyleSheet(f"color: {t.INK}; background: transparent;")
            else:
                wlab.setFont(han_font)
                border = f"border-bottom: 1px dotted {t.LINE};" if show_glosses and tok.gloss else ""
                wlab.setStyleSheet(f"color: #5a5248; background: transparent; {border}")
            col.addWidget(wlab)

            glab = QLabel()
            glab.setFont(gloss_font)
            glab.setAlignment(Qt.AlignHCenter | Qt.AlignTop)
            glab.setWordWrap(True)
            if show_glosses and is_han and not tok.known and tok.gloss:
                glab.setText(tok.gloss)
                glab.setStyleSheet(f"color: {t.MUTED}; background: transparent;")
                max_w = max(han_w + 18, 124)
                rect = gloss_fm.boundingRect(0, 0, max_w, 1000, Qt.AlignHCenter | Qt.TextWordWrap, tok.gloss)
                glab.setMinimumWidth(max(han_w, min(rect.width() + 10, max_w)))
                glab.setMaximumWidth(max_w)
                glab.setFixedHeight(max(gloss_h, rect.height() + 6))
            else:
                glab.setText("")
                glab.setStyleSheet("background: transparent;")
                glab.setFixedHeight(gloss_h)
            col.addWidget(glab)
            return cell

        # Group trailing punctuation with the preceding token so commas and full stops never orphan on a new line.
        groups: list[list] = []
        for tok in tokens:
            if (groups and not news.has_han(tok.text)
                    and tok.text.strip() and all(ch in _CLOSING_PUNCT for ch in tok.text.strip())):
                groups[-1].append(tok)
            else:
                groups.append([tok])

        for grp in groups:
            if len(grp) == 1:
                flow.addWidget(make_cell(grp[0]))
            else:
                holder = QWidget()
                row = QHBoxLayout(holder)
                row.setContentsMargins(0, 0, 0, 0)
                row.setSpacing(0)
                for tok in grp:
                    row.addWidget(make_cell(tok), 0, Qt.AlignTop)
                flow.addWidget(holder)
