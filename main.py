"""Entry point for VideoPet (咕咕嘎嘎双视频桌宠)."""

from __future__ import annotations

import ctypes
import sys

from PyQt6.QtWidgets import QApplication

from src.video_pet import VideoPetWidget


def _ensure_single_instance() -> bool:
    if sys.platform != "win32":
        return True
    mutex = ctypes.windll.kernel32.CreateMutexW(None, False, "Global\\VideoPet_SingleInstance_v1")
    if ctypes.windll.kernel32.GetLastError() == 183:
        return False
    _ensure_single_instance._mutex = mutex  # type: ignore[attr-defined]
    return True


def main() -> int:
    if not _ensure_single_instance():
        return 0
    app = QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(False)
    pet = VideoPetWidget()
    pet.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
