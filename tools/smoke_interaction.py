# -*- coding: utf-8 -*-
"""自动交互测试：驱动桌宠状态机、菜单、提醒与拖拽落下逻辑。运行前请先退出正在运行的桌宠。"""
from __future__ import annotations

import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from PySide6.QtCore import QEvent, QPoint, QPointF, Qt  # noqa: E402
from PySide6.QtGui import QMouseEvent  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from config import Config  # noqa: E402
from main import load_frames  # noqa: E402
from pet_window import PetWindow  # noqa: E402
from reminders import ReminderManager  # noqa: E402
from tray import PetMenu, create_tray  # noqa: E402

results: list[tuple[str, bool, str]] = []


def check(name: str, cond: bool, detail: str = "") -> None:
    results.append((name, bool(cond), detail))
    print(("PASS " if cond else "FAIL ") + name + (f"  [{detail}]" if detail else ""))


def send_mouse(widget, etype, local, global_, buttons=Qt.LeftButton, button=Qt.LeftButton):
    ev = QMouseEvent(etype, QPointF(local), QPointF(global_), button, buttons, Qt.NoModifier)
    QApplication.sendEvent(widget, ev)


def main() -> int:
    app = QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(False)

    tmpdir = Path(tempfile.mkdtemp(prefix="pet_test_"))
    cfg = Config(tmpdir / "config.json")
    frames = load_frames()
    pet = PetWindow(cfg, frames)
    reminders = ReminderManager(cfg)
    menu = PetMenu(pet, cfg, reminders)
    tray = create_tray(app, pet, menu, frames)
    pet.show_pet()
    QTest.qWait(500)

    check("启动后处于待机", pet.state == "idle", pet.state)

    # ---- 待机呼吸微动
    sy1 = pet._rp["sy"]
    QTest.qWait(450)
    sy2 = pet._rp["sy"]
    check("待机时有呼吸微动", abs(sy2 - sy1) > 0.004, f"{sy1:.4f} -> {sy2:.4f}")

    # ---- 走路：缓起缓停 + 步态帧交替
    pet.enter_walk()
    xs: list[float] = []
    keys: set[str] = set()
    for _ in range(12):
        QTest.qWait(60)
        xs.append(pet.fx)
        if pet._frame_key:
            keys.add(pet._frame_key.replace("_flip", ""))
    deltas = [abs(xs[i + 1] - xs[i]) for i in range(len(xs) - 1)]
    moving = [d for d in deltas if d > 0.01]
    check("能进入走路状态并移动", pet.state == "walk" and pet._frame_key.startswith("walk"), pet._frame_key)
    check("走路经过加速段（起步慢、中途快）", len(moving) >= 4 and moving[0] < max(moving) * 0.7,
          f"{[round(d, 2) for d in moving[:6]]}")
    check("走路会交替切换步态帧", {"walk1", "walk2"} <= keys, str(sorted(keys)))
    pet.enter_idle()
    QTest.qWait(100)

    # ---- 睡觉
    pet.enter_sleep()
    QTest.qWait(300)
    check("能进入睡觉状态", pet.state == "sleep" and pet._frame_key == "sleep", pet._frame_key)

    # ---- 点击唤醒（模拟左键单击）
    center = QPoint(pet.width() // 2, pet.height() // 2)
    gpos = pet.pos() + center
    send_mouse(pet, QEvent.MouseButtonPress, center, gpos)
    send_mouse(pet, QEvent.MouseButtonRelease, center, gpos, buttons=Qt.NoButton)
    QTest.qWait(200)
    check("点击睡觉的桌宠会唤醒并开心", pet.state == "happy" and pet.bubble.isVisible(), pet.state)
    QTest.qWait(1500)
    check("开心状态会自动回到待机", pet.state == "idle", pet.state)

    # ---- 开心跳跃：窗口整体上移 + 落地压扁回弹
    QTest.qWait(300)
    base_y = pet.y()
    min_y = base_y
    min_sy = 1.0
    pet.enter_happy(1.4)
    for _ in range(45):
        QTest.qWait(20)
        min_y = min(min_y, pet.y())
        min_sy = min(min_sy, pet._rp["sy"])
    check("开心时会跳起来（窗口上移）", base_y - min_y > 8, f"上移 {base_y - min_y}px")
    check("落地有压扁回弹", min_sy < 0.95, f"最小 sy={min_sy:.3f}")
    QTest.qWait(200)

    # ---- 右键菜单：喂食
    menu._sync()
    menu.a_feed.trigger()
    QTest.qWait(200)
    check("菜单喂食触发开心+气泡", pet.state == "happy" and pet.bubble.isVisible(), pet.state)
    QTest.qWait(1700)

    # ---- 菜单弹出（检查不报错、样式正常）
    menu._sync()
    menu.menu.popup(pet.pos() + QPoint(0, -menu.menu.sizeHint().height()))
    QTest.qWait(400)
    check("右键菜单可弹出", menu.menu.isVisible())
    menu.menu.close()
    QTest.qWait(100)

    # ---- 改大小
    menu._on_size(160)
    QTest.qWait(200)
    check("大小可切换到 160px", pet._size == 160 and pet.width() == 160 + 2 * pet._pad, f"{pet._size}/{pet.width()}")
    menu._on_size(128)
    QTest.qWait(200)
    check("大小可切回 128px", pet._size == 128, str(pet._size))

    # ---- 提醒
    fired: list[str] = []
    reminders.remind.connect(fired.append)
    reminders._water_due = time.monotonic() - 1
    reminders._sit_due = time.monotonic() + 9999
    reminders._check()
    check("喝水提醒到点会触发", len(fired) == 1, fired[0] if fired else "无")
    fired.clear()
    reminders._sit_due = time.monotonic() - 1
    reminders._water_due = time.monotonic() + 9999
    reminders._check()
    check("久坐提醒到点会触发", len(fired) == 1, fired[0] if fired else "无")
    menu.a_remind_now.trigger()
    QTest.qWait(200)
    check("“现在提醒我一次”可用", pet.bubble.isVisible())

    # ---- 拖拽 -> 松手下落 -> 落回地面
    pet.enter_idle()
    QTest.qWait(100)
    floor_before = pet._ground_y()
    center = QPoint(pet.width() // 2, pet.height() // 2)
    gpos = pet.pos() + center
    send_mouse(pet, QEvent.MouseButtonPress, center, gpos)
    for i in range(1, 6):
        gp = gpos + QPoint(i * 20, -i * 30)
        lp = center + QPoint(i * 20, -i * 30)
        send_mouse(pet, QEvent.MouseMove, lp, gp)
        QTest.qWait(20)
    check("按住拖动进入被拎起状态", pet.state == "drag" and pet._frame_key == "drag", pet.state)
    send_mouse(pet, QEvent.MouseButtonRelease, lp, gp, buttons=Qt.NoButton)
    QTest.qWait(60)
    check("松手进入下落状态", pet.state == "fall", pet.state)
    QTest.qWait(1600)
    check("落地后回到待机并贴合地面", pet.state == "idle" and abs(pet.fy - floor_before) < 1.0, f"{pet.state} y={pet.fy} floor={floor_before}")

    # ---- 透明区域点击穿透（仅 Windows：透明内边距不应挡住桌面点击）
    if sys.platform == "win32":
        import ctypes
        from ctypes import wintypes

        u = ctypes.windll.user32
        u.WindowFromPoint.restype = wintypes.HWND
        u.WindowFromPoint.argtypes = [wintypes.POINT]
        hwnd = int(pet.windowHandle().winId())
        corner = pet.pos() + QPoint(2, 2)
        mid = pet.pet_rect().center()
        h_corner = int(u.WindowFromPoint(wintypes.POINT(corner.x(), corner.y())) or 0)
        h_mid = int(u.WindowFromPoint(wintypes.POINT(mid.x(), mid.y())) or 0)
        check("透明内边距区域可穿透鼠标", h_corner != hwnd, f"corner={h_corner} pet={hwnd}")
        check("角色实体区域可接收鼠标", h_mid == hwnd, f"mid={h_mid} pet={hwnd}")

    # ---- 托盘
    check("系统托盘创建成功", tray is not None and tray.isVisible())

    pet.quit_app()
    failed = [r for r in results if not r[1]]
    print(f"\n== {len(results) - len(failed)}/{len(results)} 通过 ==")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
