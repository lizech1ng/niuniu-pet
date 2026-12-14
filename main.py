"""Entry point for GogaPet / 咕咕嘎嘎视频桌宠.

Every third-party import happens *after* the environment preflight, so a missing
or broken package produces one clear, actionable message instead of a raw
traceback (or, in the ``--windowed`` build, no message at all).
"""

from __future__ import annotations

import faulthandler
import os
import sys

from src import env_check

APP_NAME = "GogaPet"
APP_VERSION = "1.1.0"
MUTEX_NAME = "Global\\VideoPet_SingleInstance_v1"

USAGE = """GogaPet — 咕咕嘎嘎视频桌宠

用法:
  python main.py            启动桌宠
  python main.py --check    检查运行环境（缺依赖、缺资源、目录不可写）
  python main.py --selftest 启动窗口 2 秒后自动退出，用于打包/CI 冒烟验证
  python main.py --version  打印版本
  python main.py --help     显示本帮助
"""


def _ensure_single_instance() -> bool:
    """Return False when another instance already owns the global mutex."""
    import ctypes

    kernel32 = ctypes.windll.kernel32
    kernel32.CreateMutexW.restype = ctypes.c_void_p
    mutex = kernel32.CreateMutexW(None, False, MUTEX_NAME)
    if kernel32.GetLastError() == 183:  # ERROR_ALREADY_EXISTS
        return False
    _ensure_single_instance._mutex = mutex  # type: ignore[attr-defined]
    return True


def _install_crash_handler() -> None:
    """Dump crashes to a file and show a dialog — a windowed app has no console."""
    try:
        log_dir = os.path.join(env_check.data_dir(), "logs")
        os.makedirs(log_dir, exist_ok=True)
        log_path = os.path.join(log_dir, "goga-crash.log")
        # 只保留最近的记录：超过 256 KB 就在启动时截断，避免日志无限增长。
        try:
            if os.path.getsize(log_path) > 256 * 1024:
                os.replace(log_path, log_path + ".old")
        except OSError:
            pass
        # faulthandler 需要一个打开的文件描述符，所以这里必须提前打开；
        # 首次创建时写一行说明，避免用户看到一个空文件以为自己装错了。
        is_new = not os.path.exists(log_path) or os.path.getsize(log_path) == 0
        log_file = open(log_path, "a", encoding="utf-8", buffering=1)
        if is_new:
            log_file.write(
                "# GogaPet 崩溃日志：程序正常运行时本文件只有这两行说明，\n"
                "# 一旦出现 Python 异常或原生崩溃，堆栈会追加在下面。\n"
            )
    except Exception:
        return

    faulthandler.enable(log_file)
    reported = False

    def _hook(exc_type, exc, tb) -> None:
        nonlocal reported
        import traceback

        traceback.print_exception(exc_type, exc, tb, file=log_file)
        log_file.flush()
        if reported:
            return
        reported = True
        try:
            from PyQt6.QtWidgets import QApplication, QMessageBox

            if QApplication.instance() is None:
                return
            QMessageBox.critical(
                None,
                f"{APP_NAME} 运行出错",
                f"程序遇到未处理的异常，已写入日志：\n{log_path}\n\n"
                f"{exc_type.__name__}: {exc}",
            )
        except Exception:
            pass

    sys.excepthook = _hook


def _report_missing_dependencies(missing: list[tuple[str, str]]) -> int:
    names = "、".join(dist for dist, _ in missing)
    lines = [
        "",
        f"{APP_NAME} 缺少运行所需的 Python 包：{names}",
        "",
        env_check.INSTALL_HINT,
        "",
        "查看完整环境自检：python main.py --check",
        "",
    ]
    sys.stderr.write("\n".join(lines))
    sys.stderr.flush()
    return 2


def _run_self_test() -> int:
    """Build the real window for ~2 seconds and exit — proves the packaged bundle works.

    Used by the build script and CI, which cannot eyeball a GUI.
    """
    from PyQt6.QtCore import QTimer
    from PyQt6.QtWidgets import QApplication

    from src.video_pet import VideoPetWidget

    app = QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(False)
    pet = VideoPetWidget()
    pet.show()
    QTimer.singleShot(2500, pet.quit_app)
    app.exec()

    skins = [info.get("id", "?") for info in getattr(pet, "skins_info", [])]
    frames = len(getattr(pet, "idle_arrs", []) or [])
    ok = bool(skins) and frames > 0
    env_check.emit(
        f"{APP_NAME} self-test: skin={','.join(skins) or 'none'} idle_frames={frames} "
        f"-> {'PASS' if ok else 'FAIL'}\n",
        filename="self-test.txt",
    )
    return 0 if ok else 1


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if "--help" in args or "-h" in args:
        env_check.emit(USAGE)
        return 0
    if "--version" in args or "-V" in args:
        env_check.emit(f"{APP_NAME} {APP_VERSION} (Python {sys.version.split()[0]})\n")
        return 0
    if "--check" in args or "--doctor" in args:
        return env_check.main(args)

    if sys.platform != "win32":
        env_check.emit(
            f"{APP_NAME} 只支持 Windows 10 / 11（当前系统：{sys.platform}）。\n"
            "它依赖 Win32 全局键鼠轮询与置顶窗口，无法在其它平台运行。\n"
        )
        return 3

    missing = env_check.missing_packages()
    if missing:
        return _report_missing_dependencies(missing)

    if "--selftest" in args:
        return _run_self_test()

    from PyQt6.QtWidgets import QApplication

    from src.video_pet import VideoPetWidget

    if not _ensure_single_instance():
        return 0

    _install_crash_handler()

    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setApplicationVersion(APP_VERSION)
    app.setQuitOnLastWindowClosed(False)
    pet = VideoPetWidget()
    pet.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
