"""Reusable Swiss x Apple PySide6 motion & feedback primitives.

Implements the PySide6 adapter seam: interruptible pull-down drawers,
non-blocking floating edge toasts, and deterministic reduced-motion timing.
"""
from PySide6.QtCore import (
    QEasingCurve,
    QEvent,
    QParallelAnimationGroup,
    QPoint,
    QPropertyAnimation,
    QRectF,
    Qt,
    QTimer,
    Signal,
)
from PySide6.QtGui import QColor, QGuiApplication, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import (
    QGraphicsOpacityEffect,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from .theme import theme as make_theme


def is_reduced_motion(reduced=None):
    if reduced is not None:
        return bool(reduced)
    return QGuiApplication.platformName() == "offscreen"


def duration_ms(ms, *, reduced=None):
    return 0 if is_reduced_motion(reduced) else int(ms)


class PullDownDrawer(QWidget):
    """Interruptible height + opacity pull-down drawer (240ms open / 160ms close)."""

    toggled = Signal(bool)

    def __init__(self, content, parent=None, *, reduced=None):
        super().__init__(parent)
        self.content = content
        self.reduced = reduced
        self._opened = False
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Maximum)
        self.setMinimumHeight(0)
        self.setMaximumHeight(0)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addWidget(content)

        self.effect = QGraphicsOpacityEffect(self)
        self.effect.setOpacity(0.0)
        self.setGraphicsEffect(self.effect)

        self.group = QParallelAnimationGroup(self)
        self.size_track = QPropertyAnimation(self, b"maximumHeight")
        self.fade_track = QPropertyAnimation(self.effect, b"opacity")
        for track in (self.size_track, self.fade_track):
            track.setEasingCurve(QEasingCurve.Type.OutQuart)
            self.group.addAnimation(track)
        self.group.finished.connect(self._on_finished)
        self.hide()

    @property
    def is_open(self):
        return self._opened

    def _target_height(self):
        width = self.parentWidget().width() if self.parentWidget() else self.width()
        if width > 0 and self.content.hasHeightForWidth():
            return max(1, self.content.heightForWidth(width))
        self.content.adjustSize()
        return max(1, self.content.sizeHint().height())

    def set_open(self, opened):
        opened = bool(opened)
        changed = opened != self._opened
        self._opened = opened
        self.group.stop()
        current_height = self.height() if self.isVisible() else 0
        current_alpha = float(self.effect.opacity())
        target_height = self._target_height() if opened else 0
        target_alpha = 1.0 if opened else 0.0
        ms = duration_ms(240 if opened else 160, reduced=self.reduced)
        if opened:
            self.show()
        if ms == 0:
            self.setMaximumHeight(16777215 if opened else 0)
            self.effect.setOpacity(target_alpha)
            if not opened:
                self.hide()
            if changed:
                self.toggled.emit(opened)
            return
        for track, start, end in (
            (self.size_track, current_height, target_height),
            (self.fade_track, current_alpha, target_alpha),
        ):
            track.setStartValue(start)
            track.setEndValue(end)
            track.setDuration(ms)
        self.group.start()
        if changed:
            self.toggled.emit(opened)

    def sync_height(self):
        if self._opened and self.group.state() != QParallelAnimationGroup.State.Running:
            self.setMaximumHeight(16777215)

    def _on_finished(self):
        if self._opened:
            self.setMaximumHeight(16777215)
        else:
            self.setMaximumHeight(0)
            self.hide()


class ToastCard(QWidget):
    """Single Swiss x Apple floating toast card with hairline border + soft shadow."""

    dismissed = Signal(object)

    def __init__(self, title, detail, *, level="info", tokens=None, action_text=None,
                 action_callback=None, auto_close_ms=4500, reduced=None, parent=None):
        super().__init__(parent)
        self.level = level
        self.tokens = tokens or make_theme("light")
        self.reduced = reduced
        self._remaining = auto_close_ms if level != "error" else 0
        self._closing = False
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setFixedWidth(360)

        outer = QHBoxLayout(self)
        outer.setContentsMargins(18, 14, 14, 14)
        outer.setSpacing(12)

        body = QVBoxLayout()
        body.setContentsMargins(0, 0, 0, 0)
        body.setSpacing(4)
        self.title_label = QLabel(title)
        self.title_label.setTextFormat(Qt.TextFormat.PlainText)
        self.title_label.setWordWrap(True)
        self.title_label.setObjectName("toastTitle")
        body.addWidget(self.title_label)

        self.detail_label = QLabel(detail)
        self.detail_label.setTextFormat(Qt.TextFormat.PlainText)
        self.detail_label.setWordWrap(True)
        self.detail_label.setObjectName("toastDetail")
        self.detail_label.setVisible(bool(detail))
        body.addWidget(self.detail_label)
        outer.addLayout(body, 1)

        actions = QHBoxLayout()
        actions.setContentsMargins(0, 0, 0, 0)
        actions.setSpacing(6)
        self.action_button = None
        if action_text and action_callback:
            btn = QPushButton(action_text)
            btn.setObjectName("toastAction")
            btn.clicked.connect(lambda: (action_callback(), self.close_toast()))
            actions.addWidget(btn)
            self.action_button = btn
        self.close_button = QPushButton("×")
        self.close_button.setObjectName("toastClose")
        self.close_button.setFixedSize(26, 26)
        self.close_button.setAccessibleName("关闭通知")
        self.close_button.clicked.connect(self.close_toast)
        actions.addWidget(self.close_button, 0, Qt.AlignmentFlag.AlignTop)
        outer.addLayout(actions)

        self.effect = QGraphicsOpacityEffect(self)
        self.effect.setOpacity(1.0)
        self.setGraphicsEffect(self.effect)

        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.timeout.connect(self.close_toast)
        if self._remaining > 0:
            self.timer.start(self._remaining)

        self.apply_tokens(self.tokens)

    def apply_tokens(self, tokens):
        self.tokens = tokens
        accent = {
            "ok": tokens.ok,
            "warn": tokens.warn,
            "error": tokens.err,
        }.get(self.level, tokens.accent)
        self.setStyleSheet(f"""
            QLabel#toastTitle {{ color:{tokens.text}; background:transparent; font-size:14px; font-weight:700; }}
            QLabel#toastDetail {{ color:{tokens.muted}; background:transparent; font-size:13px; }}
            QPushButton#toastAction {{
                background:transparent; color:{accent}; border:1px solid {tokens.border};
                border-radius:6px; padding:4px 10px; font-size:13px; font-weight:600;
            }}
            QPushButton#toastAction:hover {{ background:{tokens.hover}; border-color:{accent}; }}
            QPushButton#toastAction:pressed {{ background:{tokens.press}; }}
            QPushButton#toastClose {{
                background:transparent; color:{tokens.muted}; border:0; border-radius:6px;
                padding:0; font-size:16px; font-weight:700;
            }}
            QPushButton#toastClose:hover {{ background:{tokens.hover}; color:{tokens.text}; }}
            QPushButton#toastClose:pressed {{ background:{tokens.press}; }}
        """)
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        t = self.tokens
        rect = QRectF(self.rect()).adjusted(4, 4, -4, -6)
        shadow_alpha = 46 if t.dark else 20
        for spread, dy, alpha in ((3, 4, shadow_alpha // 2), (1, 2, shadow_alpha)):
            shadow = QColor(0, 0, 0, alpha)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(shadow)
            painter.drawRoundedRect(rect.adjusted(-spread, dy - spread, spread, dy + spread), 12, 12)
        bg = QColor(t.err_bg if self.level == "error" else t.surface)
        border = QColor(t.err if self.level == "error" else t.border)
        painter.setBrush(bg)
        painter.setPen(QPen(border, 1))
        painter.drawRoundedRect(rect, 12, 12)

        stripe_color = {
            "ok": t.ok,
            "warn": t.warn,
            "error": t.err,
        }.get(self.level, t.accent)
        clip = QPainterPath()
        clip.addRoundedRect(rect, 12, 12)
        painter.setClipPath(clip)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(stripe_color))
        painter.drawRect(QRectF(rect.x(), rect.y(), 4, rect.height()))
        painter.end()

    def enterEvent(self, event):
        if self.timer.isActive():
            self._remaining = max(500, self.timer.remainingTime())
            self.timer.stop()
        super().enterEvent(event)

    def leaveEvent(self, event):
        if not self._closing and self.level != "error" and self._remaining > 0:
            self.timer.start(self._remaining)
        super().leaveEvent(event)

    def close_toast(self):
        if self._closing:
            return
        self._closing = True
        self.timer.stop()
        self.dismissed.emit(self)


class ToastOverlay(QWidget):
    """Top-right floating toast stack parented to QMainWindow (max 3 cards)."""

    def __init__(self, parent, *, tokens=None, reduced=None):
        super().__init__(parent)
        self.tokens = tokens or make_theme("light")
        self.reduced = reduced
        self.cards = []
        self._anims = {}
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.hide()

    def apply_tokens(self, tokens):
        self.tokens = tokens
        for card in self.cards:
            card.apply_tokens(tokens)

    def push(self, title, detail="", *, level="info", action_text=None,
             action_callback=None, auto_close_ms=4500):
        card = ToastCard(
            title, detail, level=level, tokens=self.tokens,
            action_text=action_text, action_callback=action_callback,
            auto_close_ms=auto_close_ms, reduced=self.reduced, parent=self,
        )
        card.dismissed.connect(self._remove_card)
        while len(self.cards) >= 3:
            self._cleanup_card(self.cards[0])
        self.cards.append(card)
        card.adjustSize()
        card.show()
        self.show()
        self.raise_()
        self._layout_cards(animate_new=card)
        return card

    def dismiss_top(self):
        if self.cards:
            self.cards[-1].close_toast()
            return True
        return False

    def _release_anim(self, card):
        anim = self._anims.pop(card, None)
        if anim:
            anim.stop()
            anim.deleteLater()

    def _cleanup_card(self, card):
        if card in self.cards:
            self.cards.remove(card)
        self._release_anim(card)
        card.timer.stop()
        card.hide()
        card.deleteLater()

    def _remove_card(self, card):
        if card not in self.cards:
            return
        self._cleanup_card(card)
        if not self.cards:
            self.hide()
        else:
            self._layout_cards()

    def reposition(self):
        if not self.cards:
            return
        self._layout_cards()

    def _layout_cards(self, animate_new=None):
        parent = self.parentWidget()
        if not parent or not self.cards:
            return
        margin_right, margin_top, gap = 20, 16, 8
        width = max(card.width() for card in self.cards)
        total_height = sum(card.sizeHint().height() for card in self.cards) + gap * (len(self.cards) - 1)
        x = max(12, parent.width() - width - margin_right)
        self.setGeometry(x, margin_top, width, total_height + 16)
        self.raise_()
        y = 0
        ms = duration_ms(200, reduced=self.reduced)
        for card in self.cards:
            h = card.sizeHint().height()
            target = QPoint(0, y)
            if card is animate_new and ms > 0:
                card.move(target + QPoint(0, -8))
                card.effect.setOpacity(0.0)
                group = QParallelAnimationGroup(self)
                pos_anim = QPropertyAnimation(card, b"pos")
                pos_anim.setStartValue(target + QPoint(0, -8))
                pos_anim.setEndValue(target)
                pos_anim.setDuration(ms)
                pos_anim.setEasingCurve(QEasingCurve.Type.OutQuint)
                op_anim = QPropertyAnimation(card.effect, b"opacity")
                op_anim.setStartValue(0.0)
                op_anim.setEndValue(1.0)
                op_anim.setDuration(ms)
                op_anim.setEasingCurve(QEasingCurve.Type.OutQuint)
                group.addAnimation(pos_anim)
                group.addAnimation(op_anim)
                self._release_anim(card)
                self._anims[card] = group
                group.finished.connect(lambda c=card: self._release_anim(c))
                group.start()
            else:
                card.move(target)
                card.effect.setOpacity(1.0)
            y += h + gap
