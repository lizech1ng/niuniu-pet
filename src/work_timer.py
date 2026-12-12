"""
Floating cream-pastel Work Timer card for VideoPet (single-click pet to toggle).
Matches the two cozy cream-ivory reference cards:
  1. "上班计时":
     - Cute smiling sun icon + "上班计时" + lavender status pill ("工作中" / "已暂停" / "未开始")
     - "今日已专注" + big rounded "03:42:18"
     - Sky-blue pill progress bar on warm cream track
     - Butter-yellow "暂停/开始/继续" pill + Sky-blue "重置" pill
  2. "下班倒计时":
     - Cute smiling crescent moon icon + "下班倒计时" + sakura-pink clickable "18:00" pill (click to edit time!)
     - "距离下班还有" + big rounded "02:17:42" (or cute "🎉 下班啦~" when finished!)
     - Sakura-pink sparkle progress bar with 4-point star at tip
     - Wide sakura-pink pill banner: "加油，马上解放！"
Click the top icon or tiny mode switcher button to toggle seamlessly between the two modes.
"""

from __future__ import annotations

import datetime
import math
import time
from typing import Any

from PyQt6.QtCore import QPoint, QPointF, QRectF, Qt, QTime, QTimer, pyqtSignal
from PyQt6.QtGui import QBrush, QColor, QPainter, QPainterPath, QPen
from PyQt6.QtWidgets import (
    QFrame,
    QGraphicsDropShadowEffect,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QTimeEdit,
    QVBoxLayout,
    QWidget,
)


def _format_hms(total_seconds: int) -> str:
    total_seconds = max(0, int(total_seconds))
    h, rem = divmod(total_seconds, 3600)
    m, s = divmod(rem, 60)
    return f"{h:02d}:{m:02d}:{s:02d}"


class CuteSunMoonIcon(QWidget):
    """Custom-painted smiling yellow sun (elapsed mode) or smiling crescent moon (countdown mode)."""

    clicked = pyqtSignal()

    def __init__(self, size: int = 28, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._mode = "elapsed"
        self.setFixedSize(size, size)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setToolTip("点击切换 上班计时 / 下班倒计时")

    def set_mode(self, mode: str) -> None:
        self._mode = mode
        self.update()

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit()
            event.accept()

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        w, h = float(self.width()), float(self.height())
        cx, cy = w * 0.5, h * 0.5

        if self._mode == "elapsed":
            # Sun rays
            p.setPen(QPen(QColor("#F8D775"), 2.0, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            for i in range(8):
                ang = math.radians(i * 45)
                p.drawLine(
                    QPointF(cx + math.cos(ang) * 9.5, cy + math.sin(ang) * 9.5),
                    QPointF(cx + math.cos(ang) * 12.2, cy + math.sin(ang) * 12.2),
                )
            # Warm yellow sun disc
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QBrush(QColor("#FDE79C")))
            p.drawEllipse(QPointF(cx, cy), 8.2, 8.2)
            # Rosy cheeks
            p.setBrush(QBrush(QColor(246, 182, 178, 165)))
            p.drawEllipse(QPointF(cx - 3.8, cy + 1.2), 1.6, 1.1)
            p.drawEllipse(QPointF(cx + 3.8, cy + 1.2), 1.6, 1.1)
            # Cute eyes & smile
            p.setBrush(QBrush(QColor("#685E52")))
            p.drawEllipse(QPointF(cx - 2.4, cy - 0.8), 1.0, 1.0)
            p.drawEllipse(QPointF(cx + 2.4, cy - 0.8), 1.0, 1.0)
            p.setPen(QPen(QColor("#685E52"), 1.2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawArc(QRectF(cx - 2.3, cy - 0.6, 4.6, 3.4), 210 * 16, 120 * 16)
        else:
            # Smiling pastel yellow crescent moon + tiny sparkle
            outer_path = QPainterPath()
            outer_path.addEllipse(QPointF(cx - 1.0, cy + 0.5), 10.2, 10.2)
            cut_path = QPainterPath()
            cut_path.addEllipse(QPointF(cx + 4.8, cy - 3.4), 8.4, 8.4)
            crescent = outer_path.subtracted(cut_path)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QBrush(QColor("#FDE79C")))
            p.drawPath(crescent)
            # Cute face on moon
            p.setBrush(QBrush(QColor(246, 182, 178, 155)))
            p.drawEllipse(QPointF(cx - 6.8, cy + 3.2), 1.5, 1.0)
            p.drawEllipse(QPointF(cx - 1.8, cy + 4.5), 1.5, 1.0)
            p.setBrush(QBrush(QColor("#685E52")))
            p.drawEllipse(QPointF(cx - 5.8, cy + 1.4), 0.95, 0.95)
            p.drawEllipse(QPointF(cx - 2.4, cy + 2.2), 0.95, 0.95)
            p.setPen(QPen(QColor("#685E52"), 1.1, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawArc(QRectF(cx - 5.4, cy + 2.2, 3.2, 2.4), 205 * 16, 125 * 16)
            # Tiny sparkle star top-right
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QBrush(QColor("#FDE79C")))
            sx, sy = cx + 7.2, cy - 6.5
            sp = QPainterPath()
            sp.moveTo(sx, sy - 3.2)
            sp.quadTo(sx, sy, sx + 3.2, sy)
            sp.quadTo(sx, sy, sx, sy + 3.2)
            sp.quadTo(sx, sy, sx - 3.2, sy)
            sp.quadTo(sx, sy, sx, sy - 3.2)
            p.drawPath(sp)


class TimerProgressBar(QWidget):
    """Pill progress bar: sky-blue for elapsed mode, sakura-pink with 4-point sparkle star for countdown mode."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._progress = 0.0
        self._mode = "elapsed"
        self.setFixedHeight(20)

    def set_state(self, mode: str, ratio: float) -> None:
        self._mode = mode
        self._progress = max(0.0, min(1.0, float(ratio)))
        self.update()

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        w, h = float(self.width()), float(self.height())
        bar_h = 8.0
        y0 = (h - bar_h) * 0.5
        r = bar_h * 0.5

        if self._mode == "elapsed":
            track_col = QColor("#F1E3C9")
            fill_col = QColor("#B4D8F0")
        else:
            track_col = QColor("#F4E4CB")
            fill_col = QColor("#F6CAC7")

        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QBrush(track_col))
        p.drawRoundedRect(QRectF(0, y0, w, bar_h), r, r)

        fw = max(bar_h, w * self._progress) if self._progress > 0.005 else 0.0
        if fw > 0:
            p.setBrush(QBrush(fill_col))
            p.drawRoundedRect(QRectF(0, y0, min(w, fw), bar_h), r, r)

        # Draw cute 4-point sparkle star at tip in countdown mode (matches Image 3!)
        if self._mode == "countdown":
            sx = max(9.0, min(w - 9.0, w * self._progress))
            sy = h * 0.5
            star = QPainterPath()
            outer = 8.5
            star.moveTo(sx, sy - outer)
            star.quadTo(sx, sy, sx + outer, sy)
            star.quadTo(sx, sy, sx, sy + outer)
            star.quadTo(sx, sy, sx - outer, sy)
            star.quadTo(sx, sy, sx, sy - outer)
            p.setPen(QPen(QColor("#D9B5B5"), 1.3))
            p.setBrush(QBrush(QColor("#FFFDF7")))
            p.drawPath(star)


class WorkTimerCard(QWidget):
    settings_dirty = pyqtSignal()
    off_work_state_changed = pyqtSignal(bool)

    def __init__(self, settings: dict[str, Any], parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._settings = settings
        self._off_work_reached = False
        self._drag_pos: QPoint | None = None

        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setFixedWidth(322)

        # Ensure timer defaults exist in settings
        self._settings.setdefault("timer_mode", "elapsed")  # "elapsed" | "countdown"
        self._settings.setdefault("work_start_ts", None)
        self._settings.setdefault("work_accum_sec", 0.0)
        self._settings.setdefault("work_paused", False)
        self._settings.setdefault("work_start_date", "")
        self._settings.setdefault("off_work_time", "18:00")

        # Reset stale work session from a previous day
        today = datetime.date.today().isoformat()
        if self._settings.get("work_start_date") != today:
            self._settings["work_start_ts"] = None
            self._settings["work_accum_sec"] = 0.0
            self._settings["work_paused"] = False
            self._settings["work_start_date"] = today

        outer = QVBoxLayout(self)
        outer.setContentsMargins(16, 16, 16, 18)

        self.card = QFrame(self)
        self.card.setObjectName("TimerCard")
        shadow = QGraphicsDropShadowEffect(self.card)
        shadow.setBlurRadius(26)
        shadow.setOffset(0, 7)
        shadow.setColor(QColor(115, 98, 84, 42))
        self.card.setGraphicsEffect(shadow)
        outer.addWidget(self.card)

        root = QVBoxLayout(self.card)
        root.setContentsMargins(20, 18, 20, 20)
        root.setSpacing(10)

        # Header row: Sun/Moon icon + Title + Right Badge ("工作中" or "18:00") + tiny mode toggle + close
        hdr = QHBoxLayout()
        hdr.setSpacing(7)

        self.icon_w = CuteSunMoonIcon(28, self.card)
        self.icon_w.clicked.connect(self._toggle_mode)
        hdr.addWidget(self.icon_w)

        self.title_lbl = QLabel("上班计时", self.card)
        self.title_lbl.setObjectName("CardTitle")
        self.title_lbl.setCursor(Qt.CursorShape.PointingHandCursor)
        self.title_lbl.mousePressEvent = lambda e: self._toggle_mode() if e.button() == Qt.MouseButton.LeftButton else None  # type: ignore[assignment]
        hdr.addWidget(self.title_lbl)
        hdr.addStretch()

        # Right status/time pill (clickable in countdown mode to adjust off-work time!)
        self.badge_btn = QPushButton("未开始", self.card)
        self.badge_btn.setObjectName("StatusBadge")
        self.badge_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.badge_btn.clicked.connect(self._on_badge_clicked)
        hdr.addWidget(self.badge_btn)

        # Tiny mode switch button (sun/moon)
        self.switch_btn = QPushButton("⇄", self.card)
        self.switch_btn.setObjectName("TinyIconBtn")
        self.switch_btn.setFixedSize(22, 22)
        self.switch_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.switch_btn.setToolTip("切换 上班计时 / 下班倒计时")
        self.switch_btn.clicked.connect(self._toggle_mode)
        hdr.addWidget(self.switch_btn)

        close_btn = QPushButton("×", self.card)
        close_btn.setObjectName("TinyIconBtn")
        close_btn.setFixedSize(20, 20)
        close_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        close_btn.clicked.connect(self.hide)
        hdr.addWidget(close_btn)
        root.addLayout(hdr)

        # Collapsible inline off-work time picker (opens when clicking "18:00" pill in countdown mode)
        self.picker_bar = QWidget(self.card)
        pl = QHBoxLayout(self.picker_bar)
        pl.setContentsMargins(2, 0, 2, 0)
        pl.setSpacing(6)
        pl_lbl = QLabel("设置下班时间", self.picker_bar)
        pl_lbl.setObjectName("SubHint")
        self.time_edit = QTimeEdit(self.picker_bar)
        self.time_edit.setObjectName("TimePicker")
        self.time_edit.setDisplayFormat("HH:mm")
        hh, mm = self._parse_off_time(str(self._settings.get("off_work_time", "18:00")))
        self.time_edit.setTime(QTime(hh, mm))
        self.time_edit.timeChanged.connect(self._on_off_time_changed)
        pl_ok = QPushButton("完成", self.picker_bar)
        pl_ok.setObjectName("PickerDoneBtn")
        pl_ok.setCursor(Qt.CursorShape.PointingHandCursor)
        pl_ok.clicked.connect(lambda: (self.picker_bar.setVisible(False), self.adjustSize()))
        pl.addWidget(pl_lbl)
        pl.addStretch()
        pl.addWidget(self.time_edit)
        pl.addWidget(pl_ok)
        self.picker_bar.setVisible(False)
        root.addWidget(self.picker_bar)

        # Subtitle ("今日已专注" / "距离下班还有")
        self.status_lbl = QLabel("今日已专注", self.card)
        self.status_lbl.setObjectName("SubLbl")
        self.status_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        root.addWidget(self.status_lbl)

        # Big rounded time display ("03:42:18" / "02:17:42" / "🎉 下班啦~")
        self.time_lbl = QLabel("00:00:00", self.card)
        self.time_lbl.setObjectName("BigTimeLbl")
        self.time_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        root.addWidget(self.time_lbl)

        # Progress bar (sky-blue in elapsed, sakura-pink + sparkle star in countdown)
        self.progress_bar = TimerProgressBar(self.card)
        root.addWidget(self.progress_bar)

        # Elapsed mode bottom buttons: Butter-Yellow "开始/暂停" + Sky-Blue "重置"
        self.elapsed_bar = QWidget(self.card)
        el = QHBoxLayout(self.elapsed_bar)
        el.setContentsMargins(2, 6, 2, 0)
        el.setSpacing(12)
        self.btn_clock_in = QPushButton("开始", self.elapsed_bar)
        self.btn_clock_in.setObjectName("YellowPillBtn")
        self.btn_clock_in.setFixedHeight(38)
        self.btn_clock_in.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_clock_in.clicked.connect(self._on_primary_elapsed_btn)

        self.btn_reset_work = QPushButton("重置", self.elapsed_bar)
        self.btn_reset_work.setObjectName("BluePillBtn")
        self.btn_reset_work.setFixedHeight(38)
        self.btn_reset_work.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_reset_work.clicked.connect(self._on_reset_work)
        el.addWidget(self.btn_clock_in, 1)
        el.addWidget(self.btn_reset_work, 1)
        root.addWidget(self.elapsed_bar)

        # Countdown mode bottom wide sakura-pink pill ("加油，马上解放！")
        self.countdown_bar = QWidget(self.card)
        cl = QHBoxLayout(self.countdown_bar)
        cl.setContentsMargins(2, 6, 2, 0)
        self.banner_btn = QPushButton("加油，马上解放！", self.countdown_bar)
        self.banner_btn.setObjectName("PinkBannerBtn")
        self.banner_btn.setFixedHeight(40)
        self.banner_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.banner_btn.setToolTip("点击可修改下班时间")
        self.banner_btn.clicked.connect(self._toggle_picker_bar)
        cl.addWidget(self.banner_btn, 1)
        root.addWidget(self.countdown_bar)

        self.setStyleSheet(
            """
            #TimerCard {
                background-color: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #FAFBED, stop:1 #F9F7E8);
                border: 2px solid #FFFFFF;
                border-radius: 26px;
            }
            #CardTitle {
                font-family: "Microsoft YaHei UI", "YouYuan";
                font-size: 18px;
                font-weight: 700;
                color: #685E52;
            }
            #StatusBadge {
                font-family: "Microsoft YaHei UI", "Arial Rounded MT Bold";
                font-size: 12px;
                font-weight: 600;
                color: #685E52;
                background-color: #E4EAFA;
                border: none;
                border-radius: 11px;
                padding: 4px 10px;
            }
            #StatusBadge[mode="countdown"] {
                background-color: #F8E1DB;
            }
            #StatusBadge:hover {
                background-color: #D7E0F8;
            }
            #StatusBadge[mode="countdown"]:hover {
                background-color: #F4D4CC;
            }
            #TinyIconBtn {
                border: none;
                background: transparent;
                color: #B8A9A0;
                font-size: 14px;
                font-weight: 700;
                border-radius: 10px;
            }
            #TinyIconBtn:hover {
                background: #F2ECE2;
                color: #685E52;
            }
            #SubLbl {
                font-family: "Microsoft YaHei UI", "YouYuan";
                font-size: 13px;
                font-weight: 500;
                color: #685E52;
                padding-top: 2px;
            }
            #SubHint {
                font-family: "Microsoft YaHei UI", "YouYuan";
                font-size: 12px;
                color: #7D7165;
            }
            #BigTimeLbl {
                font-family: "Arial Rounded MT Bold", "Segoe UI", "Consolas";
                font-size: 36px;
                font-weight: 700;
                color: #685E52;
                letter-spacing: 1px;
                padding: 0px 0px 2px 0px;
            }
            #BigTimeLbl[offwork="true"] {
                font-family: "YouYuan", "幼圆", "Microsoft YaHei UI";
                font-size: 34px;
                font-weight: 700;
                color: #685E52;
                background-color: transparent;
                border: none;
                padding: 2px 0px 4px 0px;
                letter-spacing: 3px;
            }
            #YellowPillBtn {
                font-family: "Microsoft YaHei UI", "YouYuan";
                font-size: 15px;
                font-weight: 600;
                color: #685E52;
                background-color: #FCE08B;
                border: none;
                border-radius: 19px;
            }
            #YellowPillBtn:hover {
                background-color: #F9D46A;
            }
            #BluePillBtn {
                font-family: "Microsoft YaHei UI", "YouYuan";
                font-size: 15px;
                font-weight: 600;
                color: #685E52;
                background-color: #B4D8F0;
                border: none;
                border-radius: 19px;
            }
            #BluePillBtn:hover {
                background-color: #9CCCF0;
            }
            #PinkBannerBtn {
                font-family: "Microsoft YaHei UI", "YouYuan";
                font-size: 15px;
                font-weight: 600;
                color: #685E52;
                background-color: #F5CCC6;
                border: none;
                border-radius: 20px;
            }
            #PinkBannerBtn:hover {
                background-color: #F0BEB7;
            }
            #TimePicker {
                font-family: "Arial Rounded MT Bold", "Consolas", "Microsoft YaHei UI";
                font-size: 13px;
                font-weight: 700;
                color: #685E52;
                background: #FFFFFF;
                border: 1.5px solid #F5CCC6;
                border-radius: 9px;
                padding: 3px 8px;
            }
            #PickerDoneBtn {
                font-family: "Microsoft YaHei UI", "YouYuan";
                font-size: 12px;
                font-weight: 600;
                color: #685E52;
                background: #F5CCC6;
                border: none;
                border-radius: 9px;
                padding: 4px 10px;
            }
            #PickerDoneBtn:hover {
                background: #F0BEB7;
            }
            """
        )

        self._tick_timer = QTimer(self)
        self._tick_timer.setInterval(500)
        self._tick_timer.timeout.connect(self._refresh_display)
        self._tick_timer.start()

        self.set_mode(str(self._settings.get("timer_mode", "elapsed")), save=False)

    @staticmethod
    def _parse_off_time(s: str) -> tuple[int, int]:
        try:
            parts = s.split(":")
            return max(0, min(23, int(parts[0]))), max(0, min(59, int(parts[1])))
        except Exception:
            return 18, 0

    def _toggle_mode(self) -> None:
        cur = self._settings.get("timer_mode", "elapsed")
        self.set_mode("countdown" if cur == "elapsed" else "elapsed", save=True)

    def _on_badge_clicked(self) -> None:
        if self._settings.get("timer_mode", "elapsed") == "countdown":
            self._toggle_picker_bar()
        else:
            self._toggle_mode()

    def _toggle_picker_bar(self) -> None:
        if self._settings.get("timer_mode", "elapsed") != "countdown":
            return
        self.picker_bar.setVisible(not self.picker_bar.isVisible())
        self.adjustSize()

    def set_mode(self, mode: str, save: bool = True) -> None:
        if mode not in ("elapsed", "countdown"):
            mode = "elapsed"
        self._settings["timer_mode"] = mode
        self.icon_w.set_mode(mode)
        self.title_lbl.setText("上班计时" if mode == "elapsed" else "下班倒计时")
        self.elapsed_bar.setVisible(mode == "elapsed")
        self.countdown_bar.setVisible(mode == "countdown")
        if mode == "elapsed":
            self.picker_bar.setVisible(False)
        self.badge_btn.setProperty("mode", mode)
        self.badge_btn.style().unpolish(self.badge_btn)
        self.badge_btn.style().polish(self.badge_btn)
        self._refresh_display()
        self.adjustSize()
        if save:
            self.settings_dirty.emit()

    def _elapsed_seconds(self) -> float:
        accum = float(self._settings.get("work_accum_sec", 0.0) or 0.0)
        start_ts = self._settings.get("work_start_ts")
        paused = bool(self._settings.get("work_paused", False))
        if start_ts and not paused:
            return accum + max(0.0, time.time() - float(start_ts))
        return accum

    def _on_primary_elapsed_btn(self) -> None:
        start_ts = self._settings.get("work_start_ts")
        paused = bool(self._settings.get("work_paused", False))
        self._settings["work_start_date"] = datetime.date.today().isoformat()
        if not start_ts and float(self._settings.get("work_accum_sec", 0.0) or 0.0) <= 0.0:
            # Fresh start
            self._settings["work_start_ts"] = time.time()
            self._settings["work_accum_sec"] = 0.0
            self._settings["work_paused"] = False
        elif not paused:
            # Pause
            self._settings["work_accum_sec"] = self._elapsed_seconds()
            self._settings["work_start_ts"] = None
            self._settings["work_paused"] = True
        else:
            # Resume
            self._settings["work_start_ts"] = time.time()
            self._settings["work_paused"] = False
        self._refresh_display()
        self.settings_dirty.emit()

    def _on_reset_work(self) -> None:
        self._settings["work_start_ts"] = None
        self._settings["work_accum_sec"] = 0.0
        self._settings["work_paused"] = False
        self._refresh_display()
        self.settings_dirty.emit()

    def _on_off_time_changed(self, qtime: QTime) -> None:
        self._settings["off_work_time"] = qtime.toString("HH:mm")
        self._refresh_display()
        self.settings_dirty.emit()

    def is_off_work_active(self) -> bool:
        return self._off_work_reached

    def _set_off_work_reached(self, reached: bool) -> None:
        if reached != self._off_work_reached:
            self._off_work_reached = reached
            self.off_work_state_changed.emit(reached)

    def _set_time_lbl_offwork_style(self, is_offwork: bool) -> None:
        val = "true" if is_offwork else "false"
        if self.time_lbl.property("offwork") != val:
            self.time_lbl.setProperty("offwork", val)
            self.time_lbl.style().unpolish(self.time_lbl)
            self.time_lbl.style().polish(self.time_lbl)

    def _refresh_display(self) -> None:
        mode = self._settings.get("timer_mode", "elapsed")
        if mode == "elapsed":
            self._set_off_work_reached(False)
            self._set_time_lbl_offwork_style(False)
            sec = int(self._elapsed_seconds())
            paused = bool(self._settings.get("work_paused", False))
            running = bool(self._settings.get("work_start_ts")) and not paused
            self.status_lbl.setText("今日已专注")
            self.time_lbl.setText(_format_hms(sec))
            # 8-hour workday visual progress bar
            self.progress_bar.set_state("elapsed", min(1.0, sec / (8.0 * 3600.0)))
            if running:
                self.badge_btn.setText("工作中")
                self.btn_clock_in.setText("暂停")
            elif paused and sec > 0:
                self.badge_btn.setText("已暂停")
                self.btn_clock_in.setText("继续")
            else:
                self.badge_btn.setText("未开始")
                self.btn_clock_in.setText("开始")
        else:
            off_str = str(self._settings.get("off_work_time", "18:00"))
            hh, mm = self._parse_off_time(off_str)
            self.badge_btn.setText(f"{hh:02d}:{mm:02d}")
            now_dt = datetime.datetime.now()
            target_dt = now_dt.replace(hour=hh, minute=mm, second=0, microsecond=0)
            diff = int((target_dt - now_dt).total_seconds())
            # Progress across an 8.5-hour workday ending at target_dt
            workday_sec = 8.5 * 3600.0
            ratio = 1.0 - max(0.0, min(1.0, diff / workday_sec))
            self.progress_bar.set_state("countdown", ratio)
            if diff > 0:
                self._set_time_lbl_offwork_style(False)
                self.status_lbl.setText("距离下班还有")
                self.time_lbl.setText(_format_hms(diff))
                self.banner_btn.setText("加油，马上解放！")
                self._set_off_work_reached(False)
            else:
                self._set_time_lbl_offwork_style(True)
                self.status_lbl.setText(f"已过 {hh:02d}:{mm:02d} 下班时间")
                self.time_lbl.setText("下班啦~")
                self.banner_btn.setText("开心下班，快去休息！")
                self._set_off_work_reached(True)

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
