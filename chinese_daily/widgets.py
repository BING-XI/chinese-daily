"""Shared reusable widgets and row/header/pill builders for LessonWindow and info dialogs."""

from __future__ import annotations

from collections.abc import Callable

from PySide6.QtCore import QPoint, QPointF, QRect, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QFontInfo, QFontMetrics, QKeySequence, QPainter, QPainterPath, QPen, QShortcut
from PySide6.QtWidgets import (
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLayout,
    QLineEdit,
    QProgressBar,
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


class SingleLineEdit(QLineEdit):
    """Single-line input where Up moves the cursor to the start and Down moves it to the end
    (instead of being ignored on Linux and scrolling the enclosing QScrollArea)."""

    def keyPressEvent(self, event) -> None:
        mods = event.modifiers()
        if mods in (Qt.NoModifier, Qt.ShiftModifier):
            if event.key() == Qt.Key_Up:
                self.home(bool(mods & Qt.ShiftModifier))
                event.accept()
                return
            if event.key() == Qt.Key_Down:
                self.end(bool(mods & Qt.ShiftModifier))
                event.accept()
                return
        super().keyPressEvent(event)


class AnswerBox(SingleLineEdit):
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
    """Scrollable card dialog with a primary Close button, Space to scroll, and Enter/Esc to dismiss."""

    def __init__(self, title: str, parent=None, size: tuple[int, int] = (780, 820)):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.resize(*size)
        t.apply(self)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        self._scroll = QScrollArea()
        self._scroll.setWidgetResizable(True)
        self._scroll.setFrameShape(QFrame.NoFrame)
        outer.addWidget(self._scroll, 1)

        page = QWidget()
        page.setObjectName("page")
        row = QHBoxLayout(page)
        row.setContentsMargins(20, 20, 20, 20)
        card, self.body = t.frame("card", margins=(36, 28, 36, 28), spacing=10)
        card.setMaximumWidth(760)
        row.addStretch(1)
        row.addWidget(card, 100)
        row.addStretch(1)
        self._scroll.setWidget(page)

        footer = QHBoxLayout()
        footer.setContentsMargins(20, 6, 20, 16)
        footer.addStretch(1)
        close = QPushButton("Close  ⏎")
        close.setObjectName("primary")
        close.setMinimumSize(150, 42)
        close.setFont(t.font(11, bold=True))
        close.setFocusPolicy(Qt.NoFocus)
        close.setCursor(Qt.PointingHandCursor)
        close.clicked.connect(self.accept)
        footer.addWidget(close)
        footer.addStretch(1)
        outer.addLayout(footer)

        for key in ("Return", "Enter", "Escape"):
            QShortcut(QKeySequence(key), self, activated=self.accept)

    def keyPressEvent(self, event) -> None:
        if event.key() == Qt.Key_Space and event.modifiers() in (Qt.NoModifier, Qt.ShiftModifier):
            bar = self._scroll.verticalScrollBar()
            step = max(1, bar.pageStep())
            bar.setValue(bar.value() - step if event.modifiers() & Qt.ShiftModifier else bar.value() + step)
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
        on_token_click: Callable[[object], None] | None = None,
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
            is_han = news.has_han(tok.text)
            if is_han and on_token_click is not None:
                cell: QWidget = ClickRow()
                cell.setObjectName("glossedToken")
                cell.setToolTip("Click to inspect word")
                cell.clicked.connect(lambda tok=tok: on_token_click(tok))
            else:
                cell = QWidget()
            col = QVBoxLayout(cell)
            col.setContentsMargins(3, 0, 3, 0)
            col.setSpacing(3)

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


class StrokeAnimation(QWidget):
    """Compact clickable stroke-order widget: displays faint stroke guides with numbered start
    dots at rest, and animates each stroke smoothly in canonical order when clicked."""

    def __init__(self, char, size: int = 84, parent: QWidget | None = None):
        super().__init__(parent)
        self.medians: list[list[tuple[float, float]]] = list(char.medians) if char is not None else []
        self._size = size
        self.setFixedSize(size, size)
        self.setCursor(Qt.PointingHandCursor)
        self.setToolTip("Click to animate stroke order")
        self._playing = False
        self._stroke_idx = len(self.medians)
        self._frac = 1.0
        self._timer = QTimer(self)
        self._timer.setInterval(30)
        self._timer.timeout.connect(self._tick)

    def replay(self) -> None:
        if not self.medians:
            return
        self._playing = True
        self._stroke_idx = 0
        self._frac = 0.0
        self._timer.start()
        self.update()

    def _tick(self) -> None:
        self._frac += 0.14
        if self._frac >= 1.0:
            self._stroke_idx += 1
            self._frac = 0.0
            if self._stroke_idx >= len(self.medians):
                self._playing = False
                self._stroke_idx = len(self.medians)
                self._frac = 1.0
                self._timer.stop()
        self.update()

    def mouseReleaseEvent(self, event) -> None:
        if event.button() == Qt.LeftButton and self.rect().contains(event.position().toPoint()):
            self.replay()

    def _pt(self, x: float, y: float) -> QPointF:
        pad = 8.0
        span = self._size - 2 * pad
        return QPointF(pad + (x / 1024.0) * span, pad + (y / 1024.0) * span)

    def _path_for(self, pts: list[tuple[float, float]], frac: float = 1.0) -> QPainterPath:
        path = QPainterPath()
        if not pts:
            return path
        if len(pts) == 1 or frac <= 0.0:
            p0 = self._pt(*pts[0])
            path.moveTo(p0)
            path.lineTo(p0)
            return path
        segs = []
        total = 0.0
        for a, b in zip(pts, pts[1:]):
            d = ((b[0] - a[0]) ** 2 + (b[1] - a[1]) ** 2) ** 0.5
            segs.append((a, b, d))
            total += d
        target = total * min(1.0, frac)
        path.moveTo(self._pt(*pts[0]))
        walked = 0.0
        for a, b, d in segs:
            if walked + d <= target or d <= 1e-6:
                path.lineTo(self._pt(*b))
                walked += d
            else:
                r = (target - walked) / d
                path.lineTo(self._pt(a[0] + (b[0] - a[0]) * r, a[1] + (b[1] - a[1]) * r))
                break
        return path

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        # Paper card background and faint crosshairs
        p.setBrush(QColor("#fbf8f2"))
        p.setPen(QPen(QColor(t.LINE), 1))
        p.drawRoundedRect(self.rect().adjusted(0, 0, -1, -1), 8, 8)
        mid = self._size / 2
        dash = QPen(QColor("#e7dfd1"), 1, Qt.DashLine)
        p.setPen(dash)
        p.drawLine(QPointF(mid, 6), QPointF(mid, self._size - 6))
        p.drawLine(QPointF(6, mid), QPointF(self._size - 6, mid))

        stroke_w = max(2.2, self._size / 26.0)
        # Faint full guide strokes
        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(QColor("#e2d9ca"), stroke_w, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        for m in self.medians:
            p.drawPath(self._path_for(m, 1.0))

        # Drawn strokes so far
        ink_pen = QPen(QColor(t.INK), stroke_w, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin)
        acc_pen = QPen(QColor(t.ACCENT), stroke_w + 0.5, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin)
        for i, m in enumerate(self.medians):
            if i < self._stroke_idx:
                p.setPen(ink_pen)
                p.drawPath(self._path_for(m, 1.0))
            elif self._playing and i == self._stroke_idx:
                p.setPen(acc_pen)
                p.drawPath(self._path_for(m, self._frac))

        # Show the active stroke's numbered start badge while playing, and a subtle play indicator at rest.
        if self._playing and 0 <= self._stroke_idx < len(self.medians) and self.medians[self._stroke_idx]:
            pt = self._pt(*self.medians[self._stroke_idx][0])
            r = max(6.0, self._size / 13.0)
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(t.ACCENT))
            p.drawEllipse(pt, r, r)
            dot_font = t.font(max(6.5, self._size / 12.0), bold=True)
            p.setFont(dot_font)
            p.setPen(QColor("#ffffff"))
            p.drawText(QRect(int(pt.x() - r), int(pt.y() - r), int(2 * r), int(2 * r)),
                       Qt.AlignCenter, str(self._stroke_idx + 1))
        elif self.medians:
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(t.MUTED))
            s = self._size
            tri = QPainterPath()
            tri.moveTo(s - 12, s - 13)
            tri.lineTo(s - 12, s - 6)
            tri.lineTo(s - 6, s - 9.5)
            tri.closeSubpath()
            p.drawPath(tri)
        p.end()


class DesktopSidebar(QFrame):
    """Persistent PC left sidebar with navigation, live today's stats, and active hardware status."""

    WIDTH = 268

    def __init__(self, callbacks: dict[str, Callable[[], None]], parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("sidebar")
        self.setFixedWidth(self.WIDTH)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setFocusPolicy(Qt.NoFocus)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        scroll.setStyleSheet("QScrollArea, QScrollArea > QWidget > QWidget { background: #ede6d9; }")
        outer.addWidget(scroll, 1)

        inner = QWidget()
        inner.setStyleSheet("background: #ede6d9;")
        lay = QVBoxLayout(inner)
        lay.setContentsMargins(12, 14, 12, 14)
        lay.setSpacing(10)
        scroll.setWidget(inner)

        # Brand + study day header
        head = QVBoxLayout()
        head.setSpacing(1)
        self.brand = t.label("Chinese Daily", 13, t.INK, bold=True, wrap=False)
        self.day_label = t.label("", 9, t.MUTED, wrap=False)
        head.addWidget(self.brand)
        head.addWidget(self.day_label)
        lay.addLayout(head)

        # Navigation buttons
        lay.addWidget(t.label("STUDY & REFERENCE", 8, t.MUTED, bold=True, wrap=False))
        nav_lay = QVBoxLayout()
        nav_lay.setSpacing(2)
        self.nav_buttons: dict[str, QPushButton] = {}
        self.nav_badges: dict[str, QLabel] = {}
        nav_spec = [
            ("round", "Today's round", ""),
            ("news", "News reader", "N"),
            ("words", "Word list", "W"),
            ("course", "Pronunciation", "C"),
            ("hearing", "Tone drills", "T"),
            ("sounds", "Sounds guide", "V"),
            ("tones", "Tone mistakes", "M"),
            ("pinyin", "Pinyin guide", "F1"),
            ("guide", "User guide", "G"),
            ("settings", "Settings", "S"),
        ]
        for key, text, shortcut in nav_spec:
            btn = QPushButton()
            btn.setObjectName("nav")
            btn.setFixedHeight(30)
            btn.setFocusPolicy(Qt.NoFocus)
            btn.setCursor(Qt.PointingHandCursor)
            row = QHBoxLayout(btn)
            row.setContentsMargins(6, 0, 10, 0)
            row.setSpacing(7)
            bar = QFrame()
            bar.setFixedSize(3, 15)
            bar.setStyleSheet(f"background: {t.ACCENT}; border-radius: 1px;")
            bar.setAttribute(Qt.WA_TransparentForMouseEvents)
            bar_pol = bar.sizePolicy()
            bar_pol.setRetainSizeWhenHidden(True)
            bar.setSizePolicy(bar_pol)
            bar.hide()
            name_lab = t.label(text, 10, t.INK, wrap=False)
            name_lab.setAttribute(Qt.WA_TransparentForMouseEvents)
            badge_lab = t.label(shortcut, 8.5, t.MUTED, align=Qt.AlignRight | Qt.AlignVCenter, wrap=False)
            badge_lab.setAttribute(Qt.WA_TransparentForMouseEvents)
            row.addWidget(bar, 0, Qt.AlignVCenter)
            row.addWidget(name_lab, 1, Qt.AlignVCenter)
            row.addWidget(badge_lab, 0, Qt.AlignVCenter)
            btn.setProperty("nameLabel", name_lab)
            btn.setProperty("accentBar", bar)
            if key in callbacks:
                btn.clicked.connect(lambda _checked=False, fn=callbacks[key]: fn())
            nav_lay.addWidget(btn)
            self.nav_buttons[key] = btn
            self.nav_badges[key] = badge_lab
        lay.addLayout(nav_lay)

        # Live Today's Progress card
        lay.addWidget(t.label("TODAY'S PROGRESS", 8, t.MUTED, bold=True, wrap=False))
        stats_card = QFrame()
        stats_card.setObjectName("sidecard")
        sl = QVBoxLayout(stats_card)
        sl.setContentsMargins(10, 9, 10, 9)
        sl.setSpacing(4)
        self.round_summary = t.label("", 9.5, t.INK, bold=True)
        sl.addWidget(self.round_summary)
        self.side_progress = QProgressBar()
        self.side_progress.setObjectName("progress")
        self.side_progress.setTextVisible(False)
        self.side_progress.setFixedHeight(5)
        self.side_progress.setRange(0, 1000)
        sl.addWidget(self.side_progress)
        self.stat_accuracy = t.label("", 9, t.MUTED)
        self.stat_sentences = t.label("", 9, t.MUTED)
        self.stat_vocab = t.label("", 9, t.MUTED)
        self.stat_tomorrow = t.label("", 9, t.MUTED)
        for lab in (self.stat_accuracy, self.stat_sentences, self.stat_vocab, self.stat_tomorrow):
            sl.addWidget(lab)
        lay.addWidget(stats_card)

        # Live Hardware & Grading card (click any item -> opens Settings immediately, even mid-test)
        lay.addWidget(t.label("HARDWARE & ENGINE", 8, t.MUTED, bold=True, wrap=False))
        hw_card = QFrame()
        hw_card.setObjectName("sidecard")
        hl = QVBoxLayout(hw_card)
        hl.setContentsMargins(6, 7, 6, 7)
        hl.setSpacing(3)

        open_settings_fn = callbacks.get("settings", lambda: None)

        def hw_row(title: str) -> QLabel:
            box = ClickRow()
            box.setObjectName("sidehw")
            box.setToolTip("Click to open Settings")
            box.clicked.connect(open_settings_fn)
            vl = QVBoxLayout(box)
            vl.setContentsMargins(6, 4, 6, 4)
            vl.setSpacing(1)
            k_lab = t.label(title, 7.5, t.MUTED, bold=True, wrap=False)
            k_lab.setAttribute(Qt.WA_TransparentForMouseEvents)
            v_lab = t.label("", 9, t.INK)
            v_lab.setAttribute(Qt.WA_TransparentForMouseEvents)
            vl.addWidget(k_lab)
            vl.addWidget(v_lab)
            hl.addWidget(box)
            return v_lab

        self.hw_mic = hw_row("MICROPHONE")
        meter_wrap = QHBoxLayout()
        meter_wrap.setContentsMargins(6, 0, 6, 3)
        self.mic_meter = QProgressBar()
        self.mic_meter.setObjectName("progress")
        self.mic_meter.setTextVisible(False)
        self.mic_meter.setFixedHeight(4)
        self.mic_meter.setRange(0, 100)
        self.mic_meter.setValue(0)
        meter_wrap.addWidget(self.mic_meter)
        hl.addLayout(meter_wrap)
        self.hw_pen = hw_row("PEN DISPLAY")
        self.hw_audio = hw_row("AUDIO & VOICE")
        self.hw_grader = hw_row("TRANSLATION GRADER")
        lay.addWidget(hw_card)
        lay.addStretch(1)

    def set_mic_level(self, level: float) -> None:
        self.mic_meter.setValue(max(0, min(100, int(level * 100))))

    def refresh(self, info: dict) -> None:
        self.day_label.setText(info.get("day_text", ""))
        active = info.get("active", "round")
        disabled = set(info.get("disabled", ()))
        badges = info.get("badges", {})
        tooltips = info.get("tooltips", {})
        for key, btn in self.nav_buttons.items():
            is_active = key == active
            btn.setProperty("active", "true" if is_active else "false")
            btn.setEnabled(key not in disabled)
            btn.setToolTip(tooltips.get(key, ""))
            name_lab = btn.property("nameLabel")
            if name_lab is not None:
                colour = t.ACCENT if is_active else ("#b5ac9d" if key in disabled else t.INK)
                name_lab.setStyleSheet(f"color: {colour}; background: transparent;")
            bar = btn.property("accentBar")
            if bar is not None:
                bar.setVisible(is_active)
            if key in badges:
                self.nav_badges[key].setText(badges[key])
            btn.style().unpolish(btn)
            btn.style().polish(btn)

        self.round_summary.setText(info.get("round_summary", ""))
        self.side_progress.setValue(int(info.get("progress", 0.0) * 1000))
        self.stat_accuracy.setText(info.get("accuracy", ""))
        self.stat_sentences.setText(info.get("sentences", ""))
        self.stat_vocab.setText(info.get("vocab", ""))
        self.stat_tomorrow.setText(info.get("tomorrow", ""))

        self.hw_mic.setText(info.get("mic", ""))
        self.hw_pen.setText(info.get("pen", ""))
        self.hw_audio.setText(info.get("audio", ""))
        self.hw_grader.setText(info.get("grader", ""))
        listening = bool(info.get("mic_listening"))
        self.mic_meter.setVisible(listening)
        if not listening:
            self.mic_meter.setValue(0)
