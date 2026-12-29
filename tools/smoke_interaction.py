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

    # ---- 走路
    pet.enter_walk()
    QTest.qWait(700)
    check("能进入走路状态并移动", pet.state == "walk" and pet._frame_key.startswith("walk"), pet._frame_key)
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
    check("大小可切换到 160px", pet._size == 160 and pet.width() == 160, f"{pet._size}/{pet.width()}")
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

    # ---- 托盘
    check("系统托盘创建成功", tray is not None and tray.isVisible())

    pet.quit_app()
    failed = [r for r in results if not r[1]]
    print(f"\n== {len(results) - len(failed)}/{len(results)} 通过 ==")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())