# -*- coding: utf-8 -*-
"""右键菜单与系统托盘：桌宠右键菜单和托盘菜单共用同一份菜单。"""
from __future__ import annotations

import random

from PySide6.QtCore import QObject, Qt
from PySide6.QtGui import QAction, QActionGroup, QIcon
from PySide6.QtWidgets import QMenu, QMessageBox, QSystemTrayIcon

from config import APP_NAME, APP_VERSION

SIZE_OPTIONS = [
    ("小 · 96px", 96),
    ("标准 · 128px", 128),
    ("大 · 160px", 160),
    ("特大 · 192px", 192),
]

FEED_LINES = ["咔嚓咔嚓～能量满格！", "谢谢主人，螺丝真好吃！", "嗷呜一口，动力 +100%！"]
PAT_LINES = ["嘿嘿，被摸头好开心～", "再摸一下嘛～", "舒服得齿轮都要转起来啦"]
TRAY_LINES = ["我在这儿呢～", "有什么可以帮你的吗？", "随时待命！"]

MENU_QSS = """
QMenu {
    background-color: #FFFFFF;
    border: 1px solid #C3D3E2;
    border-radius: 8px;
    padding: 6px 4px;
    font-family: "Microsoft YaHei UI", "Microsoft YaHei";
    font-size: 13px;
    color: #22364A;
}
QMenu::item {
    padding: 6px 26px 6px 16px;
    border-radius: 5px;
    background: transparent;
}
QMenu::item:selected {
    background-color: #E6F0FA;
}
QMenu::item:disabled {
    color: #9FB0C0;
}
QMenu::separator {
    height: 1px;
    background: #E2EAF2;
    margin: 5px 10px;
}
"""


class PetMenu(QObject):
    """构建并维护桌宠右键菜单（状态与 config 双向同步）。"""

    def __init__(self, pet, cfg, reminders) -> None:
        super().__init__(pet)
        self.pet = pet
        self.cfg = cfg
        self.reminders = reminders
        self.menu = QMenu(pet)
        self.menu.setStyleSheet(MENU_QSS)
        self._build()
        self.menu.aboutToShow.connect(self._sync)
        pet.set_context_menu(self.menu)

    # ------------------------------------------------------------ 构建
    def _build(self) -> None:
        m = self.menu

        self.a_feed = m.addAction("喂颗能量螺丝", self._on_feed)
        self.a_pat = m.addAction("摸摸头", self._on_pat)
        m.addSeparator()

        self.a_sleep = m.addAction("去睡觉", self._on_sleep_toggle)
        self.a_walk = QAction("自由散步", m)
        self.a_walk.setCheckable(True)
        self.a_walk.triggered.connect(self._on_walk_toggled)
        m.addAction(self.a_walk)

        # 大小子菜单
        size_menu = m.addMenu("大小")
        self._size_group = QActionGroup(m)
        self._size_group.setExclusive(True)
        self._size_actions: dict[int, QAction] = {}
        for label, value in SIZE_OPTIONS:
            act = QAction(label, m)
            act.setCheckable(True)
            act.triggered.connect(lambda checked=False, v=value: self._on_size(v))
            self._size_group.addAction(act)
            size_menu.addAction(act)
            self._size_actions[value] = act

        self.a_top = QAction("始终置顶", m)
        self.a_top.setCheckable(True)
        self.a_top.triggered.connect(self._on_top_toggled)
        m.addAction(self.a_top)
        m.addSeparator()

        # 提醒子菜单
        remind_menu = m.addMenu("健康提醒")
        self.a_remind_on = QAction("开启提醒", m)
        self.a_remind_on.setCheckable(True)
        self.a_remind_on.triggered.connect(self._on_remind_toggled)
        remind_menu.addAction(self.a_remind_on)

        self.a_water = QAction("喝水提醒", m)
        self.a_water.setCheckable(True)
        self.a_water.triggered.connect(self._on_water_toggled)
        remind_menu.addAction(self.a_water)

        self.a_sit = QAction("久坐提醒", m)
        self.a_sit.setCheckable(True)
        self.a_sit.triggered.connect(self._on_sit_toggled)
        remind_menu.addAction(self.a_sit)

        remind_menu.addSeparator()
        self.a_remind_now = QAction("现在提醒我一次", m)
        self.a_remind_now.triggered.connect(self._on_remind_now)
        remind_menu.addAction(self.a_remind_now)

        self.a_reset = m.addAction("回到屏幕右下角", self._on_reset)
        self.a_about = m.addAction("关于小卡尺", self._on_about)
        m.addSeparator()
        self.a_quit = m.addAction("退出", self.pet.quit_app)

    # ------------------------------------------------------------ 同步状态
    def _sync(self) -> None:
        cfg = self.cfg
        sleep_now = self.pet.state == "sleep"
        self.a_sleep.setText("叫醒它" if sleep_now else "去睡觉")
        self.a_walk.setChecked(bool(cfg.get("walk_enabled", True)))
        self.a_top.setChecked(bool(cfg.get("always_on_top", True)))

        cur_size = int(cfg.get("size", 128))
        for value, act in self._size_actions.items():
            act.setChecked(value == cur_size)

        enabled = bool(cfg.get("reminders_enabled", True))
        self.a_remind_on.setChecked(enabled)
        water_min = int(cfg.get("water_reminder_minutes", 45) or 0)
        sit_min = int(cfg.get("sit_reminder_minutes", 60) or 0)
        self.a_water.setText(f"喝水提醒（每 {water_min} 分钟）" if water_min > 0 else "喝水提醒")
        self.a_sit.setText(f"久坐提醒（每 {sit_min} 分钟）" if sit_min > 0 else "久坐提醒")
        self.a_water.setChecked(water_min > 0)
        self.a_sit.setChecked(sit_min > 0)
        self.a_water.setEnabled(enabled)
        self.a_sit.setEnabled(enabled)

    # ------------------------------------------------------------ 动作响应
    def _on_feed(self) -> None:
        self.pet.touch()
        if self.pet.state != "drag":
            self.pet.enter_happy(1.5)
        self.pet.bubble.say(random.choice(FEED_LINES), 2600, self.pet.pet_rect())

    def _on_pat(self) -> None:
        self.pet.touch()
        if self.pet.state != "drag":
            self.pet.enter_happy(1.3)
        self.pet.bubble.say(random.choice(PAT_LINES), 2400, self.pet.pet_rect())

    def _on_sleep_toggle(self) -> None:
        if self.pet.state == "sleep":
            self.pet.touch()
            self.pet.enter_happy(1.2)
            self.pet.bubble.say("早上好！我醒啦～", 2200, self.pet.pet_rect())
        else:
            self.pet.touch()
            self.pet.enter_sleep()

    def _on_walk_toggled(self, checked: bool) -> None:
        self.cfg.set("walk_enabled", bool(checked))
        self.cfg.save()

    def _on_size(self, value: int) -> None:
        self.cfg.set("size", int(value))
        self.cfg.save()
        self.pet.set_size(int(value))

    def _on_top_toggled(self, checked: bool) -> None:
        self.cfg.set("always_on_top", bool(checked))
        self.cfg.save()
        self.pet.set_always_on_top(bool(checked))

    def _on_remind_toggled(self, checked: bool) -> None:
        self.cfg.set("reminders_enabled", bool(checked))
        self.cfg.save()
        if checked:
            self.reminders.reset_all()

    def _on_water_toggled(self, checked: bool) -> None:
        self.cfg.set("water_reminder_minutes", 45 if checked else 0)
        self.cfg.save()
        self.reminders.reset_water()

    def _on_sit_toggled(self, checked: bool) -> None:
        self.cfg.set("sit_reminder_minutes", 60 if checked else 0)
        self.cfg.save()
        self.reminders.reset_sit()

    def _on_remind_now(self) -> None:
        text = self.reminders.fire("water")
        self.pet.celebrate()
        self.pet.bubble.say(text, 8000, self.pet.pet_rect())

    def _on_reset(self) -> None:
        self.pet.reset_position()
        self.pet.bubble.say("回到老位置啦～", 2000, self.pet.pet_rect())

    def _on_about(self) -> None:
        QMessageBox.about(
            self.pet,
            f"关于{APP_NAME}",
            f"{APP_NAME} v{APP_VERSION}\n\n"
            "一只住在桌面上的工业风小宠物：\n"
            "· 左键点击：和它互动\n"
            "· 按住左键拖动：拎起来，松手会落回任务栏上方\n"
            "· 右键：喂食、大小、置顶、健康提醒等设置\n"
            "· 系统托盘图标：左键叫它出来，右键打开同一份菜单\n\n"
            "素材由 AI 生成，程序基于 Python + PySide6。",
        )


def create_tray(app, pet, pet_menu: PetMenu, frames) -> QSystemTrayIcon | None:
    """创建系统托盘图标，托盘不可用时返回 None（桌宠仍可正常使用）。"""
    if not QSystemTrayIcon.isSystemTrayAvailable():
        return None
    tray = QSystemTrayIcon()
    icon_pm = frames["idle"].scaled(64, 64, Qt.KeepAspectRatio, Qt.SmoothTransformation)
    tray.setIcon(QIcon(icon_pm))
    tray.setToolTip(f"{APP_NAME} · 左键互动，右键菜单")
    tray.setContextMenu(pet_menu.menu)

    def _on_activated(reason) -> None:
        if reason == QSystemTrayIcon.ActivationReason.Trigger:
            pet.touch()
            pet.show_pet()
            if pet.state != "drag":
                pet.enter_happy(1.3)
            pet.bubble.say(random.choice(TRAY_LINES), 2200, pet.pet_rect())

    tray.activated.connect(_on_activated)
    tray.show()
    return tray
