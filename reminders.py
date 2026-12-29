# -*- coding: utf-8 -*-
"""健康提醒调度：喝水 / 久坐，按配置间隔触发一次回调文本。"""
from __future__ import annotations

import random
import time

from PySide6.QtCore import QObject, QTimer, Signal

WATER_LINES = [
    "主人，该喝水啦！去接一杯温水吧～",
    "喝水时间到！补充水分，脑子更转得动哦。",
    "咕嘟咕嘟～你也该喝口水啦！",
]
SIT_LINES = [
    "坐太久啦！起来活动两分钟，伸个懒腰吧～",
    "该起身走两步啦，顺便看看远处放松眼睛。",
    "久坐提醒：肩膀耸一耸、脖子转一转～",
]


class ReminderManager(QObject):
    """按分钟级间隔定时发出 remind 信号，携带一句提醒文案。"""

    remind = Signal(str)

    def __init__(self, cfg) -> None:
        super().__init__()
        self.cfg = cfg
        self._water_due = self._next(self.cfg.get("water_reminder_minutes", 45))
        self._sit_due = self._next(self.cfg.get("sit_reminder_minutes", 60))
        self._timer = QTimer(self)
        self._timer.setInterval(3000)
        self._timer.timeout.connect(self._check)
        self._timer.start()

    @staticmethod
    def _next(minutes) -> float:
        return time.monotonic() + max(1.0, float(minutes or 0)) * 60.0

    # ------------------------------------------------------------ 重置计时
    def reset_water(self) -> None:
        self._water_due = self._next(self.cfg.get("water_reminder_minutes", 45))

    def reset_sit(self) -> None:
        self._sit_due = self._next(self.cfg.get("sit_reminder_minutes", 60))

    def reset_all(self) -> None:
        self.reset_water()
        self.reset_sit()

    # ------------------------------------------------------------ 立即提醒
    def fire(self, kind: str) -> str:
        """返回一句提醒文案并重置该类计时。"""
        if kind == "water":
            self.reset_water()
            return random.choice(WATER_LINES)
        self.reset_sit()
        return random.choice(SIT_LINES)

    # ------------------------------------------------------------ 定时检查
    def _check(self) -> None:
        if not self.cfg.get("reminders_enabled", True):
            return
        now = time.monotonic()

        water_min = self.cfg.get("water_reminder_minutes", 45) or 0
        if water_min > 0 and now >= self._water_due:
            self._water_due = self._next(water_min)
            self.remind.emit(random.choice(WATER_LINES))

        sit_min = self.cfg.get("sit_reminder_minutes", 60) or 0
        if sit_min > 0 and now >= self._sit_due:
            self._sit_due = self._next(sit_min)
            self.remind.emit(random.choice(SIT_LINES))