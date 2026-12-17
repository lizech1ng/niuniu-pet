"""
VideoPet: Silky-smooth frameless transparent multi-state video desktop pet.
Priority hierarchy (strict):
  1. Enter desk-slam (one-shot, highest priority)
  2. Keyboard typing (strictly higher priority than mouse movement!)
  3. Mouse movement (plays mouse-wiggling video when moving mouse without typing)
  4. Idle (resting loop)

Uses a silhouette-matched Finite State Machine (FSM) so hands NEVER ghost or teleport:
  - Pose OUT (hands on keyboard sides): idle[0..96], mouse[0..96], typing[0], slam[0..21]
  - Pose IN  (hands over keyboard mid): typing[16..96], slam[30..42]
  - Real video bridge OUT <-> IN      : typing[0..16] forward / backward
"""

from __future__ import annotations

import ctypes
import json
import math
import os
import random
import sys
import time
from dataclasses import dataclass
from typing import Any

import numpy as np
from PIL import Image
from PyQt6.QtCore import QPoint, QRectF, Qt, QThread, QTimer, pyqtSignal
from PyQt6.QtGui import (
    QAction,
    QActionGroup,
    QBrush,
    QColor,
    QFont,
    QFontMetricsF,
    QIcon,
    QImage,
    QPainter,
    QPen,
    QPixmap,
)
from PyQt6.QtWidgets import (
    QApplication,
    QHBoxLayout,
    QLabel,
    QMenu,
    QSlider,
    QSystemTrayIcon,
    QVBoxLayout,
    QWidget,
    QWidgetAction,
)

from .env_check import data_dir as _env_data_dir, resource_dir as _env_resource_dir
from .todo_dialog import TodoWindow
from .work_timer import WorkTimerCard

RESOURCE_DIR = _env_resource_dir()
DATA_DIR = _env_data_dir()

BASE_DIR = RESOURCE_DIR
SKINS_DIR = os.path.join(RESOURCE_DIR, "assets", "skins")
OFFWORK_PATH = os.path.join(RESOURCE_DIR, "assets", "offwork.webp")
OFFWORK_SLEEP_PATH = os.path.join(RESOURCE_DIR, "assets", "offwork_sleep.webp")
ICON_PATH = os.path.join(RESOURCE_DIR, "assets", "app_icon.ico")
CONFIG_DIR = os.path.join(DATA_DIR, "config")
SETTINGS_PATH = os.path.join(CONFIG_DIR, "settings.json")
TODOS_PATH = os.path.join(CONFIG_DIR, "todos.json")


class POINT(ctypes.Structure):
    _fields_ = [("x", ctypes.c_long), ("y", ctypes.c_long)]


_HWND_TOPMOST = ctypes.c_void_p(-1)
_SWP_NOSIZE = 0x0001
_SWP_NOMOVE = 0x0002
_SWP_NOACTIVATE = 0x0010


_USER32 = ctypes.windll.user32
_USER32.SetWindowPos.argtypes = [
    ctypes.c_void_p,
    ctypes.c_void_p,
    ctypes.c_int,
    ctypes.c_int,
    ctypes.c_int,
    ctypes.c_int,
    ctypes.c_uint,
]
_USER32.SetWindowPos.restype = ctypes.c_bool


def _enforce_win32_topmost(widget: QWidget) -> None:
    """Force Windows Z-order to HWND_TOPMOST without stealing focus or flickering."""
    if not widget.isVisible():
        return
    try:
        hwnd = int(widget.winId())
        _USER32.SetWindowPos(
            ctypes.c_void_p(hwnd),
            _HWND_TOPMOST,
            0,
            0,
            0,
            0,
            _SWP_NOMOVE | _SWP_NOSIZE | _SWP_NOACTIVATE,
        )
    except Exception:
        pass


KEY_SPECS: dict[int, tuple[str, float]] = {
    0x1B: ("Esc", 0.17),
    0x70: ("F1", 0.22), 0x71: ("F2", 0.27), 0x72: ("F3", 0.32), 0x73: ("F4", 0.37),
    0x74: ("F5", 0.43), 0x75: ("F6", 0.48), 0x76: ("F7", 0.53), 0x77: ("F8", 0.58),
    0x78: ("F9", 0.64), 0x79: ("F10", 0.69), 0x7A: ("F11", 0.74), 0x7B: ("F12", 0.78),
    0xC0: ("`", 0.17),
    0x31: ("1", 0.21), 0x32: ("2", 0.26), 0x33: ("3", 0.31), 0x34: ("4", 0.36), 0x35: ("5", 0.41),
    0x36: ("6", 0.46), 0x37: ("7", 0.51), 0x38: ("8", 0.56), 0x39: ("9", 0.61), 0x30: ("0", 0.66),
    0xBD: ("-", 0.70), 0xBB: ("=", 0.74), 0x08: ("⌫", 0.78),
    0x09: ("Tab", 0.18),
    0x51: ("Q", 0.23), 0x57: ("W", 0.28), 0x45: ("E", 0.33), 0x52: ("R", 0.38), 0x54: ("T", 0.43),
    0x59: ("Y", 0.48), 0x55: ("U", 0.53), 0x49: ("I", 0.58), 0x4F: ("O", 0.63), 0x50: ("P", 0.68),
    0xDB: ("[", 0.72), 0xDD: ("]", 0.76), 0xDC: ("\\", 0.79),
    0x14: ("Caps", 0.18),
    0x41: ("A", 0.24), 0x53: ("S", 0.29), 0x44: ("D", 0.34), 0x46: ("F", 0.39), 0x47: ("G", 0.44),
    0x48: ("H", 0.50), 0x4A: ("J", 0.55), 0x4B: ("K", 0.60), 0x4C: ("L", 0.65),
    0xBA: (";", 0.70), 0xDE: ("'", 0.74), 0x0D: ("↵", 0.78),
    0x5A: ("Z", 0.26), 0x58: ("X", 0.31), 0x43: ("C", 0.36), 0x56: ("V", 0.41), 0x42: ("B", 0.46),
    0x4E: ("N", 0.52), 0x4D: ("M", 0.57), 0xBC: (",", 0.62), 0xBE: (".", 0.67), 0xBF: ("/", 0.72),
    0x20: ("Space", 0.47),
    0x25: ("←", 0.71), 0x26: ("↑", 0.75), 0x28: ("↓", 0.75), 0x27: ("→", 0.79),
    0x2E: ("Del", 0.79),
    0x60: ("0", 0.74), 0x61: ("1", 0.72), 0x62: ("2", 0.75), 0x63: ("3", 0.78),
    0x64: ("4", 0.72), 0x65: ("5", 0.75), 0x66: ("6", 0.78),
    0x67: ("7", 0.72), 0x68: ("8", 0.75), 0x69: ("9", 0.78),
}

VK_LBUTTON = 0x01
VK_RBUTTON = 0x02
VK_MBUTTON = 0x04
VK_RETURN = 0x0D
VK_SHIFT = 0x10
VK_CONTROL = 0x11
VK_MENU = 0x12

KEYCAP_THEMES: list[tuple[tuple[int, int, int], tuple[int, int, int], tuple[int, int, int], tuple[int, int, int]]] = [
    ((255, 245, 248), (242, 186, 206), (236, 152, 184), (168, 48, 96)),
    ((240, 248, 255), (176, 212, 246), (138, 190, 240), (36, 98, 168)),
    ((255, 252, 242), (240, 216, 168), (228, 192, 128), (138, 92, 32)),
]


@dataclass
class KeyBubble:
    label: str
    x: float
    y: float
    vx: float
    vy: float
    rot: float
    life: float
    max_life: float
    theme_idx: int


class GlobalInputDetector:
    """
    Rock-solid Windows global keyboard & mouse detector.
    Uses GetAsyncKeyState with proper c_short return type, checking BOTH:
      - 0x8000 (key currently held down)
      - 0x0001 (key was pressed at least once since previous poll — never misses fast taps!)
    Immune to Windows LowLevelHooksTimeout silent unhooking during heavy CPU/GIL work.
    """

    def __init__(self) -> None:
        self._user32 = ctypes.windll.user32
        self._user32.GetAsyncKeyState.argtypes = [ctypes.c_int]
        self._user32.GetAsyncKeyState.restype = ctypes.c_short

        self._watched_vks = list(KEY_SPECS.keys())
        self._prev_down: set[int] = set()
        # Drain initial 0x0001 latch bits so keys pressed before launch don't fire on frame 1
        for vk in self._watched_vks:
            self._user32.GetAsyncKeyState(vk)

        pt = POINT()
        self._user32.GetCursorPos(ctypes.byref(pt))
        self._prev_cursor = (pt.x, pt.y)
        self._mouse_accum = 0.0
        # Drain initial mouse button latch bits
        for mvk in (VK_LBUTTON, VK_RBUTTON, VK_MBUTTON):
            self._user32.GetAsyncKeyState(mvk)

    def stop(self) -> None:
        pass

    def _is_down(self, vk: int) -> bool:
        return bool(self._user32.GetAsyncKeyState(vk) & 0x8000)

    def poll(self) -> tuple[list[tuple[str, float]], bool, bool, bool, bool]:
        """Returns (keycap_events, any_non_enter_typing, enter_pressed, mouse_active, ok)."""
        now_down: set[int] = set()
        fresh_vks: list[int] = []

        for vk in self._watched_vks:
            state = int(self._user32.GetAsyncKeyState(vk))
            is_down = bool(state & 0x8000)
            was_tapped = bool(state & 0x0001)
            if is_down:
                now_down.add(vk)
            # Trigger fresh press if newly transitioned down OR latched tap since last poll
            if (is_down and vk not in self._prev_down) or (was_tapped and vk not in self._prev_down):
                fresh_vks.append(vk)

        self._prev_down = now_down

        ctrl = self._is_down(VK_CONTROL)
        alt = self._is_down(VK_MENU)
        shift = self._is_down(VK_SHIFT)

        enter_pressed = VK_RETURN in fresh_vks
        non_enter_pressed = any(vk != VK_RETURN for vk in fresh_vks)
        non_enter_held = any(vk != VK_RETURN for vk in now_down)
        any_non_enter_typing = non_enter_pressed or non_enter_held

        pressed_events: list[tuple[str, float]] = []
        for vk in fresh_vks:
            base_label, norm_x = KEY_SPECS[vk]
            prefix = ""
            if ctrl and alt:
                prefix = "Ctrl+Alt+"
            elif ctrl:
                prefix = "Ctrl+"
            elif alt:
                prefix = "Alt+"
            elif shift and len(base_label) == 1 and base_label.isalpha():
                prefix = "⇧"
            pressed_events.append((f"{prefix}{base_label}", norm_x))

        # Responsive mouse movement detector: catches both fast flicks (>=2px/tick)
        # AND slow gentle drags/trackpad glides via a short-term accumulator (>=3px total).
        pt = POINT()
        self._user32.GetCursorPos(ctypes.byref(pt))
        dx = pt.x - self._prev_cursor[0]
        dy = pt.y - self._prev_cursor[1]
        self._prev_cursor = (pt.x, pt.y)
        step_dist = math.hypot(dx, dy)
        if step_dist > 0.0:
            self._mouse_accum += step_dist
        else:
            self._mouse_accum *= 0.72
            if self._mouse_accum < 0.25:
                self._mouse_accum = 0.0

        mouse_moved = (step_dist >= 2.0) or (self._mouse_accum >= 3.0)
        if mouse_moved:
            self._mouse_accum = 0.0

        mouse_clicked = any(
            bool(int(self._user32.GetAsyncKeyState(mvk)) & 0x8001)
            for mvk in (VK_LBUTTON, VK_RBUTTON, VK_MBUTTON)
        )
        mouse_active = mouse_moved or mouse_clicked

        return pressed_events, any_non_enter_typing, enter_pressed, mouse_active, True


def load_settings() -> dict[str, Any]:
    data: dict[str, Any] = {
        "skin": "niuniu",
        "size": 300,
        "always_on_top": True,
        "show_key_popups": True,
        "pos": None,
    }
    if os.path.exists(SETTINGS_PATH):
        try:
            with open(SETTINGS_PATH, "r", encoding="utf-8") as f:
                saved = json.load(f)
            if isinstance(saved, dict):
                data.update(saved)
        except Exception:
            pass
    return data


def save_settings(settings: dict[str, Any]) -> None:
    os.makedirs(CONFIG_DIR, exist_ok=True)
    try:
        with open(SETTINGS_PATH, "w", encoding="utf-8") as f:
            json.dump(settings, f, ensure_ascii=False, indent=2)
    except Exception:
        pass


def _rgba_to_premult(rgba: np.ndarray) -> np.ndarray:
    """Fast integer premultiplication (avoids slow float32 allocations on startup)."""
    out = rgba.copy()
    a16 = rgba[:, :, 3:4].astype(np.uint16)
    out[:, :, :3] = ((rgba[:, :, :3].astype(np.uint16) * a16 + 127) // 255).astype(np.uint8)
    return out


_FADE_SCALE = 256  # weights sum to 256, so uint16 math peaks at 255*256 = 65280 (no overflow)


def blend_rgba(prev: np.ndarray, cur: np.ndarray, t: float) -> np.ndarray:
    """Linear cross-fade between two premultiplied RGBA frames.

    Pure NumPy integer math equivalent to ``cv2.addWeighted(prev, 1-t, cur, t, 0)``
    with half-up rounding. Kept dependency-free so OpenCV is not needed at runtime
    (OpenCV alone is ~110 MB and by far the most fragile wheel to install).
    """
    w_cur = int(round(max(0.0, min(1.0, t)) * _FADE_SCALE))
    w_prev = _FADE_SCALE - w_cur
    if w_prev == _FADE_SCALE:
        return prev
    if w_cur == _FADE_SCALE:
        return cur
    blended = prev.astype(np.uint16) * w_prev + cur.astype(np.uint16) * w_cur
    blended += _FADE_SCALE // 2
    blended >>= 8
    return blended.astype(np.uint8)


def _arrays_to_pixmaps(arrays: list[np.ndarray]) -> list[QPixmap]:
    pms: list[QPixmap] = []
    for arr in arrays:
        h, w = arr.shape[:2]
        qimg = QImage(arr.data, w, h, w * 4, QImage.Format.Format_RGBA8888_Premultiplied)
        pms.append(QPixmap.fromImage(qimg))
    return pms


def load_single_poster(path: str) -> tuple[list[QPixmap], list[np.ndarray]]:
    im = Image.open(path).convert("RGBA")
    arr = _rgba_to_premult(np.array(im, dtype=np.uint8))
    return _arrays_to_pixmaps([arr]), [arr]


def decode_webp_clip(path: str) -> list[np.ndarray]:
    arrays: list[np.ndarray] = []
    with Image.open(path) as im:
        n = getattr(im, "n_frames", 1)
        for i in range(n):
            im.seek(i)
            rgba = np.array(im.convert("RGBA"), dtype=np.uint8)
            arrays.append(_rgba_to_premult(rgba))
    return arrays


def discover_skins() -> list[dict[str, Any]]:
    skins: list[dict[str, Any]] = []
    if not os.path.isdir(SKINS_DIR):
        return skins
    preferred = ["niuniu", "niuniu_berry", "niuniu_frog", "niuniu_magic", "piggy", "bear", "christmas", "christmas_sweater", "suit", "goga_king"]
    folders = sorted(os.listdir(SKINS_DIR))
    ordered = [f for f in preferred if f in folders] + [f for f in folders if f not in preferred]
    for folder in ordered:
        sdir = os.path.join(SKINS_DIR, folder)
        meta_path = os.path.join(sdir, "meta.json")
        if os.path.isfile(meta_path):
            try:
                with open(meta_path, "r", encoding="utf-8") as f:
                    meta = json.load(f)
                skins.append({"id": meta.get("id", folder), "name": meta.get("name", folder), "dir": sdir, "meta": meta})
            except Exception:
                pass
    return skins


def skin_asset(skin_dir: str, fallback: str) -> str:
    local = os.path.join(skin_dir, os.path.basename(fallback))
    return local if os.path.isfile(local) else fallback


class ClipLoaderThread(QThread):
    """Decodes animated RGBA WebP clips in the background so the pet window opens & switches skins instantaneously."""

    clip_ready = pyqtSignal(int, str, object)

    def __init__(self, skin_dir: str, token: int, load_offwork: bool = False, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._skin_dir = skin_dir
        self._token = token
        self._load_offwork = load_offwork

    def run(self) -> None:
        for tag in ("idle", "typing", "mouse", "slam"):
            if self.isInterruptionRequested():
                return
            p = os.path.join(self._skin_dir, f"{tag}.webp")
            if os.path.isfile(p):
                arrays = decode_webp_clip(p)
                if self.isInterruptionRequested():
                    return
                self.clip_ready.emit(self._token, tag, arrays)
        offwork = skin_asset(self._skin_dir, OFFWORK_PATH)
        if self._load_offwork and os.path.isfile(offwork):
            if self.isInterruptionRequested():
                return
            arrays = decode_webp_clip(offwork)
            if self.isInterruptionRequested():
                return
            self.clip_ready.emit(self._token, "offwork", arrays)


class VideoPetWidget(QWidget):
    # FSM states:
    #   "idle"            : Pose OUT (idle[0..96] ping-pong)
    #   "mouse"           : Pose OUT (mouse[0..96] ping-pong, lower priority than typing/slam!)
    #   "enter_typing"    : Real bridge OUT->IN (typing[0..16] forward)
    #   "typing"          : Pose IN  (typing[16..96] ping-pong)
    #   "retract_to_out"  : Real bridge IN->OUT (typing[16..0] backward) -> mouse (if active) else idle
    #   "retract_to_slam" : Rapid real pull-back IN->OUT (typing[14..0] fast) -> slam[14..]
    #   "slam"            : One-shot slam[start..42] (ends in Pose IN) -> typing or retract_to_out

    def __init__(self) -> None:
        super().__init__()
        self.settings = load_settings()

        self.skins_info = discover_skins()
        if not self.skins_info:
            raise RuntimeError(f"No skins found in {SKINS_DIR}")

        cur_skin = str(self.settings.get("skin", "niuniu"))
        if not any(s["id"] == cur_skin for s in self.skins_info):
            cur_skin = self.skins_info[0]["id"]
            self.settings["skin"] = cur_skin

        self._skin_id = cur_skin
        self._skin_token = 0
        self._loader: ClipLoaderThread | None = None

        self.fps = 22.38
        self.idle_fps = 22.38
        self.slam_fps = 30.0
        self.mouse_fps = 22.38
        self.slam_start_idle = 2.0
        self.slam_start_retract = 14.0
        self.slam_impact_frame = 29.0
        self.slam_end_pose = "in"

        self.idle_frames: list[QPixmap] = []
        self.idle_arrs: list[np.ndarray] = []
        self.typing_frames: list[QPixmap] = []
        self.typing_arrs: list[np.ndarray] = []
        self.slam_frames: list[QPixmap] = []
        self.slam_arrs: list[np.ndarray] = []
        self.mouse_frames: list[QPixmap] = []
        self.mouse_arrs: list[np.ndarray] = []
        self.offwork_frames: list[QPixmap] = []
        self.offwork_arrs: list[np.ndarray] = []
        self.offwork_sleep_frames: list[QPixmap] = []
        self.offwork_sleep_arrs: list[np.ndarray] = []
        self._offwork_path = ""
        self.offwork_fps = 30.0
        self._offwork_idx = 0.0
        self._offwork_mode = False
        self._offwork_video_done = False

        self.input_detector = GlobalInputDetector()

        # Clean single-clip FSM state
        self._state = "idle"
        self._idle_idx = 0.0
        self._idle_dir = 1.0
        self._typing_idx = 0.0
        self._typing_dir = 1.0
        self._mouse_idx = 0.0
        self._mouse_dir = 1.0
        self._slam_idx = 0.0

        self._last_key_time = -10.0
        self._last_mouse_time = -10.0
        self._typing_debounce_sec = 0.65
        self._mouse_debounce_sec = 0.52
        self.mouse_loop_start = 12.0
        self._slam_impact_fired = False
        self._shake_timer = 0.0

        # Short matched-silhouette seam blend (exact premultiplied RGBA, alpha=255)
        self._prev_arr: np.ndarray | None = None
        self._seam_t = 1.0
        self._seam_dur = 0.08

        self._bubbles: list[KeyBubble] = []
        self._theme_cycle = 0

        self._last_tick = time.perf_counter()
        self._drag_pos: QPoint | None = None
        self._press_pos: QPoint | None = None
        self._drag_moved = False
        self._dbl_clicked = False

        # Single-click vs Double-click disambiguation timer (230ms)
        self._click_timer = QTimer(self)
        self._click_timer.setSingleShot(True)
        self._click_timer.setInterval(230)
        self._click_timer.timeout.connect(self.toggle_work_timer)

        # Floating Work Timer card (single-click) & To-Do List window (double-click)
        self.timer_card = WorkTimerCard(self.settings)
        self.timer_card.settings_dirty.connect(lambda: save_settings(self.settings))
        self.timer_card.off_work_state_changed.connect(self._on_off_work_state_changed)
        self._offwork_mode = self.timer_card.is_off_work_active()
        self.todo_win = TodoWindow(TODOS_PATH)
        self.todo_win.todos_changed.connect(lambda _n: self.tray.setContextMenu(self._build_menu()) if hasattr(self, "tray") else None)

        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self._apply_window_flags(initial=True)
        size = int(self.settings.get("size", 300))
        self.setFixedSize(size, size)
        self.setWindowTitle("妞妞桌宠")
        if os.path.exists(ICON_PATH):
            self.setWindowIcon(QIcon(ICON_PATH))

        self._restore_position()
        self._setup_tray()

        self._timer = QTimer(self)
        self._timer.setInterval(16)
        self._timer.timeout.connect(self._tick)
        self._timer.start()

        # Keep pet & open companion cards firmly on the absolute topmost Z-order (never steals focus)
        self._menu_open = False
        self._topmost_timer = QTimer(self)
        self._topmost_timer.setInterval(800)
        self._topmost_timer.timeout.connect(self._keep_topmost)
        self._topmost_timer.start()

        self.set_skin(self._skin_id, save=False)

    def _keep_topmost(self) -> None:
        if self._menu_open or not self.settings.get("always_on_top", True):
            return
        _enforce_win32_topmost(self)
        if self.timer_card.isVisible():
            _enforce_win32_topmost(self.timer_card)
        if self.todo_win.isVisible():
            _enforce_win32_topmost(self.todo_win)

    def showEvent(self, event) -> None:
        super().showEvent(event)
        if self.settings.get("always_on_top", True):
            _enforce_win32_topmost(self)

    def set_skin(self, skin_id: str, save: bool = True) -> None:
        info = next((s for s in self.skins_info if s["id"] == skin_id), self.skins_info[0])
        self._skin_id = info["id"]
        meta = info["meta"]
        offwork = skin_asset(info["dir"], OFFWORK_PATH)
        if offwork != self._offwork_path:
            self._offwork_path = offwork
            self.offwork_frames, self.offwork_arrs = [], []
        sleep = skin_asset(info["dir"], OFFWORK_SLEEP_PATH)
        self.offwork_sleep_frames, self.offwork_sleep_arrs = load_single_poster(sleep) if os.path.isfile(sleep) else ([], [])
        self.offwork_fps = float(meta.get("offwork_fps", 30.0))
        self.fps = float(meta.get("fps", 22.38))
        self.idle_fps = float(meta.get("idle_fps", self.fps))
        self.mouse_fps = float(meta.get("mouse_fps", 22.38))
        self.mouse_loop_start = float(meta.get("mouse_loop_start", 12.0))
        self.slam_fps = float(meta.get("slam_fps", 30.0))
        self.slam_start_idle = float(meta.get("slam_start_idle", 2.0))
        self.slam_start_retract = float(meta.get("slam_start_retract", 14.0))
        self.slam_impact_frame = float(meta.get("slam_impact_frame", 29.0))
        self.slam_end_pose = str(meta.get("slam_end_pose", "in"))

        # Stop previous loader cleanly if still running
        if self._loader is not None and self._loader.isRunning():
            self._loader.requestInterruption()
            self._loader.wait(300)

        self._skin_token += 1
        token = self._skin_token

        # Show new skin poster frame instantaneously (~3ms)
        poster_path = os.path.join(info["dir"], "poster.webp")
        self.idle_frames, self.idle_arrs = load_single_poster(poster_path)
        self.typing_frames, self.typing_arrs = [], []
        self.mouse_frames, self.mouse_arrs = [], []
        self.slam_frames, self.slam_arrs = [], []
        self._state = "idle"
        self._idle_idx = 0.0
        self._idle_dir = 1.0
        self._typing_idx = 0.0
        self._mouse_idx = 0.0
        self._slam_idx = 0.0
        self._prev_arr = None
        self._seam_t = 1.0

        self._loader = ClipLoaderThread(info["dir"], token, load_offwork=not bool(self.offwork_frames), parent=self)
        self._loader.clip_ready.connect(self._on_clip_ready)
        self._loader.start()

        if save:
            self.settings["skin"] = self._skin_id
            save_settings(self.settings)
        if hasattr(self, "tray"):
            self.tray.setContextMenu(self._build_menu())
        self.update()

    def _on_clip_ready(self, token: int, tag: str, arrays: list[np.ndarray]) -> None:
        if token != self._skin_token:
            return
        pms = _arrays_to_pixmaps(arrays)
        if tag == "idle":
            self.idle_frames, self.idle_arrs = pms, arrays
        elif tag == "typing":
            self.typing_frames, self.typing_arrs = pms, arrays
        elif tag == "mouse":
            self.mouse_frames, self.mouse_arrs = pms, arrays
        elif tag == "slam":
            self.slam_frames, self.slam_arrs = pms, arrays
        elif tag == "offwork":
            self.offwork_frames, self.offwork_arrs = pms, arrays
            if self._offwork_mode and not self._offwork_video_done and self._state != "offwork":
                self._enter_offwork_state()

    def _enter_offwork_state(self) -> None:
        if not self.offwork_frames:
            return
        self._snapshot_seam(0.12)
        self._state = "offwork"
        self._offwork_idx = 0.0

    def _on_off_work_state_changed(self, active: bool) -> None:
        self._offwork_mode = active
        if active:
            self._offwork_video_done = False
            if self.offwork_frames:
                self._enter_offwork_state()
            elif self.offwork_sleep_frames:
                self._snapshot_seam(0.14)
                self._state = "offwork_sleep"
        else:
            self._offwork_video_done = False
            if self._state in ("offwork", "offwork_sleep"):
                self._snapshot_seam(0.12)
                self._state = "idle"
                self._idle_idx = 0.0
                self._idle_dir = 1.0
        if hasattr(self, "tray"):
            self.tray.setContextMenu(self._build_menu())

    def _current_clip_and_index(self) -> tuple[list[QPixmap], list[np.ndarray], int]:
        if self._state == "offwork_sleep" and self.offwork_sleep_frames:
            return self.offwork_sleep_frames, self.offwork_sleep_arrs, 0
        if self._state == "offwork" and self.offwork_frames:
            idx = max(0, min(len(self.offwork_frames) - 1, int(round(self._offwork_idx))))
            return self.offwork_frames, self.offwork_arrs, idx
        if self._state == "idle":
            idx = max(0, min(len(self.idle_frames) - 1, int(round(self._idle_idx))))
            return self.idle_frames, self.idle_arrs, idx
        if self._state == "mouse" and self.mouse_frames:
            idx = max(0, min(len(self.mouse_frames) - 1, int(round(self._mouse_idx))))
            return self.mouse_frames, self.mouse_arrs, idx
        if self._state == "slam" and self.slam_frames:
            idx = max(0, min(len(self.slam_frames) - 1, int(round(self._slam_idx))))
            return self.slam_frames, self.slam_arrs, idx
        idx = max(0, min(len(self.typing_frames) - 1, int(round(self._typing_idx))))
        return self.typing_frames, self.typing_arrs, idx

    def _snapshot_seam(self, duration: float = 0.08) -> None:
        _, arrs, idx = self._current_clip_and_index()
        self._prev_arr = arrs[idx]
        self._seam_t = 0.0
        self._seam_dur = max(0.03, duration)

    def _apply_window_flags(self, initial: bool = False) -> None:
        was_visible = self.isVisible()
        flags = Qt.WindowType.FramelessWindowHint | Qt.WindowType.Tool
        if self.settings.get("always_on_top", True):
            flags |= Qt.WindowType.WindowStaysOnTopHint
        self.setWindowFlags(flags)
        if not initial and was_visible:
            self.show()

    def _restore_position(self) -> None:
        pos = self.settings.get("pos")
        screen = QApplication.primaryScreen()
        geo = screen.availableGeometry() if screen else None
        if isinstance(pos, list) and len(pos) == 2 and geo is not None:
            x = max(geo.left() - self.width() // 2, min(int(pos[0]), geo.right() - self.width() // 2))
            y = max(geo.top(), min(int(pos[1]), geo.bottom() - self.height() // 2))
            self.move(x, y)
        elif geo is not None:
            self.move(geo.right() - self.width() - 24, geo.bottom() - self.height() - 6)

    def _reset_position(self) -> None:
        screen = QApplication.primaryScreen()
        if screen:
            geo = screen.availableGeometry()
            self.move(geo.right() - self.width() - 24, geo.bottom() - self.height() - 6)
            self.settings["pos"] = [self.x(), self.y()]
            save_settings(self.settings)

    def _setup_tray(self) -> None:
        self.tray = QSystemTrayIcon(self)
        if os.path.exists(ICON_PATH):
            self.tray.setIcon(QIcon(ICON_PATH))
        self.tray.setToolTip("妞妞桌宠 · 右键调节大小或退出")
        self.tray.activated.connect(self._on_tray_activated)
        self.tray.setContextMenu(self._build_menu())
        self.tray.show()

    def _on_tray_activated(self, reason: QSystemTrayIcon.ActivationReason) -> None:
        if reason in (QSystemTrayIcon.ActivationReason.Trigger, QSystemTrayIcon.ActivationReason.DoubleClick):
            self.show()
            self.raise_()

    def _build_menu(self) -> QMenu:
        menu = QMenu(self)
        menu.setStyleSheet(
            """
            QMenu {
                background-color: #fffdfd;
                border: 1px solid #f0dfe4;
                border-radius: 12px;
                padding: 8px 6px;
                font-family: "Microsoft YaHei UI";
                font-size: 12px;
                color: #2f2a2c;
            }
            QMenu::item {
                padding: 6px 18px;
                border-radius: 7px;
                margin: 1px 4px;
            }
            QMenu::item:selected {
                background-color: #fde8ef;
                color: #be185d;
            }
            QMenu::separator {
                height: 1px;
                background: #f5e6eb;
                margin: 6px 10px;
            }
            """
        )

        slider_box = QWidget(menu)
        slider_box.setStyleSheet("background: transparent;")
        vb = QVBoxLayout(slider_box)
        vb.setContentsMargins(12, 6, 12, 8)
        vb.setSpacing(6)

        top_row = QHBoxLayout()
        lbl = QLabel("🔍 调节大小")
        lbl.setStyleSheet('font-family: "Microsoft YaHei UI"; font-size: 12px; font-weight: 600; color: #374151;')
        val_lbl = QLabel(f"{self.width()} px")
        val_lbl.setStyleSheet('font-family: "Microsoft YaHei UI"; font-size: 12px; font-weight: 700; color: #db2777;')
        top_row.addWidget(lbl)
        top_row.addStretch()
        top_row.addWidget(val_lbl)
        vb.addLayout(top_row)

        slider = QSlider(Qt.Orientation.Horizontal)
        slider.setFixedWidth(185)
        slider.setRange(140, 520)
        slider.setValue(self.width())
        slider.setStyleSheet(
            """
            QSlider::groove:horizontal {
                height: 6px;
                background: #f3dfe6;
                border-radius: 3px;
            }
            QSlider::sub-page:horizontal {
                background: #f472b6;
                border-radius: 3px;
            }
            QSlider::handle:horizontal {
                width: 15px;
                height: 15px;
                margin: -5px 0;
                border-radius: 7px;
                background: #ec4899;
                border: 2px solid #ffffff;
            }
            """
        )

        def on_slide(v: int) -> None:
            val_lbl.setText(f"{v} px")
            self.set_pet_size(v)

        slider.valueChanged.connect(on_slide)
        vb.addWidget(slider)

        slider_action = QWidgetAction(menu)
        slider_action.setDefaultWidget(slider_box)
        menu.addAction(slider_action)

        menu.addSeparator()

        act_timer = menu.addAction("⏰ 上下班计时  (单击桌宠)")
        act_timer.triggered.connect(self.toggle_work_timer)

        act_offwork = QAction("🎉 下班庆祝视频", menu, checkable=True)
        act_offwork.setChecked(self._offwork_mode)
        act_offwork.toggled.connect(self._on_off_work_state_changed)
        menu.addAction(act_offwork)

        pending = self.todo_win.pending_count()
        todo_lbl = f"📝 待办清单  [{pending}]  (双击桌宠)" if pending > 0 else "📝 待办清单  (双击桌宠)"
        act_todo = menu.addAction(todo_lbl)
        act_todo.triggered.connect(self.toggle_todo_list)

        skin_menu = menu.addMenu("👕 切换皮肤")
        skin_group = QActionGroup(skin_menu)
        skin_group.setExclusive(True)
        for sk in self.skins_info:
            act_sk = QAction(sk["name"], skin_menu, checkable=True)
            act_sk.setChecked(sk["id"] == self._skin_id)
            act_sk.triggered.connect(lambda _=False, sid=sk["id"]: self.set_skin(sid))
            skin_group.addAction(act_sk)
            skin_menu.addAction(act_sk)

        menu.addSeparator()

        act_pop = QAction("✨ 按键冒泡动效", menu, checkable=True)
        act_pop.setChecked(bool(self.settings.get("show_key_popups", True)))
        act_pop.toggled.connect(self._set_key_popups)
        menu.addAction(act_pop)

        act_top = QAction("📌 窗口始终置顶", menu, checkable=True)
        act_top.setChecked(bool(self.settings.get("always_on_top", True)))
        act_top.toggled.connect(self._set_always_on_top)
        menu.addAction(act_top)

        act_reset = menu.addAction("📍 重置到右下角")
        act_reset.triggered.connect(self._reset_position)

        menu.addSeparator()

        act_quit = menu.addAction("❌ 退出")
        act_quit.triggered.connect(self.quit_app)
        return menu

    def _position_timer_card(self) -> None:
        self.timer_card.adjustSize()
        cw, ch = self.timer_card.width(), self.timer_card.height()
        x = self.x() + (self.width() - cw) // 2
        y = self.y() - ch + 8
        screen = QApplication.primaryScreen()
        if screen:
            geo = screen.availableGeometry()
            x = max(geo.left() + 6, min(x, geo.right() - cw - 6))
            if y < geo.top() + 6:
                y = self.y() + self.height() - 6
        self.timer_card.move(x, y)

    def toggle_work_timer(self) -> None:
        if self.timer_card.isVisible():
            self.timer_card.hide()
        else:
            self.timer_card._refresh_display()
            self._position_timer_card()
            self.timer_card.show()
            self.timer_card.raise_()
            if self.settings.get("always_on_top", True):
                _enforce_win32_topmost(self.timer_card)

    def toggle_todo_list(self) -> None:
        if self.todo_win.isVisible():
            self.todo_win.hide()
        else:
            x = self.x() - self.todo_win.width() - 8
            y = max(40, self.y() + self.height() - self.todo_win.height())
            if x < 16:
                x = self.x() + self.width() + 8
            self.todo_win.move(x, y)
            self.todo_win.show()
            self.todo_win.raise_()
            self.todo_win.activateWindow()
            if self.todo_win.add_bar.isVisible():
                self.todo_win.input_box.setFocus()
            if self.settings.get("always_on_top", True):
                _enforce_win32_topmost(self.todo_win)

    def set_pet_size(self, px: int) -> None:
        px = max(140, min(520, int(px)))
        old_w, old_h = self.width(), self.height()
        cx = self.x() + old_w // 2
        bottom = self.y() + old_h
        self.setFixedSize(px, px)
        self.move(cx - px // 2, bottom - px)
        if self.timer_card.isVisible():
            self._position_timer_card()
        self.settings["size"] = px
        self.settings["pos"] = [self.x(), self.y()]
        save_settings(self.settings)
        self.update()

    def _set_always_on_top(self, checked: bool) -> None:
        self.settings["always_on_top"] = bool(checked)
        self._apply_window_flags()
        save_settings(self.settings)

    def _set_key_popups(self, checked: bool) -> None:
        self.settings["show_key_popups"] = bool(checked)
        if not checked:
            self._bubbles.clear()
        save_settings(self.settings)

    def _spawn_key_bubble(self, label: str, norm_x: float) -> None:
        x = max(0.14, min(0.84, norm_x + random.uniform(-0.025, 0.025)))
        y = random.uniform(0.77, 0.82)
        self._bubbles.append(
            KeyBubble(
                label=label,
                x=x,
                y=y,
                vx=random.uniform(-0.06, 0.06),
                vy=random.uniform(-0.48, -0.36),
                rot=random.uniform(-7.0, 7.0),
                life=0.0,
                max_life=0.82,
                theme_idx=self._theme_cycle % len(KEYCAP_THEMES),
            )
        )
        self._theme_cycle += 1
        if len(self._bubbles) > 14:
            self._bubbles = self._bubbles[-14:]

    def _stop_loader(self, timeout_ms: int = 3000) -> None:
        """Stop the background clip decoder without leaving a running QThread behind.

        ``QThread.quit()`` only leaves the thread's event loop, and this loader has
        none — it must be interrupted, otherwise Qt destroys a running QThread and
        the process aborts on exit (0xC0000409 / "Destroyed while thread is still
        running").
        """
        loader = self._loader
        if loader is None or not loader.isRunning():
            return
        loader.requestInterruption()
        if not loader.wait(timeout_ms):
            loader.terminate()
            loader.wait(1000)

    def quit_app(self) -> None:
        self._stop_loader()
        self.input_detector.stop()
        self.timer_card.hide()
        self.todo_win.hide()
        self.settings["pos"] = [self.x(), self.y()]
        save_settings(self.settings)
        self.tray.hide()
        QApplication.quit()

    def _tick(self) -> None:
        now = time.perf_counter()
        dt = min(0.05, max(0.001, now - self._last_tick))
        self._last_tick = now

        pressed_events, any_non_enter_typing, enter_pressed, mouse_active, _ = self.input_detector.poll()

        if any_non_enter_typing:
            self._last_key_time = now
        if mouse_active:
            self._last_mouse_time = now

        if pressed_events and self.settings.get("show_key_popups", True):
            for label, norm_x in pressed_events[:3]:
                self._spawn_key_bubble(label, norm_x)

        # Off-work mode: play celebration video ONCE, then hold sleeping image for the rest of off-work time
        if self._offwork_mode and (self.offwork_frames or self.offwork_sleep_frames):
            if not self._offwork_video_done and self.offwork_frames:
                if self._state != "offwork":
                    self._enter_offwork_state()
                n_off = len(self.offwork_frames)
                self._offwork_idx += self.offwork_fps * dt
                if self._offwork_idx >= n_off - 1:
                    self._offwork_idx = float(n_off - 1)
                    self._offwork_video_done = True
                    if self.offwork_sleep_frames:
                        self._snapshot_seam(0.22)
                        self._state = "offwork_sleep"
            elif self.offwork_sleep_frames and self._state != "offwork_sleep":
                self._snapshot_seam(0.20)
                self._state = "offwork_sleep"

            if self._seam_t < 1.0:
                self._seam_t = min(1.0, self._seam_t + dt / self._seam_dur)
                if self._seam_t >= 1.0:
                    self._prev_arr = None
            self.update()
            return

        # Priority: Enter > active typing > mouse movement > idle.
        # If the user just moved the mouse and hasn't pressed a key for >= 0.25s,
        # let mouse take over smoothly instead of waiting for the full typing tail!
        key_age = now - self._last_key_time
        mouse_age = now - self._last_mouse_time
        mouse_fresh = bool(self.mouse_frames) and (mouse_age <= self._mouse_debounce_sec)
        typing_wanted = bool(self.typing_frames) and (key_age <= self._typing_debounce_sec)
        if typing_wanted and mouse_fresh and (key_age > 0.25) and (mouse_age <= 0.12):
            typing_wanted = False
        mouse_wanted = mouse_fresh and (not typing_wanted)

        # Priority 1: Enter desk-slam
        if enter_pressed and self.slam_frames:
            if self._state in ("idle", "mouse"):
                self._snapshot_seam(0.09)
                self._state = "slam"
                self._slam_idx = self.slam_start_idle
                self._slam_impact_fired = False
            elif self._state in ("typing", "enter_typing", "retract_to_out"):
                if self._state == "typing":
                    self._snapshot_seam(0.05)
                    self._typing_idx = 14.0
                self._state = "retract_to_slam"
            elif self._state == "slam" and self._slam_idx >= self.slam_impact_frame + 2.0:
                self._snapshot_seam(0.06)
                if self.slam_end_pose == "out":
                    self._slam_idx = self.slam_start_retract
                    self._slam_impact_fired = False
                else:
                    self._typing_idx = 14.0
                    self._state = "retract_to_slam"

        # Advance active FSM state
        n_idle = len(self.idle_frames)
        n_typ = len(self.typing_frames)
        n_mouse = len(self.mouse_frames)
        n_slam = len(self.slam_frames)
        bridge_end = 16.0

        if self._state == "idle":
            if typing_wanted:
                self._snapshot_seam(0.07)
                self._state = "enter_typing"
                self._typing_idx = 0.0
                self._typing_dir = 1.0
            elif mouse_wanted:
                self._snapshot_seam(0.09)
                self._state = "mouse"
                self._mouse_idx = 0.0
                self._mouse_dir = 1.0
            else:
                if n_idle > 1:
                    self._idle_idx += self._idle_dir * self.idle_fps * dt
                    if self._idle_idx >= n_idle - 1:
                        self._idle_idx = float(n_idle - 1)
                        self._idle_dir = -1.0
                    elif self._idle_idx <= 0.0:
                        self._idle_idx = 0.0
                        self._idle_dir = 1.0

        elif self._state == "mouse":
            # Keyboard strictly preempts mouse immediately!
            if typing_wanted:
                self._snapshot_seam(0.07)
                self._state = "enter_typing"
                self._typing_idx = 0.0
                self._typing_dir = 1.0
            elif not mouse_wanted:
                # Smoothly retract hand back to idle pose instead of snapping abruptly
                if self._mouse_idx > 1.0 and self._mouse_idx <= min(float(n_mouse - 1), self.mouse_loop_start + 6.0):
                    self._mouse_idx = max(0.0, self._mouse_idx - self.mouse_fps * 2.2 * dt)
                else:
                    self._snapshot_seam(0.10)
                    self._idle_idx = 0.0
                    self._idle_dir = 1.0
                    self._state = "idle"
                if self._mouse_idx <= 0.5:
                    self._snapshot_seam(0.08)
                    self._idle_idx = 0.0
                    self._idle_dir = 1.0
                    self._state = "idle"
            else:
                loop_lo = min(float(max(0, n_mouse - 8)), self.mouse_loop_start)
                # Fast-forward initial reach to mouse (2.4x) so hand snaps onto mouse immediately!
                speed_mul = 2.40 if (self._mouse_dir > 0 and self._mouse_idx < loop_lo) else 1.0
                self._mouse_idx += self._mouse_dir * self.mouse_fps * speed_mul * dt
                if self._mouse_idx >= n_mouse - 1:
                    self._mouse_idx = float(n_mouse - 1)
                    self._mouse_dir = -1.0
                elif self._mouse_dir < 0 and self._mouse_idx <= loop_lo:
                    self._mouse_idx = loop_lo
                    self._mouse_dir = 1.0

        elif self._state == "enter_typing":
            self._typing_idx += self.fps * 2.40 * dt
            if self._typing_idx >= bridge_end:
                self._typing_idx = bridge_end
                self._typing_dir = 1.0
                self._state = "typing"

        elif self._state == "typing":
            # Even if mouse moves while typing, typing_wanted keeps us strictly in typing!
            if not typing_wanted:
                self._snapshot_seam(0.06)
                self._typing_idx = bridge_end
                self._state = "retract_to_out"
            else:
                self._typing_idx += self._typing_dir * self.fps * dt
                if self._typing_idx >= n_typ - 1:
                    self._typing_idx = float(n_typ - 1)
                    self._typing_dir = -1.0
                elif self._typing_dir < 0 and self._typing_idx <= bridge_end:
                    self._typing_idx = bridge_end
                    self._typing_dir = 1.0

        elif self._state == "retract_to_out":
            if typing_wanted:
                self._state = "enter_typing"
            else:
                self._typing_idx -= self.fps * 1.80 * dt
                if self._typing_idx <= 0.0:
                    self._typing_idx = 0.0
                    self._snapshot_seam(0.09)
                    if mouse_wanted:
                        self._mouse_idx = 0.0
                        self._mouse_dir = 1.0
                        self._state = "mouse"
                    else:
                        self._idle_idx = 0.0
                        self._idle_dir = 1.0
                        self._state = "idle"

        elif self._state == "retract_to_slam":
            self._typing_idx -= self.fps * 3.8 * dt
            if self._typing_idx <= 0.0:
                self._typing_idx = 0.0
                self._snapshot_seam(0.06)
                self._slam_idx = self.slam_start_retract
                self._slam_impact_fired = False
                self._state = "slam"

        elif self._state == "slam":
            speed_mul = 1.85 if self._slam_idx < (self.slam_impact_frame - 9.0) else 1.05
            self._slam_idx += self.slam_fps * speed_mul * dt
            if not self._slam_impact_fired and self._slam_idx >= self.slam_impact_frame:
                self._slam_impact_fired = True
                self._shake_timer = 0.13
            if self._slam_idx >= n_slam - 1:
                self._slam_idx = float(n_slam - 1)
                self._snapshot_seam(0.11)
                if self.slam_end_pose == "out":
                    if typing_wanted:
                        self._typing_idx = 0.0
                        self._typing_dir = 1.0
                        self._state = "enter_typing"
                    elif mouse_wanted:
                        self._mouse_idx = 0.0
                        self._mouse_dir = 1.0
                        self._state = "mouse"
                    else:
                        self._idle_idx = 0.0
                        self._idle_dir = 1.0
                        self._state = "idle"
                else:
                    if typing_wanted:
                        self._typing_idx = 36.0
                        self._typing_dir = 1.0
                        self._state = "typing"
                    else:
                        self._typing_idx = bridge_end
                        self._state = "retract_to_out"

        if self._seam_t < 1.0:
            self._seam_t = min(1.0, self._seam_t + dt / self._seam_dur)
            if self._seam_t >= 1.0:
                self._prev_arr = None

        if self._shake_timer > 0.0:
            self._shake_timer = max(0.0, self._shake_timer - dt)

        alive: list[KeyBubble] = []
        for b in self._bubbles:
            b.life += dt
            if b.life < b.max_life:
                b.x += b.vx * dt
                b.y += b.vy * dt
                b.vy *= 0.94
                b.vx *= 0.96
                alive.append(b)
        self._bubbles = alive

        self.update()

    def _draw_key_bubbles(self, painter: QPainter) -> None:
        if not self._bubbles:
            return
        w, h = float(self.width()), float(self.height())
        font_px = max(10, int(round(w * 0.044)))
        font = QFont("Segoe UI")
        font.setPixelSize(font_px)
        font.setBold(True)
        painter.setFont(font)
        fm = QFontMetricsF(font)

        for b in self._bubbles:
            t = b.life / b.max_life

            if t < 0.14:
                u = t / 0.14
                pop_scale = 0.45 + 0.73 * math.sin(u * math.pi * 0.5)
            elif t < 0.28:
                u = (t - 0.14) / 0.14
                pop_scale = 1.18 - 0.18 * u
            else:
                pop_scale = 1.0 - 0.12 * ((t - 0.28) / 0.72)

            if t < 0.08:
                alpha = t / 0.08
            elif t > 0.58:
                alpha = max(0.0, 1.0 - ((t - 0.58) / 0.42) ** 1.35)
            else:
                alpha = 1.0

            top_rgb, lip_rgb, border_rgb, text_rgb = KEYCAP_THEMES[b.theme_idx]
            a_u8 = int(max(0, min(255, round(alpha * 255))))

            text_w = fm.horizontalAdvance(b.label)
            pad_x = max(6.0, w * 0.020)
            cap_h = max(19.0, w * 0.072)
            cap_w = max(cap_h, text_w + pad_x * 2.0)
            lip_h = max(2.5, w * 0.010)
            radius = max(5.0, cap_h * 0.30)

            cx = max(cap_w * 0.55, min(w - cap_w * 0.55, b.x * w))
            cy = b.y * h

            painter.save()
            painter.translate(cx, cy)
            painter.rotate(b.rot * (1.0 - t * 0.4))
            painter.scale(pop_scale, pop_scale)

            shadow_rect = QRectF(-cap_w * 0.5, -cap_h * 0.5 + lip_h + 2.0, cap_w, cap_h)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QBrush(QColor(40, 28, 36, int(a_u8 * 0.22))))
            painter.drawRoundedRect(shadow_rect, radius, radius)

            lip_rect = QRectF(-cap_w * 0.5, -cap_h * 0.5 + lip_h, cap_w, cap_h)
            painter.setBrush(QBrush(QColor(lip_rgb[0], lip_rgb[1], lip_rgb[2], a_u8)))
            painter.setPen(QPen(QColor(border_rgb[0], border_rgb[1], border_rgb[2], a_u8), 1.4))
            painter.drawRoundedRect(lip_rect, radius, radius)

            top_rect = QRectF(-cap_w * 0.5, -cap_h * 0.5, cap_w, cap_h)
            painter.setBrush(QBrush(QColor(top_rgb[0], top_rgb[1], top_rgb[2], a_u8)))
            painter.setPen(QPen(QColor(border_rgb[0], border_rgb[1], border_rgb[2], a_u8), 1.4))
            painter.drawRoundedRect(top_rect, radius, radius)

            painter.setPen(QColor(text_rgb[0], text_rgb[1], text_rgb[2], a_u8))
            painter.drawText(top_rect, Qt.AlignmentFlag.AlignCenter, b.label)
            painter.restore()

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)

        if self._shake_timer > 0.0:
            u = 1.0 - (self._shake_timer / 0.13)
            amp = max(2.5, self.width() * 0.014)
            dy = math.sin(u * math.pi) * amp
            painter.translate(0.0, dy)

        target = self.rect()
        pms, arrs, idx = self._current_clip_and_index()

        if self._prev_arr is not None and self._seam_t < 0.995:
            if self._prev_arr.shape == arrs[idx].shape:
                out = blend_rgba(self._prev_arr, arrs[idx], self._seam_t)
            else:
                out = arrs[idx]
            h, w = out.shape[:2]
            qimg = QImage(out.data, w, h, w * 4, QImage.Format.Format_RGBA8888_Premultiplied)
            painter.drawImage(target, qimg)
        else:
            painter.drawPixmap(target, pms[idx])

        self._draw_key_bubbles(painter)
        if self._state == "offwork_sleep":
            self._draw_sleep_zzz(painter)

    def _draw_sleep_zzz(self, painter: QPainter) -> None:
        now = time.perf_counter()
        w, h = float(self.width()), float(self.height())
        base_px = max(12, int(round(w * 0.058)))
        for i, ch in enumerate(("z", "Z", "z")):
            phase = ((now * 0.42) + i * 0.33) % 1.0
            alpha = math.sin(phase * math.pi)
            if alpha <= 0.03:
                continue
            a_u8 = int(round(alpha * 220))
            px = max(10, int(round(base_px * (0.72 + phase * 0.55))))
            font = QFont("Comic Sans MS")
            font.setPixelSize(px)
            font.setBold(True)
            painter.setFont(font)
            x = w * (0.68 + phase * 0.16) + math.sin(phase * math.pi * 2.0) * (w * 0.022)
            y = h * (0.28 - phase * 0.20)
            painter.save()
            painter.translate(x, y)
            painter.rotate(-10.0 + phase * 18.0)
            painter.setPen(QColor(80, 62, 86, int(a_u8 * 0.42)))
            painter.drawText(QPoint(1, 2), ch)
            painter.setPen(QColor(255, 245, 250, a_u8))
            painter.drawText(QPoint(0, 0), ch)
            painter.restore()

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._press_pos = event.globalPosition().toPoint()
            self._drag_pos = self._press_pos - self.frameGeometry().topLeft()
            self._drag_moved = False
            self._dbl_clicked = False
            event.accept()
        elif event.button() == Qt.MouseButton.RightButton:
            self._menu_open = True
            try:
                menu = self._build_menu()
                menu.exec(event.globalPosition().toPoint())
            finally:
                self._menu_open = False
            self.tray.setContextMenu(self._build_menu())
            self._keep_topmost()
            event.accept()

    def mouseMoveEvent(self, event) -> None:
        if self._drag_pos is not None and event.buttons() & Qt.MouseButton.LeftButton:
            cur = event.globalPosition().toPoint()
            if self._press_pos is not None and (cur - self._press_pos).manhattanLength() >= 5:
                self._drag_moved = True
                self._click_timer.stop()
            if self._drag_moved:
                self.move(cur - self._drag_pos)
                if self.timer_card.isVisible():
                    self._position_timer_card()
            event.accept()

    def mouseDoubleClickEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._click_timer.stop()
            self._dbl_clicked = True
            self.toggle_todo_list()
            event.accept()

    def mouseReleaseEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            was_drag = self._drag_moved
            was_dbl = self._dbl_clicked
            self._drag_pos = None
            self._press_pos = None
            self._drag_moved = False
            self._dbl_clicked = False
            if was_drag:
                self.settings["pos"] = [self.x(), self.y()]
                save_settings(self.settings)
            elif not was_dbl:
                self._click_timer.start()
            event.accept()
