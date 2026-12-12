"""
Floating cream-pastel To-Do List window for VideoPet.
Styled to match the cozy cream-ivory card reference:
  - Soft warm cream card (#FFFDF5) with rounded corners & warm shadow
  - Header: cute painted yellow star + "今日待办" + pastel lavender "done/total" badge
  - Rows: sky-blue rounded checkmarks (#A9D2F7) + strikethrough on done, double-click to edit, hover delete
  - Footer: sleek sky-blue/blush progress bar + raised "+" button (toggles inline add bar)
"""

from __future__ import annotations

import datetime
import json
import math
import os
import uuid
from typing import Any

from PyQt6.QtCore import QPoint, QPointF, QRectF, Qt, pyqtSignal
from PyQt6.QtGui import QBrush, QColor, QPainter, QPainterPath, QPen, QPolygonF
from PyQt6.QtWidgets import (
    QFrame,
    QGraphicsDropShadowEffect,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)


def _load_todos(path: str) -> list[dict[str, Any]]:
    if os.path.exists(path):
        try:
            with open(path, "r", encoding="utf-8") as f:
                items = json.load(f)
            if isinstance(items, list):
                return items
        except Exception:
            pass
    return [
        {
            "id": str(uuid.uuid4()),
            "text": "输入新待办回车添加，双击条目可修改",
            "done": False,
            "created_at": datetime.datetime.now().strftime("%Y-%m-%d %H:%M"),
        }
    ]


def _save_todos(path: str, todos: list[dict[str, Any]]) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    try:
        with open(path, "w", encoding="utf-8") as f:
            json.dump(todos, f, ensure_ascii=False, indent=2)
    except Exception:
        pass


class CuteStarIcon(QWidget):
    """Custom-painted soft rounded yellow star icon matching the reference."""

    def __init__(self, size: int = 24, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setFixedSize(size, size)

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        w, h = self.width(), self.height()
        cx, cy = w * 0.5, h * 0.52
        r_out = min(w, h) * 0.44
        r_in = r_out * 0.48
        pts: list[QPointF] = []
        for i in range(10):
            ang = math.radians(-90 + i * 36)
            r = r_out if i % 2 == 0 else r_in
            pts.append(QPointF(cx + r * math.cos(ang), cy + r * math.sin(ang)))
        path = QPainterPath()
        # Smooth rounded star corners via quadratic Bezier midpoints
        n = len(pts)
        for i in range(n):
            p_prev = pts[(i - 1) % n]
            p_cur = pts[i]
            p_next = pts[(i + 1) % n]
            m1 = QPointF(p_cur.x() * 0.72 + p_prev.x() * 0.28, p_cur.y() * 0.72 + p_prev.y() * 0.28)
            m2 = QPointF(p_cur.x() * 0.72 + p_next.x() * 0.28, p_cur.y() * 0.72 + p_next.y() * 0.28)
            if i == 0:
                path.moveTo(m1)
            else:
                path.lineTo(m1)
            path.quadTo(p_cur, m2)
        path.closeSubpath()
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QBrush(QColor("#FCE08B")))
        p.drawPath(path)


class CuteCheckBox(QWidget):
    """Custom-painted rounded square checkbox: sky-blue #A9D2F7 with crisp white checkmark when checked."""

    toggled = pyqtSignal(bool)

    def __init__(self, checked: bool = False, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._checked = checked
        self.setFixedSize(22, 22)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def isChecked(self) -> bool:
        return self._checked

    def setChecked(self, val: bool) -> None:
        if self._checked != val:
            self._checked = val
            self.update()

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._checked = not self._checked
            self.update()
            self.toggled.emit(self._checked)
            event.accept()

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        rect = QRectF(1.5, 1.5, self.width() - 3.0, self.height() - 3.0)
        if self._checked:
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QBrush(QColor("#A9D2F7")))
            p.drawRoundedRect(rect, 7.0, 7.0)
            pen = QPen(QColor("#FFFFFF"), 2.3, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
            p.setPen(pen)
            p.drawLine(QPointF(6.2, 11.2), QPointF(9.6, 14.6))
            p.drawLine(QPointF(9.6, 14.6), QPointF(15.8, 7.6))
        else:
            p.setBrush(QBrush(QColor("#FFFDF5")))
            p.setPen(QPen(QColor("#D6C3BB"), 1.8))
            p.drawRoundedRect(rect, 7.0, 7.0)


class SoftProgressBar(QWidget):
    """Sleek pill progress bar matching the reference (sky-blue fill on warm blush track)."""

    def __init__(self, fill_color: str = "#A9D2F7", track_color: str = "#EAD6D0", parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._progress = 0.0
        self._fill = QColor(fill_color)
        self._track = QColor(track_color)
        self.setFixedHeight(8)

    def set_progress(self, ratio: float) -> None:
        self._progress = max(0.0, min(1.0, float(ratio)))
        self.update()

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        w, h = float(self.width()), float(self.height())
        r = h * 0.5
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QBrush(self._track))
        p.drawRoundedRect(QRectF(0, 0, w, h), r, r)
        if self._progress > 0.005:
            fw = max(h, w * self._progress)
            p.setBrush(QBrush(self._fill))
            p.drawRoundedRect(QRectF(0, 0, min(w, fw), h), r, r)


class TodoRow(QFrame):
    toggled = pyqtSignal(str, bool)
    deleted = pyqtSignal(str)
    edited = pyqtSignal(str, str)

    def __init__(self, item: dict[str, Any], parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.item_id = str(item["id"])
        self._done = bool(item.get("done", False))
        self.setObjectName("TodoRow")

        row = QHBoxLayout(self)
        row.setContentsMargins(4, 5, 4, 5)
        row.setSpacing(11)

        self.cb = CuteCheckBox(self._done, self)
        self.cb.toggled.connect(self._on_toggle)
        row.addWidget(self.cb)

        self.lbl = QLabel(str(item.get("text", "")), self)
        self.lbl.setWordWrap(True)
        self.lbl.setObjectName("TodoText")
        self.lbl.mouseDoubleClickEvent = self._start_edit  # type: ignore[method-assign]
        row.addWidget(self.lbl, 1)

        self.edit = QLineEdit(str(item.get("text", "")), self)
        self.edit.setObjectName("TodoEdit")
        self.edit.setVisible(False)
        self.edit.returnPressed.connect(self._finish_edit)
        self.edit.editingFinished.connect(self._finish_edit)
        row.addWidget(self.edit, 1)

        self.del_btn = QPushButton("×", self)
        self.del_btn.setObjectName("DelBtn")
        self.del_btn.setFixedSize(20, 20)
        self.del_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.del_btn.setToolTip("删除")
        self.del_btn.setVisible(False)
        self.del_btn.clicked.connect(lambda: self.deleted.emit(self.item_id))
        row.addWidget(self.del_btn)

        self._apply_text_style()

    def enterEvent(self, event) -> None:
        self.del_btn.setVisible(True)
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:
        self.del_btn.setVisible(False)
        super().leaveEvent(event)

    def _apply_text_style(self) -> None:
        if self._done:
            self.lbl.setStyleSheet(
                'font-family: "Microsoft YaHei UI", "YouYuan"; '
                "font-size: 15px; font-weight: 500; color: #7C6E66; text-decoration: line-through;"
            )
        else:
            self.lbl.setStyleSheet(
                'font-family: "Microsoft YaHei UI", "YouYuan"; '
                "font-size: 15px; font-weight: 500; color: #594A42;"
            )

    def _on_toggle(self, checked: bool) -> None:
        self._done = checked
        self._apply_text_style()
        self.toggled.emit(self.item_id, self._done)

    def _start_edit(self, _event) -> None:
        self.edit.setText(self.lbl.text())
        self.lbl.setVisible(False)
        self.edit.setVisible(True)
        self.edit.setFocus()
        self.edit.selectAll()

    def _finish_edit(self) -> None:
        if not self.edit.isVisible():
            return
        new_text = self.edit.text().strip()
        self.edit.setVisible(False)
        self.lbl.setVisible(True)
        if new_text and new_text != self.lbl.text():
            self.lbl.setText(new_text)
            self.edited.emit(self.item_id, new_text)


class TodoWindow(QWidget):
    todos_changed = pyqtSignal(int)

    def __init__(self, storage_path: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._storage_path = storage_path
        self._todos: list[dict[str, Any]] = _load_todos(storage_path)
        self._drag_pos: QPoint | None = None

        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setFixedWidth(308)
        self.setMinimumHeight(310)
        self.setMaximumHeight(460)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(16, 16, 16, 18)

        self.card = QFrame(self)
        self.card.setObjectName("TodoCard")
        shadow = QGraphicsDropShadowEffect(self.card)
        shadow.setBlurRadius(26)
        shadow.setOffset(0, 7)
        shadow.setColor(QColor(115, 98, 84, 42))
        self.card.setGraphicsEffect(shadow)
        outer.addWidget(self.card)

        root = QVBoxLayout(self.card)
        root.setContentsMargins(20, 18, 20, 18)
        root.setSpacing(12)

        # Header: Star + "今日待办" + "2/4" lavender pill + subtle close
        hdr = QHBoxLayout()
        hdr.setSpacing(8)
        hdr.addWidget(CuteStarIcon(24, self.card))

        title = QLabel("今日待办", self.card)
        title.setObjectName("TodoTitle")
        hdr.addWidget(title)
        hdr.addStretch()

        self.count_pill = QLabel("0/0", self.card)
        self.count_pill.setObjectName("CountPill")
        self.count_pill.setAlignment(Qt.AlignmentFlag.AlignCenter)
        hdr.addWidget(self.count_pill)

        close_btn = QPushButton("×", self.card)
        close_btn.setObjectName("CloseBtn")
        close_btn.setFixedSize(22, 22)
        close_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        close_btn.clicked.connect(self.hide)
        hdr.addWidget(close_btn)
        root.addLayout(hdr)

        # Scrollable todo rows
        self.scroll = QScrollArea(self.card)
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.scroll.setObjectName("TodoScroll")
        self.list_host = QWidget()
        self.list_host.setObjectName("ListHost")
        self.list_layout = QVBoxLayout(self.list_host)
        self.list_layout.setContentsMargins(0, 2, 0, 2)
        self.list_layout.setSpacing(6)
        self.list_layout.addStretch()
        self.scroll.setWidget(self.list_host)
        root.addWidget(self.scroll, 1)

        # Collapsible inline add-todo input bar (revealed when clicking "+")
        self.add_bar = QWidget(self.card)
        add_lay = QHBoxLayout(self.add_bar)
        add_lay.setContentsMargins(0, 2, 0, 0)
        add_lay.setSpacing(6)
        self.input_box = QLineEdit(self.add_bar)
        self.input_box.setObjectName("AddInput")
        self.input_box.setPlaceholderText("输入新待办，按回车添加...")
        self.input_box.returnPressed.connect(self._add_todo)
        add_lay.addWidget(self.input_box, 1)

        confirm_btn = QPushButton("添加", self.add_bar)
        confirm_btn.setObjectName("ConfirmAddBtn")
        confirm_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        confirm_btn.clicked.connect(self._add_todo)
        add_lay.addWidget(confirm_btn)
        self.add_bar.setVisible(False)
        root.addWidget(self.add_bar)

        # Footer: sleek progress bar + raised "+" button (matches reference!)
        footer = QHBoxLayout()
        footer.setSpacing(12)
        self.progress_bar = SoftProgressBar("#A9D2F7", "#EAD6D0", self.card)
        footer.addWidget(self.progress_bar, 1)

        self.plus_btn = QPushButton("+", self.card)
        self.plus_btn.setObjectName("PlusBtn")
        self.plus_btn.setFixedSize(28, 28)
        self.plus_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.plus_btn.setToolTip("添加新待办")
        self.plus_btn.clicked.connect(self._toggle_add_bar)
        footer.addWidget(self.plus_btn)
        root.addLayout(footer)

        self.setStyleSheet(
            """
            #TodoCard {
                background-color: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #FDFBEF, stop:1 #F9F7E8);
                border: 2px solid #FFFFFF;
                border-radius: 26px;
            }
            #TodoTitle {
                font-family: "Microsoft YaHei UI", "YouYuan";
                font-size: 19px;
                font-weight: 700;
                color: #685E52;
            }
            #CountPill {
                font-family: "Arial Rounded MT Bold", "Segoe UI", "YouYuan";
                font-size: 13px;
                font-weight: 700;
                color: #594A42;
                background-color: #E4EAFA;
                border-radius: 11px;
                padding: 3px 11px;
                min-width: 34px;
            }
            #CloseBtn {
                border: none;
                background: transparent;
                color: #B8A9A0;
                font-size: 17px;
                font-weight: 700;
                border-radius: 11px;
            }
            #CloseBtn:hover {
                background: #F4ECE6;
                color: #594A42;
            }
            #TodoScroll, #ListHost {
                background: transparent;
            }
            QScrollBar:vertical {
                width: 5px;
                background: transparent;
            }
            QScrollBar::handle:vertical {
                background: #E2D5CE;
                border-radius: 2px;
                min-height: 20px;
            }
            QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {
                height: 0px;
            }
            #TodoRow {
                background: transparent;
                border-radius: 10px;
            }
            #TodoRow:hover {
                background-color: rgba(244, 236, 228, 120);
            }
            #TodoEdit {
                font-family: "YouYuan", "幼圆", "Microsoft YaHei UI";
                font-size: 15px;
                color: #594A42;
                background: #FFFFFF;
                border: 1.5px solid #A9D2F7;
                border-radius: 8px;
                padding: 2px 6px;
            }
            #DelBtn {
                border: none;
                background: transparent;
                color: #C4B4AB;
                font-size: 15px;
                font-weight: 700;
                border-radius: 10px;
            }
            #DelBtn:hover {
                background-color: #FADADD;
                color: #B84A5E;
            }
            #AddInput {
                font-family: "YouYuan", "幼圆", "Microsoft YaHei UI";
                font-size: 13px;
                color: #594A42;
                background: #FFFFFF;
                border: 1.5px solid #E5DCD5;
                border-radius: 10px;
                padding: 5px 10px;
            }
            #AddInput:focus {
                border-color: #A9D2F7;
            }
            #ConfirmAddBtn {
                font-family: "YouYuan", "幼圆", "Microsoft YaHei UI";
                font-size: 12px;
                font-weight: 700;
                color: #594A42;
                background-color: #A9D2F7;
                border: none;
                border-radius: 10px;
                padding: 6px 11px;
            }
            #ConfirmAddBtn:hover {
                background-color: #8FC4F4;
            }
            #PlusBtn {
                font-family: "Segoe UI", sans-serif;
                font-size: 18px;
                font-weight: 600;
                color: #594A42;
                background-color: #FBF6EE;
                border: 1.5px solid #EFE5DA;
                border-radius: 9px;
                padding-bottom: 2px;
            }
            #PlusBtn:hover {
                background-color: #F3EAD9;
            }
            """
        )

        self._rebuild_list()

    def pending_count(self) -> int:
        return sum(1 for t in self._todos if not t.get("done", False))

    def _toggle_add_bar(self) -> None:
        show = not self.add_bar.isVisible()
        self.add_bar.setVisible(show)
        if show:
            self.input_box.setFocus()

    def _rebuild_list(self) -> None:
        while self.list_layout.count() > 1:
            child = self.list_layout.takeAt(0)
            if child and child.widget():
                child.widget().deleteLater()

        ordered = sorted(self._todos, key=lambda x: (bool(x.get("done", False)), x.get("created_at", "")))
        if not ordered:
            empty = QLabel("今天还没有待办，点右下角 + 添加~", self.list_host)
            empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
            empty.setStyleSheet(
                'font-family: "YouYuan", "幼圆", "Microsoft YaHei UI"; '
                "font-size: 13px; color: #A69890; padding: 28px 0;"
            )
            self.list_layout.insertWidget(0, empty)
        else:
            for item in ordered:
                row = TodoRow(item, self.list_host)
                row.toggled.connect(self._on_toggle)
                row.deleted.connect(self._on_delete)
                row.edited.connect(self._on_edit)
                self.list_layout.insertWidget(self.list_layout.count() - 1, row)

        total = len(self._todos)
        done = sum(1 for t in self._todos if t.get("done", False))
        self.count_pill.setText(f"{done}/{total}")
        self.progress_bar.set_progress((done / total) if total > 0 else 0.0)
        self.todos_changed.emit(total - done)

    def _add_todo(self) -> None:
        text = self.input_box.text().strip()
        if not text:
            return
        self._todos.append(
            {
                "id": str(uuid.uuid4()),
                "text": text,
                "done": False,
                "created_at": datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            }
        )
        self.input_box.clear()
        _save_todos(self._storage_path, self._todos)
        self._rebuild_list()

    def _on_toggle(self, item_id: str, done: bool) -> None:
        for t in self._todos:
            if t["id"] == item_id:
                t["done"] = done
                break
        _save_todos(self._storage_path, self._todos)
        self._rebuild_list()

    def _on_delete(self, item_id: str) -> None:
        self._todos = [t for t in self._todos if t["id"] != item_id]
        _save_todos(self._storage_path, self._todos)
        self._rebuild_list()

    def _on_edit(self, item_id: str, new_text: str) -> None:
        for t in self._todos:
            if t["id"] == item_id:
                t["text"] = new_text
                break
        _save_todos(self._storage_path, self._todos)
        self._rebuild_list()

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._drag_pos = event.globalPosition().toPoint() - self.frameGeometry().topLeft()
            event.accept()

    def mouseMoveEvent(self, event) -> None:
        if self._drag_pos is not None and event.buttons() & Qt.MouseButton.LeftButton:
            self.move(event.globalPosition().toPoint() - self._drag_pos)
            event.accept()

    def mouseReleaseEvent(self, event) -> None:
        self._drag_pos = None
