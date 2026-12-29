# -*- coding: utf-8 -*-
"""桌宠主窗口：透明置顶、状态机（待机 / 散步 / 睡觉 / 开心 / 被拎起 / 下落）、鼠标交互。"""
from __future__ import annotations

import random
import time

from PySide6.QtCore import QElapsedTimer, QPoint, QRect, Qt, QTimer
from PySide6.QtGui import QGuiApplication, QPainter, QPixmap, QRegion, QTransform
from PySide6.QtWidgets import QApplication, QMenu, QWidget

from bubble import SpeechBubble

# 状态
IDLE = "idle"
WALK = "walk"
SLEEP = "sleep"
HAPPY = "happy"
DRAG = "drag"
FALL = "fall"

# 站在地面上的状态（会自动贴住任务栏上沿）
GROUNDED = (IDLE, WALK, SLEEP, HAPPY)

TICK_MS = 30          # 约 33 帧/秒的逻辑刷新
BLINK_MS = 160        # 眨眼持续时长
WALK_ANIM_S = 0.16    # 走路两帧切换间隔

CLICK_LINES = [
    "咔哒！",
    "嘿嘿，我在呢～",
    "今天也要认真画图哦",
    "齿轮转起来啦！",
    "需要我陪你吗？",
]
WAKE_LINES = ["嗯？我没睡着…", "哎呀，被叫醒啦～", "呼啊…几点了？"]
LAND_LINES = ["稳稳落地！", "哎哟～还好我结实", "重力真讨厌…", "安全着陆～"]


class PetWindow(QWidget):
    def __init__(self, cfg, frames: dict[str, QPixmap]) -> None:
        super().__init__(None)
        self.cfg = cfg
        self._frames = frames
        self._size = int(cfg.get("size", 128))
        self.menu: QMenu | None = None

        self.setWindowTitle("小卡尺机器人")
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WA_ShowWithoutActivating, True)
        self._apply_window_flags()

        self.bubble = SpeechBubble()
        self._build_scaled()
        self.resize(self._size, self._size)
        self._cur_pix: QPixmap | None = None
        self._frame_key: str | None = None

        # ---- 状态机字段
        self.state = IDLE
        self._t_state = 0.0
        self._next_decide = self._rand_idle_wait()
        self.facing = 1
        self._walk_target_x = 0.0
        self._walk_anim_t = 0.0
        self._happy_duration = 1.4

        # ---- 位置与物理
        self.fx = 0.0
        self.fy = 0.0
        self.vx = 0.0
        self.vy = 0.0

        # ---- 鼠标拖拽
        self._pressed = False
        self._dragging = False
        self._press_global = QPoint()
        self._drag_offset = QPoint()
        self._vx_hist: list[tuple[float, float]] = []

        # ---- 互动 / 眨眼计时（单调时钟，不受系统时间调整影响）
        self._last_interact = time.monotonic()
        self._next_blink = time.monotonic() + random.uniform(2.5, 5.5)
        self._blink_until = 0.0

        self._really_quit = False
        self._clock = QElapsedTimer()
        self._clock.start()
        self._last_t = 0.0

        self._place_initial()

        self._timer = QTimer(self)
        self._timer.setInterval(TICK_MS)
        self._timer.timeout.connect(self._tick)
        self._timer.start()

    # ================================================================ 窗口设置
    def _apply_window_flags(self) -> None:
        flags = Qt.FramelessWindowHint | Qt.Tool
        if self.cfg.get("always_on_top", True):
            flags |= Qt.WindowStaysOnTopHint
        self.setWindowFlags(flags)

    def set_context_menu(self, menu: QMenu) -> None:
        self.menu = menu

    def contextMenuEvent(self, event) -> None:  # noqa: N802
        if self.menu is not None:
            self.menu.popup(event.globalPos())
            event.accept()

    def closeEvent(self, event) -> None:  # noqa: N802
        if self._really_quit:
            event.accept()
        else:
            event.ignore()

    def quit_app(self) -> None:
        self._really_quit = True
        self._timer.stop()
        self.bubble.hide_now()
        self.bubble.close()
        self.close()
        QApplication.quit()

    def set_always_on_top(self, on: bool) -> None:
        was_visible = self.isVisible()
        flags = self.windowFlags()
        if on:
            flags |= Qt.WindowStaysOnTopHint
        else:
            flags &= ~Qt.WindowStaysOnTopHint
        self.setWindowFlags(flags)
        if was_visible:
            self.move(int(round(self.fx)), int(round(self.fy)))
            self.show()

    # ================================================================ 素材缩放与遮罩
    def _build_scaled(self) -> None:
        s = self._size
        self._pix: dict[str, QPixmap] = {}
        self._pix_flip: dict[str, QPixmap] = {}
        self._mask: dict[str, QRegion] = {}
        for name, pm in self._frames.items():
            sp = pm.scaled(s, s, Qt.KeepAspectRatio, Qt.SmoothTransformation)
            self._pix[name] = sp
            self._mask[name] = QRegion(sp.mask())
            if name in ("walk1", "walk2"):
                fp = sp.transformed(QTransform().scale(-1, 1))
                self._pix_flip[name] = fp
                self._mask[name + "_flip"] = QRegion(fp.mask())
        self._frame_key = None

    def set_size(self, size: int) -> None:
        """改变显示尺寸，保持脚底中心位置不动。"""
        size = int(size)
        if size == self._size:
            return
        old = self._size
        cx = self.fx + old / 2
        bottom = self.fy + old
        self._size = size
        self._build_scaled()
        self.resize(size, size)
        self.fx = cx - size / 2
        self.fy = bottom - size
        self._sync_pos()
        self._refresh_pixmap(force=True)
        self.updateGeometry()

    # ================================================================ 屏幕与地面
    def _screen_geo(self) -> QRect:
        center = QPoint(int(self.fx + self._size / 2), int(self.fy + self._size / 2))
        screen = QGuiApplication.screenAt(center) or QGuiApplication.primaryScreen()
        return screen.availableGeometry()

    def _ground_y(self) -> float:
        geo = self._screen_geo()
        return float(geo.bottom() + 1 - self._size)

    def _place_initial(self) -> None:
        screen = QGuiApplication.primaryScreen()
        geo = screen.availableGeometry()
        self.fx = float(geo.right() - self._size - 40)
        self.fy = float(geo.bottom() + 1 - self._size)

    def reset_position(self) -> None:
        self.touch()
        self.state = IDLE
        self._t_state = 0.0
        self._place_initial()
        self._sync_pos()
        self.show_pet()

    def show_pet(self) -> None:
        self.move(int(round(self.fx)), int(round(self.fy)))
        self.show()
        self.raise_()

    def _sync_pos(self) -> None:
        st = self.state
        if st in GROUNDED:
            self.fy = self._ground_y()
            geo = self._screen_geo()
            left = geo.left()
            right = geo.right() - self._size + 1
            if right >= left:
                self.fx = max(float(left), min(float(right), self.fx))
        if st != DRAG:
            x, y = int(round(self.fx)), int(round(self.fy))
            if x != self.x() or y != self.y():
                self.move(x, y)

    # ================================================================ 状态切换
    def touch(self) -> None:
        """记录一次用户互动，重置自动睡觉倒计时。"""
        self._last_interact = time.monotonic()

    def _rand_idle_wait(self) -> float:
        return random.uniform(3.5, 9.0)

    def _walk_speed(self) -> float:
        return 82.0 * self._size / 128.0    # 逻辑像素/秒

    def enter_idle(self) -> None:
        self.state = IDLE
        self._t_state = 0.0
        self._next_decide = self._rand_idle_wait()

    def enter_sleep(self) -> None:
        self.state = SLEEP
        self._t_state = 0.0
        self.bubble.hide_now()

    def enter_happy(self, duration: float = 1.4) -> None:
        self.state = HAPPY
        self._t_state = 0.0
        self._happy_duration = duration

    def enter_walk(self) -> None:
        geo = self._screen_geo()
        left = float(geo.left())
        right = float(geo.right() - self._size + 1)
        if right - left < 40:
            return
        direction = random.choice((-1, 1))
        dist = random.uniform(110, 360) * self._size / 128.0
        target = self.fx + direction * dist
        if target < left or target > right:
            room_left = self.fx - left
            room_right = right - self.fx
            direction = -1 if room_left >= room_right else 1
            room = room_left if direction < 0 else room_right
            if room < 50:
                return
            dist = min(dist, room - 6)
            target = self.fx + direction * dist
        self.facing = direction
        self._walk_target_x = max(left, min(right, target))
        self._walk_anim_t = 0.0
        self.state = WALK
        self._t_state = 0.0

    def celebrate(self) -> None:
        """外部触发（提醒、托盘点击）时的开心反馈。"""
        self.touch()
        if self.state != DRAG:
            self.enter_happy(1.6)

    # ================================================================ 主循环
    def _tick(self) -> None:
        now = self._clock.elapsed() / 1000.0
        dt = min(0.1, max(0.0, now - self._last_t))
        self._last_t = now
        self._t_state += dt

        st = self.state
        if st == IDLE:
            self._tick_idle(dt)
        elif st == WALK:
            self._tick_walk(dt)
        elif st == SLEEP:
            pass
        elif st == HAPPY:
            if self._t_state >= self._happy_duration:
                self.enter_idle()
        elif st == DRAG:
            pass
        elif st == FALL:
            self._tick_fall(dt)

        self._sync_pos()
        self._refresh_pixmap()
        if self.bubble.isVisible():
            self.bubble.follow(self.geometry())

    def _tick_idle(self, dt: float) -> None:
        if self._t_state < self._next_decide:
            return
        idle_for = time.monotonic() - self._last_interact
        sleep_after = float(self.cfg.get("sleep_after_seconds", 60) or 0)
        if sleep_after > 0 and idle_for >= sleep_after:
            self.enter_sleep()
            return
        if self.cfg.get("walk_enabled", True) and random.random() < 0.8:
            self.enter_walk()
        self._t_state = 0.0
        self._next_decide = self._rand_idle_wait()

    def _tick_walk(self, dt: float) -> None:
        speed = self._walk_speed()
        self.fx += self.facing * speed * dt
        self._walk_anim_t += dt

        geo = self._screen_geo()
        left = float(geo.left())
        right = float(geo.right() - self._size + 1)
        reached = (self.facing > 0 and self.fx >= self._walk_target_x) or (
            self.facing < 0 and self.fx <= self._walk_target_x
        )
        if reached or self.fx <= left or self.fx >= right:
            self.fx = max(left, min(right, self.fx))
            self.enter_idle()

    def _tick_fall(self, dt: float) -> None:
        g = 3000.0 * self._size / 128.0
        self.vy = min(self.vy + g * dt, 2200.0)
        self.fx += self.vx * dt
        self.fy += self.vy * dt

        geo = self._screen_geo()
        left = float(geo.left() - self._size * 0.25)
        right = float(geo.right() - self._size * 0.75)
        if self.fx < left:
            self.fx, self.vx = left, -self.vx * 0.45
        elif self.fx > right:
            self.fx, self.vx = right, -self.vx * 0.45
        self.vx *= 0.985 ** (dt * 60)

        floor_y = self._ground_y()
        if self.fy >= floor_y:
            self.fy = floor_y
            self.vx = 0.0
            self.vy = 0.0
            self.touch()
            self.enter_idle()
            if random.random() < 0.55:
                self.bubble.say(random.choice(LAND_LINES), 2400, self.geometry())

    # ================================================================ 帧选择
    def _refresh_pixmap(self, force: bool = False) -> None:
        st = self.state
        name = "idle"
        flip = False
        if st == WALK:
            idx = int(self._walk_anim_t / WALK_ANIM_S) % 2
            name = "walk1" if idx == 0 else "walk2"
            flip = self.facing < 0
        elif st == SLEEP:
            name = "sleep"
        elif st == HAPPY:
            name = "happy"
        elif st in (DRAG, FALL):
            name = "drag"
        else:
            now = time.monotonic()
            if now >= self._next_blink:
                self._blink_until = now + BLINK_MS / 1000.0
                self._next_blink = now + random.uniform(2.8, 6.0)
            if now < self._blink_until:
                name = "blink"

        key = name + ("_flip" if flip else "")
        if not force and key == self._frame_key:
            return
        self._frame_key = key

        if flip:
            self._cur_pix = self._pix_flip[name]
            mask = self._mask[name + "_flip"]
        else:
            self._cur_pix = self._pix[name]
            mask = self._mask[name]
        self.setMask(mask)
        self.update()

    def paintEvent(self, event) -> None:  # noqa: N802
        if self._cur_pix is None:
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.SmoothPixmapTransform, True)
        painter.drawPixmap(0, 0, self._cur_pix)
        painter.end()

    # ================================================================ 鼠标交互
    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.LeftButton:
            gp = event.globalPosition().toPoint()
            self._press_global = gp
            self._drag_offset = gp - self.frameGeometry().topLeft()
            self._pressed = True
            self._dragging = False
            self._vx_hist = [(time.monotonic(), float(gp.x()))]
            event.accept()
        else:
            super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        if not self._pressed:
            return
        gp = event.globalPosition().toPoint()
        if not self._dragging and (gp - self._press_global).manhattanLength() >= 5:
            self._dragging = True
            self.state = DRAG
            self._t_state = 0.0
            self.vx = 0.0
            self.vy = 0.0
            self.touch()
            self.bubble.hide_now()
        if self._dragging:
            pos = gp - self._drag_offset
            self.fx, self.fy = float(pos.x()), float(pos.y())
            self.move(pos)
            now = time.monotonic()
            self._vx_hist.append((now, float(gp.x())))
            while len(self._vx_hist) > 8:
                self._vx_hist.pop(0)
        event.accept()

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        if event.button() != Qt.LeftButton:
            super().mouseReleaseEvent(event)
            return
        was_drag = self._dragging
        self._pressed = False
        self._dragging = False
        if was_drag:
            now = time.monotonic()
            recent = [(t, x) for t, x in self._vx_hist if now - t <= 0.12]
            vx = 0.0
            if len(recent) >= 2:
                (t0, x0), (t1, x1) = recent[0], recent[-1]
                if t1 - t0 > 0.01:
                    vx = (x1 - x0) / (t1 - t0)
            self.vx = max(-850.0, min(850.0, vx * 0.55))
            self.vy = 0.0
            self.state = FALL
            self._t_state = 0.0
        else:
            self._on_click()
        event.accept()

    def _on_click(self) -> None:
        self.touch()
        if self.state == SLEEP:
            self.enter_happy(1.2)
            self.bubble.say(random.choice(WAKE_LINES), 2400, self.geometry())
        else:
            self.enter_happy(1.4)
            if random.random() < 0.6:
                self.bubble.say(random.choice(CLICK_LINES), 2200, self.geometry())

    def mouseDoubleClickEvent(self, event) -> None:  # noqa: N802
        # 双击 = 再来一次开心（避免触发两次点击的怪异感）
        self.touch()
        self.enter_happy(1.6)
        self.bubble.say(random.choice(["嘿嘿嘿～", "双倍开心！"]), 2200, self.geometry())
        event.accept()