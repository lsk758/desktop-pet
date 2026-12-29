# -*- coding: utf-8 -*-
"""小卡尺机器人 · 桌面宠物入口。

运行：python main.py
依赖：PySide6（pip install -r requirements.txt）
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

from PySide6.QtCore import QDir, QLockFile, QTimer, Qt
from PySide6.QtGui import QIcon, QPixmap
from PySide6.QtWidgets import QApplication, QMessageBox

from config import APP_NAME, Config, FRAME_NAMES, frame_path, restore_missing_frames
from pet_window import PetWindow
from reminders import ReminderManager
from tray import PetMenu, create_tray


def load_frames() -> dict[str, QPixmap]:
    # 仓库克隆后缺 PNG 时，自动从 assets/encoded/*.b64 解码恢复
    restore_missing_frames()
    frames: dict[str, QPixmap] = {}
    missing: list[str] = []
    for name in FRAME_NAMES:
        path = frame_path(f"{name}.png")
        pm = QPixmap(str(path))
        if pm.isNull():
            missing.append(str(path))
        else:
            frames[name] = pm
    if missing:
        raise RuntimeError("缺少桌宠素材文件：\n" + "\n".join(missing) + "\n请先运行 tools/prepare_assets.py 生成。")
    return frames


def main() -> int:
    app = QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(False)
    app.setApplicationName(APP_NAME)

    # 单实例：已经有一只在运行时直接退出
    lock = QLockFile(str(Path(QDir.tempPath()) / "xiaokachi-pet.lock"))
    lock.setStaleLockTime(0)
    if not lock.tryLock(0):
        QMessageBox.information(None, APP_NAME, "已经有一只小卡尺机器人在桌面上啦～\n看看屏幕右下角或系统托盘。")
        return 0

    try:
        frames = load_frames()
    except RuntimeError as exc:
        QMessageBox.critical(None, APP_NAME, str(exc))
        return 1

    app.setWindowIcon(QIcon(frames["idle"]))

    cfg = Config()
    pet = PetWindow(cfg, frames)
    reminders = ReminderManager(cfg)
    menu = PetMenu(pet, cfg, reminders)
    tray = create_tray(app, pet, menu, frames)

    def on_remind(text: str) -> None:
        pet.celebrate()
        pet.touch()
        pet.bubble.say(text, 9000, pet.pet_rect())

    reminders.remind.connect(on_remind)

    pet.show_pet()

    # 启动问候
    QTimer.singleShot(700, lambda: pet.bubble.say("嗨，我是小卡尺！右键可以打开菜单哦～", 3200, pet.pet_rect()))

    # 冒烟测试模式：PET_SMOKE_TEST=1 时 6 秒后自动退出（用于自动化检查）
    if os.environ.get("PET_SMOKE_TEST") == "1":
        QTimer.singleShot(6000, pet.quit_app)

    rc = app.exec()
    if tray is not None:
        tray.hide()
    lock.unlock()
    return rc


if __name__ == "__main__":
    sys.exit(main())
